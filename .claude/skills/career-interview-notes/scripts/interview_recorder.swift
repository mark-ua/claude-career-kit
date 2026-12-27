// interview_recorder.swift - records a call on macOS into two 16 kHz mono WAV files:
// mic.wav (the microphone = the user) and system.wav (what the computer plays = the other
// side of the call). The system audio comes from a Core Audio process tap - audio only, no
// access to the screen; the microphone from AVAudioEngine. No voice recognition is needed
// to tell the speakers apart.
//
// Needs macOS 14.2 or newer. Built by recorder.py:
//   swiftc -O -swift-version 5 -parse-as-library -o interview-recorder interview_recorder.swift
//
// Usage:
//   interview-recorder --out <dir> [--mic <device uid>] [--seconds N]
//   interview-recorder --list-mics
//
// Stops on SIGINT/SIGTERM, when <dir>/stop appears, or after --seconds. While running it
// writes <dir>/status.json every 5 s (elapsed, peak levels) and <dir>/recorder.pid; on exit
// <dir>/meta.json. Exit codes: 0 fine, 3 no permission or no device, 4 bad arguments or a
// folder that already holds a recording, 5 a file could not be written (the disk is full): the
// recording stopped there, its files are closed and status.json and meta.json say why ("error").
//
// A recording cannot be repeated, so the files are protected: a folder with a finished
// recording (meta.json) or with audio in mic.wav / system.wav is refused, two recorders
// cannot write to the same files, and the WAV headers are brought up to date every 5 s, so
// that a recorder that is killed still leaves files that open (transcribe.py also reads
// what comes after the last update).
//
// Permissions, granted once to the app that launches this binary (a terminal or the Claude
// desktop app): Microphone, and "System Audio Recording Only" (System Settings > Privacy &
// Security > Screen & System Audio Recording). macOS asks the first time.

import AVFoundation
import CoreAudio
import Foundation

let targetRate = 16000.0
var stopRequested = false
let stopLock = NSLock()
let hostTimebase: Double = {
    var tb = mach_timebase_info()
    mach_timebase_info(&tb)
    return Double(tb.numer) / Double(tb.denom) / 1e9
}()

func requestStop() { stopLock.lock(); stopRequested = true; stopLock.unlock() }
func shouldStop() -> Bool { stopLock.lock(); defer { stopLock.unlock() }; return stopRequested }
func hostSeconds(_ t: UInt64) -> Double { Double(t) * hostTimebase }

func log(_ s: String) {
    let f = DateFormatter(); f.dateFormat = "HH:mm:ss"
    // The log lies on the same disk as the recording: a line that cannot be written must not end it.
    try? FileHandle.standardError.write(contentsOf: "\(f.string(from: Date())) \(s)\n".data(using: .utf8)!)
}

func iso(_ d: Date) -> String { ISO8601DateFormatter().string(from: d) }

func osStatusText(_ s: OSStatus) -> String {
    let u = UInt32(bitPattern: s)
    let bytes = [UInt8(u >> 24 & 0xff), UInt8(u >> 16 & 0xff), UInt8(u >> 8 & 0xff), UInt8(u & 0xff)]
    if bytes.allSatisfy({ $0 >= 0x20 && $0 < 0x7f }), let code = String(bytes: bytes, encoding: .ascii) {
        return "\(s) '\(code)'"
    }
    return "\(s)"
}

struct RecorderError: Error, CustomStringConvertible {
    let description: String
    init(_ s: String) { description = s }
}

/// 16-bit mono PCM WAV. The header is valid from the first byte and is brought up to date by
/// checkpoint() and close(), so a recorder that is killed still leaves a file that opens.
/// The file is never taken from another recorder and never written over a recording.
/// A write that fails (the disk is full) is kept in <failure>; nothing is written after it, and
/// close() still leaves a file that opens.
final class WavWriter {
    static let headerBytes = 44
    static let spareBytes = 32000                                // one second, given up when the disk is full
    private let handle: FileHandle
    private let url: URL
    private let rate: Int
    private(set) var frames = 0
    private(set) var failure: String?
    private var diskFull = false

