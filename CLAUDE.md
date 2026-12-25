@AGENTS.md

## Claude Code

- USER_BROWSER: Claude in Chrome; load the `chrome-browser` skill first if available.
- WEB_FETCH / WEB_SEARCH: WebFetch / WebSearch.
- REVIEWER: a subagent through the Agent tool, of a type that starts without this
  conversation's history (never `fork`); it only reads.
- NOTIFY: PushNotification (load it through ToolSearch when it is deferred).
- SCHEDULE: a scheduled task of the Claude app.
- TERMINAL_APP: the desktop app's Terminal panel (`run_in_terminal`, then `read_terminal`);
  in a terminal, the Bash tool.
- CALENDAR_APP: computer use (load the `computer-use` skill first if available), only for
  the Calendar app the user granted.
- FILE_EDIT: Edit.
- If the kit_freshness hook says that a skill changed on disk, invoke that skill again
  before going on - but not in a chat in which `kit_update.py` began to install a version:
  there kit work stops (AGENTS.md, "A newer version of the kit").
