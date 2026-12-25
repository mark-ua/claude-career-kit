"""Shared helpers for the kit's tests: where the skills are and how a script is run.

The tests use only the standard library plus what the script under test needs itself.
They never read a real `career/` folder: every test builds its own project in a
temporary folder, with made-up people and companies.

Run all of them from the kit's root folder:
    python3 -B -m unittest discover -s .claude/skills/career-kit-share/tests
(`py -3` in place of `python3` on Windows; the kit's venv interpreter also runs the
tests that build PDFs, which are skipped when reportlab is missing).
"""
import datetime as dt
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path


def skills_dir():
    """The folder that holds the career-* skill folders. KIT_SKILLS overrides it; otherwise
    it is found from this file, which lives in <skills>/career-kit-share/tests/."""
    env = os.environ.get("KIT_SKILLS")
    if env:
        return Path(env).resolve()
    for parent in Path(__file__).resolve().parents:
        if (parent / "career-kit-share" / "kit.json").is_file():
            return parent
    raise RuntimeError("cannot find the kit's skills folder - set KIT_SKILLS")


SKILLS = skills_dir()


def script(skill, name):
    """Path of a kit script: script("career-apply", "outbox.py")."""
    return SKILLS / skill / "scripts" / name


def child_env(**extra):
    """The environment for a script run by a test: UTF-8 output, no __pycache__."""
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run(path, *args, cwd, env=None, stdin=None, timeout=180):
    """Run a kit script the way Claude does; returns the CompletedProcess (text, UTF-8)."""
    return subprocess.run([sys.executable, "-B", str(path), *map(str, args)], cwd=str(cwd),
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env or child_env(), input=stdin, timeout=timeout)


def away_from_midnight(seconds=30):
    """Wait out the last moments of the day: for a test that counts its days from today and runs a script that asks
    for the date itself."""
    now = dt.datetime.now()
    left = (dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time()) - now).total_seconds()
    if left < seconds:
        time.sleep(left + 0.1)


def load(path, name=None):
    """Import a kit script as a module, for the functions that are easier to test directly."""
    path = Path(path)
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(name or f"kit_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(spec.name, None)
        raise
    return module


def has(*modules):
    """True when every named package can be imported (reportlab, pypdf, docx, ...)."""
    return all(importlib.util.find_spec(m) is not None for m in modules)