    init(url: URL, rate: Int) throws {
        let fd = open(url.path, O_WRONLY | O_CREAT, 0o644)       // no truncation: it may hold a recording
        guard fd >= 0 else { throw RecorderError("cannot open \(url.path): \(String(cString: strerror(errno)))") }
        handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        self.url = url
        self.rate = rate
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else {           // held until this process ends
            throw RecorderError("\(url.path) is being written by another recorder - stop that one first")
        }
        do {
            guard try handle.seekToEnd() <= UInt64(WavWriter.headerBytes) else {
                throw RecorderError("\(url.path) already holds a recording - use a new folder")
            }
            try handle.truncate(atOffset: 0)                     // what a failed start left: a header, no audio
            try handle.write(contentsOf: header())
        } catch let error as RecorderError {
            throw error
        } catch {
            throw RecorderError("cannot write \(url.path): \(error.localizedDescription)")
        }
    }

    private func header() -> Data {
        var h = Data()
        func u32(_ v: UInt32) { var x = v.littleEndian; h.append(Data(bytes: &x, count: 4)) }
        func u16(_ v: UInt16) { var x = v.littleEndian; h.append(Data(bytes: &x, count: 2)) }
        let bytes = UInt32(truncatingIfNeeded: frames * 2)
        h.append(contentsOf: Array("RIFF".utf8)); u32(36 &+ bytes); h.append(contentsOf: Array("WAVE".utf8))
        h.append(contentsOf: Array("fmt ".utf8)); u32(16); u16(1); u16(1)
        u32(UInt32(rate)); u32(UInt32(rate * 2)); u16(2); u16(16)
        h.append(contentsOf: Array("data".utf8)); u32(bytes)
        return h
    }

    /// Does <work> unless a write failed before; the first error stays in <failure>. FileHandle's
    /// older calls (write, seek(toFileOffset:)) end the process instead of throwing.
    private func attempt(_ work: () throws -> Void) {
        guard failure == nil else { return }
        do {
            try work()
        } catch {
            failure = "\(url.lastPathComponent): \(error.localizedDescription)"
            diskFull = (error as? CocoaError)?.code == .fileWriteOutOfSpace
        }
    }

    private func putHeader() throws {
        try handle.seek(toOffset: 0)
        try handle.write(contentsOf: header())
    }

    func write(_ d: Data) { attempt { try handle.write(contentsOf: d); frames += d.count / 2 } }
    func silence(frames n: Int) { if n > 0 { write(Data(count: n * 2)) } }

    /// Writes the length so far into the header and goes back to the end of the file.
    func checkpoint() {
        attempt { try putHeader(); try handle.seekToEnd() }
    }

    func close() {
        if failure != nil, let end = try? handle.seekToEnd() {   // a part of the last buffer may be on the disk
            var bytes = max(0, Int(end) - WavWriter.headerBytes)
            if diskFull && bytes > 2 * WavWriter.spareBytes { bytes -= WavWriter.spareBytes }   // room for meta.json
            frames = bytes / 2
            try? handle.truncate(atOffset: UInt64(WavWriter.headerBytes + frames * 2))
            try? putHeader()                      // if even that fails, the header of the last checkpoint stands
        }
        attempt { try putHeader() }
        try? handle.close()
    }

    /// For a start that failed: the file holds no interview and must not stay in the way.
    func discard() {
        try? handle.close()
        try? FileManager.default.removeItem(at: url)
    }
}

/// One audio source: converts whatever arrives to 16 kHz mono Int16, fills gaps with silence
/// by presentation time so the file keeps real time, tracks the peak level.
final class Track {
    let name: String
    let writer: WavWriter
    private let lock = NSLock()
    private var inFormat: AVAudioFormat?
    private var converter: AVAudioConverter?
    private let outFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: targetRate, channels: 1, interleaved: true)!
    private var nextPTS: Double?
    private var peak: Float = 0
    private(set) var buffers = 0
    private(set) var gapFrames = 0
    private(set) var inputDescription = ""
    private(set) var firstPTS: Double?
    private var closed = false
    private var channel = 0                       // the channel in use of an input that has several

    init(name: String, url: URL) throws {
        self.name = name
        writer = try WavWriter(url: url, rate: Int(targetRate))
    }

    /// Why the file could not be written any further, or nil. The recorder stops then.
    var failure: String? { lock.lock(); defer { lock.unlock() }; return writer.failure }

    /// Brings the file's header up to date between two buffers.
    func checkpoint() {
        lock.lock(); defer { lock.unlock() }
        if !closed { writer.checkpoint() }
        if writer.failure != nil { requestStop() }
    }

    /// Closes the file; a buffer that still arrives afterwards is dropped.
    func finish() { lock.lock(); if !closed { writer.close(); closed = true }; lock.unlock() }

    /// Removes the file of a start that failed.
    func discard() { lock.lock(); if !closed { writer.discard(); closed = true }; lock.unlock() }

    /// Returns the peak since the last call and resets it.
    func takePeak() -> Float { lock.lock(); defer { lock.unlock() }; let p = peak; peak = 0; return p }

    /// The common start of all tracks (host seconds): the file begins there, so the tracks
    /// line up even when one source takes longer to start than the other.
    func setOrigin(_ t: Double) { lock.lock(); if nextPTS == nil { nextPTS = t }; lock.unlock() }

    /// The channel that carries the voice, for an input with several (a microphone on the second
    /// input of an audio interface). The converter would keep the first one, and give silence for
    /// more than two. The loudest channel of each buffer is taken, not a mix: a mix loses level with
    /// every empty input and cancels channels of opposite polarity. Nil when the samples are not Float.
    private func voice(_ pcm: AVAudioPCMBuffer) -> AVAudioPCMBuffer? {
        let count = Int(pcm.format.channelCount), n = Int(pcm.frameLength), step = pcm.stride
        guard let data = pcm.floatChannelData,
              let mono = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: pcm.format.sampleRate,
                                       channels: 1, interleaved: false),
              let out = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: AVAudioFrameCount(n)),
              let target = out.floatChannelData?[0] else { return nil }
        func first(_ c: Int) -> UnsafeMutablePointer<Float> { pcm.format.isInterleaved ? data[0] + c : data[c] }
        let energy: [Double] = (0..<count).map { c in
            let p = first(c)
            var sum = 0.0
            for i in 0..<n { let v = Double(p[i * step]); sum += v * v }
            return sum.isFinite ? sum : 0
        }
        if channel >= count { channel = 0 }
        for c in 0..<count where energy[c] > 4 * energy[channel] { channel = c }       // 6 dB louder, or it stays
        let p = first(channel)
        for i in 0..<n { target[i] = p[i * step] }
        out.frameLength = AVAudioFrameCount(n)
        return out
    }

    func append(_ pcmIn: AVAudioPCMBuffer, pts: Double) {
        lock.lock(); defer { lock.unlock() }
        let fmt = pcmIn.format
        let n = Int(pcmIn.frameLength)
        guard !closed, writer.failure == nil, n > 0, fmt.sampleRate > 0 else { return }
        if firstPTS == nil, let next = nextPTS, pts.isFinite, pts + Double(n) / fmt.sampleRate <= next { return }   // before the common start

        if inFormat == nil || inFormat!.sampleRate != fmt.sampleRate || inFormat!.channelCount != fmt.channelCount
            || inFormat!.commonFormat != fmt.commonFormat || inFormat!.isInterleaved != fmt.isInterleaved {
            inFormat = fmt
            converter = nil
            inputDescription = "\(Int(fmt.sampleRate)) Hz, \(fmt.channelCount) ch"
            log("\(name): input \(inputDescription)")
        }
        let source = fmt.channelCount > 1 ? voice(pcmIn) ?? pcmIn : pcmIn
        if converter == nil {
            converter = AVAudioConverter(from: source.format, to: outFormat)
            converter?.downmix = source.format.channelCount > 1
        }
        guard let converter else { return }

        if firstPTS == nil, pts.isFinite { firstPTS = pts }
        if let next = nextPTS, pts.isFinite, pts - next > 0.05 {
            let gap = Int((pts - next) * targetRate)
            if gap < Int(targetRate * 600) {           // ignore absurd jumps (clock change)
                writer.silence(frames: gap)
                gapFrames += gap
            }
        }
        if pts.isFinite { nextPTS = pts + Double(n) / fmt.sampleRate }

        let ratio = targetRate / fmt.sampleRate
        let capacity = AVAudioFrameCount(Double(n) * ratio) + 64
        guard let pcmOut = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: capacity) else { return }
        var given = false
        var error: NSError?
        converter.convert(to: pcmOut, error: &error) { _, outStatus in
            if given { outStatus.pointee = .noDataNow; return nil }
            given = true
            outStatus.pointee = .haveData
            return source
        }
        if let error { log("\(name): convert failed \(error.localizedDescription)"); return }

        let frames = Int(pcmOut.frameLength)
        guard frames > 0, let p = pcmOut.int16ChannelData?[0] else { return }
        var maxAbs: Int16 = 0
        for i in 0..<frames { let v = p[i]; let a = v == Int16.min ? Int16.max : abs(v); if a > maxAbs { maxAbs = a } }
        let level = Float(maxAbs) / 32767
        if level > peak { peak = level }
        writer.write(Data(bytes: p, count: frames * 2))
        if writer.failure != nil { requestStop(); return }       // no room left: stop while the files can be closed
        buffers += 1
    }
}

// MARK: - Core Audio helpers

func propertyAddress(_ selector: AudioObjectPropertySelector, scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: kAudioObjectPropertyElementMain)
}

func defaultOutputDevice() throws -> (AudioDeviceID, String) {
    var addr = propertyAddress(kAudioHardwarePropertyDefaultOutputDevice)
    var dev = AudioDeviceID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    var err = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &dev)
    guard err == noErr, dev != kAudioObjectUnknown else { throw RecorderError("no default output device (\(osStatusText(err)))") }
    var uidAddr = propertyAddress(kAudioDevicePropertyDeviceUID)
    var uid: Unmanaged<CFString>?
    var uidSize = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    err = AudioObjectGetPropertyData(dev, &uidAddr, 0, nil, &uidSize, &uid)
    guard err == noErr, let cf = uid?.takeRetainedValue() else { throw RecorderError("cannot read the output device UID (\(osStatusText(err)))") }
    return (dev, cf as String)
}

func deviceID(forUID uid: String) -> AudioDeviceID? {
    var addr = propertyAddress(kAudioHardwarePropertyTranslateUIDToDevice)
    var cf = uid as CFString
    var dev = AudioDeviceID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    let err = withUnsafeMutablePointer(to: &cf) { ptr in
        AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, UInt32(MemoryLayout<CFString>.size), ptr, &size, &dev)
    }
    return err == noErr && dev != kAudioObjectUnknown ? dev : nil
}

/// System audio through a process tap on everything that plays, delivered by a private
/// aggregate device built around the default output device.
@available(macOS 14.2, *)
final class SystemTap {
    let track: Track
    private var tapID = AudioObjectID(kAudioObjectUnknown)
    private var aggregateID = AudioObjectID(kAudioObjectUnknown)
    private var procID: AudioDeviceIOProcID?
    private var format: AVAudioFormat?
    private var sampleRate = 0.0
    private var described = false
    private(set) var outputName = ""

    init(track: Track) { self.track = track }

    func start(queue: DispatchQueue) throws {
        let (outDev, outUID) = try defaultOutputDevice()
        outputName = outUID
        var nameAddr = propertyAddress(kAudioObjectPropertyName)
        var name: Unmanaged<CFString>?
        var nameSize = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        if AudioObjectGetPropertyData(outDev, &nameAddr, 0, nil, &nameSize, &name) == noErr, let cf = name?.takeRetainedValue() {
            outputName = cf as String
        }

        let description = CATapDescription(monoGlobalTapButExcludeProcesses: [])
        description.name = "interview-recorder"
        description.isPrivate = true
        description.muteBehavior = .unmuted
        var err = AudioHardwareCreateProcessTap(description, &tapID)
        guard err == noErr, tapID != kAudioObjectUnknown else {
            throw RecorderError("cannot tap the system audio (\(osStatusText(err))) - allow the app that runs this tool under "
                                + "System Settings > Privacy & Security > Screen & System Audio Recording > System Audio Recording Only, then start again")
        }

        var tapFormat = AudioStreamBasicDescription()
        var fmtAddr = propertyAddress(kAudioTapPropertyFormat)
        var fmtSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        err = AudioObjectGetPropertyData(tapID, &fmtAddr, 0, nil, &fmtSize, &tapFormat)
        guard err == noErr else { throw RecorderError("cannot read the tap format (\(osStatusText(err)))") }

        let aggregate: [String: Any] = [
            kAudioAggregateDeviceNameKey: "interview-recorder",
            kAudioAggregateDeviceUIDKey: "interview-recorder-" + UUID().uuidString,
            kAudioAggregateDeviceMainSubDeviceKey: outUID,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: outUID]],
            kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true, kAudioSubTapUIDKey: description.uuid.uuidString]],
        ]
        err = AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &aggregateID)
        guard err == noErr, aggregateID != kAudioObjectUnknown else { throw RecorderError("cannot create the capture device (\(osStatusText(err)))") }

        var rate = 0.0
        var rateAddr = propertyAddress(kAudioDevicePropertyNominalSampleRate)
        var rateSize = UInt32(MemoryLayout<Double>.size)
        if AudioObjectGetPropertyData(aggregateID, &rateAddr, 0, nil, &rateSize, &rate) != noErr || rate <= 0 { rate = tapFormat.mSampleRate }
        sampleRate = rate > 0 ? rate : 48000

        err = AudioDeviceCreateIOProcIDWithBlock(&procID, aggregateID, queue) { [weak self] _, inInputData, inInputTime, _, _ in
            self?.handle(inInputData, inInputTime.pointee)
        }
        guard err == noErr, procID != nil else { throw RecorderError("cannot attach to the capture device (\(osStatusText(err)))") }
        err = AudioDeviceStart(aggregateID, procID)
        guard err == noErr else { throw RecorderError("cannot start the system audio capture (\(osStatusText(err)))") }
    }

    private func handle(_ list: UnsafePointer<AudioBufferList>, _ time: AudioTimeStamp) {
        let abl = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: list))
        let count = abl.count
        guard count > 0 else { return }
        if !described {
            described = true
            log("system: \(count) input buffer(s) at \(Int(sampleRate)) Hz - " + abl.map { "\($0.mNumberChannels) ch, \($0.mDataByteSize) B" }.joined(separator: "; ") + "; using the last one (the tap)")
        }
        let buf = abl[count - 1]                       // sub-device inputs come first, the tap last
        guard let data = buf.mData, buf.mDataByteSize > 0 else { return }
        let channels = Int(buf.mNumberChannels)
        guard channels > 0 else { return }
        let frames = Int(buf.mDataByteSize) / (MemoryLayout<Float>.size * channels)
        guard frames > 0 else { return }
        if format == nil || Int(format!.channelCount) != channels {
            format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: sampleRate, channels: AVAudioChannelCount(channels), interleaved: channels > 1)
        }
        guard let format, let pcm = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frames)) else { return }
        pcm.frameLength = AVAudioFrameCount(frames)
        memcpy(pcm.mutableAudioBufferList.pointee.mBuffers.mData, data, frames * MemoryLayout<Float>.size * channels)
        let pts = time.mFlags.contains(.hostTimeValid) ? hostSeconds(time.mHostTime) : time.mSampleTime / sampleRate
        track.append(pcm, pts: pts)
    }

    func stop() {
        if aggregateID != kAudioObjectUnknown {
            if let procID {
                AudioDeviceStop(aggregateID, procID)
                AudioDeviceDestroyIOProcID(aggregateID, procID)
            }
            AudioHardwareDestroyAggregateDevice(aggregateID)
            aggregateID = AudioObjectID(kAudioObjectUnknown)
        }
        if tapID != kAudioObjectUnknown {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = AudioObjectID(kAudioObjectUnknown)
        }
    }
}

/// The microphone through AVAudioEngine, in the device's native format.
final class Microphone {
    let track: Track
    private let engine = AVAudioEngine()
    private(set) var deviceName = "default"

    init(track: Track) { self.track = track }

    func start(deviceUID: String?) throws {
        let input = engine.inputNode
        if let uid = deviceUID {
            guard var dev = deviceID(forUID: uid), let unit = input.audioUnit else { throw RecorderError("microphone \(uid) not found (see --list-mics)") }
            let err = AudioUnitSetProperty(unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &dev, UInt32(MemoryLayout<AudioDeviceID>.size))
            guard err == noErr else { throw RecorderError("cannot select the microphone (\(osStatusText(err)))") }
        }
        let devices = AVCaptureDevice.DiscoverySession(deviceTypes: [.microphone, .external], mediaType: .audio, position: .unspecified).devices
        if let uid = deviceUID, let d = devices.first(where: { $0.uniqueID == uid }) { deviceName = d.localizedName }
        else if let d = AVCaptureDevice.default(for: .audio) { deviceName = d.localizedName }

        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            throw RecorderError("the microphone delivers no audio format - check the Microphone permission and the input device")
        }
        input.installTap(onBus: 0, bufferSize: 4096, format: format) { [track] buffer, when in
            track.append(buffer, pts: hostSeconds(when.hostTime))
        }
        engine.prepare()
        try engine.start()
    }

    func stop() {
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
    }
}

func writeJSON(_ obj: [String: Any], to url: URL) {
    if let d = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]) {
        try? d.write(to: url, options: .atomic)        // a reader never sees half a file
    }
}

func listMics() {
    let session = AVCaptureDevice.DiscoverySession(deviceTypes: [.microphone, .external], mediaType: .audio, position: .unspecified)
    let def = AVCaptureDevice.default(for: .audio)
    for d in session.devices {
        print("\(d.uniqueID)\t\(d.localizedName)\(d.uniqueID == def?.uniqueID ? "\t(default)" : "")")
    }
}

@available(macOS 14.2, *)
@main
struct Main {
    static func main() async {
        var out: URL?
        var micID: String?
        var seconds = 0.0
        var args = Array(CommandLine.arguments.dropFirst())
        while !args.isEmpty {
            let a = args.removeFirst()
            switch a {
            case "--out": if args.isEmpty { usage() }; out = URL(fileURLWithPath: args.removeFirst())
            case "--mic": if args.isEmpty { usage() }; micID = args.removeFirst()
            case "--seconds": if args.isEmpty { usage() }; seconds = Double(args.removeFirst()) ?? 0
            case "--list-mics": listMics(); exit(0)
            default: usage()
            }
        }
        guard let out else { usage() }

        do {
            try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        } catch {
            log("cannot create \(out.path): \(error.localizedDescription)"); exit(4)
        }
        if FileManager.default.fileExists(atPath: out.appendingPathComponent("meta.json").path) {
            log("\(out.path) already holds a finished recording (meta.json) - use a new folder"); exit(4)
        }
        var tracks: [Track] = []
        do {
            tracks.append(try Track(name: "mic", url: out.appendingPathComponent("mic.wav")))
            tracks.append(try Track(name: "system", url: out.appendingPathComponent("system.wav")))
        } catch {
            tracks.forEach { $0.discard() }             // only the empty files this run has just made
            log("cannot start: \(error)"); exit(4)
        }
        let micTrack = tracks[0], sysTrack = tracks[1]
        let stopFile = out.appendingPathComponent("stop")
        try? FileManager.default.removeItem(at: stopFile)

        /// The start failed and nothing was recorded: leave no empty files in the way of the next try.
        func giveUp(_ code: Int32) -> Never {
            micTrack.discard(); sysTrack.discard()
            exit(code)
        }

        let granted = await AVCaptureDevice.requestAccess(for: .audio)
        guard granted else {
            log("no microphone access - allow the app that runs this tool under System Settings > Privacy & Security > Microphone, then start again")
            giveUp(3)
        }

        let queue = DispatchQueue(label: "interview-recorder.system")
        let mic = Microphone(track: micTrack)
        let tap = SystemTap(track: sysTrack)
        let started = Date()
        let origin = hostSeconds(mach_absolute_time())     // both files begin here
        micTrack.setOrigin(origin); sysTrack.setOrigin(origin)
        do {
            try mic.start(deviceUID: micID)
        } catch {
            log("microphone: \(error)"); giveUp(3)
        }
        do {
            try tap.start(queue: queue)
        } catch {
            mic.stop()
            tap.stop()                                  // a tap or capture device made before the failure
            log("system audio: \(error)"); giveUp(3)
        }

        log("recording: mic = \(mic.deviceName); system audio of \(tap.outputName); writing to \(out.path)")
        try? "\(getpid())".write(to: out.appendingPathComponent("recorder.pid"), atomically: true, encoding: .utf8)

        signal(SIGPIPE, SIG_IGN)                       // the log may go to a Terminal window that is closed
        for sig in [SIGINT, SIGTERM, SIGHUP] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: .global())
            src.setEventHandler { requestStop() }
            src.resume()
            _ = Unmanaged.passRetained(src)           // keep alive for the process lifetime
        }

        var tick = 0
        var lastPeaks: (Float, Float) = (0, 0)
        var stoppedBy = "request"
        while !shouldStop() {
            try? await Task.sleep(nanoseconds: 1_000_000_000)
            tick += 1
            let elapsed = Date().timeIntervalSince(started)
            if FileManager.default.fileExists(atPath: stopFile.path) { requestStop() }
            if seconds > 0 && elapsed >= seconds { stoppedBy = "timer"; requestStop() }
            if tick % 5 == 0 {
                micTrack.checkpoint(); sysTrack.checkpoint()
                lastPeaks = (micTrack.takePeak(), sysTrack.takePeak())
                writeJSON([
                    "elapsed_seconds": Int(elapsed),
                    "mic_peak": Double(String(format: "%.3f", lastPeaks.0)) ?? 0,
                    "system_peak": Double(String(format: "%.3f", lastPeaks.1)) ?? 0,
                    "mic_buffers": micTrack.buffers, "system_buffers": sysTrack.buffers,
                    "updated": iso(Date()),
                ], to: out.appendingPathComponent("status.json"))
            }
            if tick % 30 == 0 {
                log(String(format: "rec %02d:%02d | mic peak %.2f | system peak %.2f", Int(elapsed) / 60, Int(elapsed) % 60, lastPeaks.0, lastPeaks.1))
            }
        }

        tap.stop()
        mic.stop()
        queue.sync { }                                  // drain pending system buffers
        if sysTrack.failure != nil { sysTrack.finish() }     // first the one that gives room back on a full disk
        micTrack.finish(); sysTrack.finish()
        let ended = Date()
        let failures = [micTrack.failure, sysTrack.failure].compactMap { $0 }
        if !failures.isEmpty { stoppedBy = "write error" }
        let micOffset = (micTrack.firstPTS ?? 0) - (sysTrack.firstPTS ?? 0)
        var meta: [String: Any] = [
            "started": iso(started), "ended": iso(ended),
            "seconds": Int(ended.timeIntervalSince(started)),
            "sample_rate": Int(targetRate), "channels": 1,
            "mic": ["file": "mic.wav", "device": mic.deviceName, "input": micTrack.inputDescription, "frames": micTrack.writer.frames, "gap_frames_filled": micTrack.gapFrames],
            "system": ["file": "system.wav", "output_device": tap.outputName, "input": sysTrack.inputDescription, "frames": sysTrack.writer.frames, "gap_frames_filled": sysTrack.gapFrames],
            "mic_starts_after_system_seconds": Double(String(format: "%.3f", micOffset)) ?? 0,
            "stopped_by": stoppedBy,
        ]
        if !failures.isEmpty {
            meta["error"] = failures.joined(separator: "; ")
            writeJSON([
                "elapsed_seconds": Int(ended.timeIntervalSince(started)), "updated": iso(ended),
                "mic_peak": Double(String(format: "%.3f", lastPeaks.0)) ?? 0,
                "system_peak": Double(String(format: "%.3f", lastPeaks.1)) ?? 0,
                "error": failures.joined(separator: "; "),
            ], to: out.appendingPathComponent("status.json"))
        }
        writeJSON(meta, to: out.appendingPathComponent("meta.json"))
        try? FileManager.default.removeItem(at: out.appendingPathComponent("recorder.pid"))
        try? FileManager.default.removeItem(at: stopFile)
        log("stopped after \(Int(ended.timeIntervalSince(started))) s: mic \(micTrack.writer.frames / Int(targetRate)) s, system \(sysTrack.writer.frames / Int(targetRate)) s"
            + (failures.isEmpty ? "" : " - the recording could not be written any further (\(failures.joined(separator: "; ")))"))
        exit(failures.isEmpty ? 0 : 5)
    }

    static func usage() -> Never {
        FileHandle.standardError.write("usage: interview-recorder --out <dir> [--mic <device uid>] [--seconds N] | --list-mics\n".data(using: .utf8)!)
        exit(4)
    }
}
