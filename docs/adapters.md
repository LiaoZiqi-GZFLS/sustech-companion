# Local configuration and evidence

The default private directory is `~/.sustech-companion`. Override with an absolute `COMPANION_HOME` outside any checkout. The directory contains config.toml and data/. Protect both. Use a separate directory per user or test run. The underlying CLI credential store is separate and can be shared with other CLI installations.

Start from [config.example.toml](../examples/config.example.toml). Set term to "auto" or a string such as "2030-2031-1". Automatic term boundaries are September, February and July. TIS publishes exams separately. Check school dates around term transitions.

### Projects and OJ

Set projects.root to an absolute local directory. Define uppercase course codes with folders under that root and specific aliases for mail subjects. No project path is scanned by default. Use directories such as Intro/project1, Intro/lab2 or Intro/assignment3. Candidate names are hints. Only select trusted folders. A course may optionally set style = "network" for lab assignment labels.

Set an entry in [oj] with the same course code and one of the following values.

- **hydro** reads OJ-test/records.html and optional *record*.html details in the course folder. It expects a course_yearseason domain on oj.sqlab.fun and the current BB username. For a saved acceptance, compare projectN/submission.zip against a manually verified projectN/accepted.zip. This comparison cannot authenticate the archive.
- **network** reads project1/tests/results/oj-submission-*.json with the cs305-student-project-summary-v1 schema and compares the latest local receipt with project1/submission.zip. Only use your own receipts.

Both are offline evidence. Check the live platform before drawing conclusions. A quota rejection without compilation is distinct from an older accepted submission.

### Mail

Set mail.enabled to true and configure courses before importing. Prefer specific aliases over broad keywords. Titles without a unique configured course are skipped. Only use a mailbox you control.

- `companion links --eml PATH` imports selected local headers. `companion links --visible PATH` accepts a UTF-8 JSON list of date (YYYY-MM-DD) and subject pairs.
- `companion links --imap ADDRESS` uses a hidden terminal prompt for an app password and reads headers from the school inbox over TLS. Availability depends on school settings.
- [Outlook bridge](../src/sustech_companion/outlook_bridge.js) is a host adapter for forwarded school mail. It needs an authorized Outlook connector and trusted local callbacks. The Python package does not include OAuth credentials. Use `companion outlook bind -` and enter the verified outlook.com account on stdin. Binding is per local campus account and term. No scheduler is installed.

The CommonJS export accepts four async callbacks. profile returns the current address. list returns the connector's structured value, has_more and next_from_index for the supplied Graph filter and offset. plan pipes the address to `companion outlook plan -`. apply pipes UTF-8 JSON to `companion outlook apply -`. Parse stdout as JSON. Never interpolate mail into shell commands. See [test_bridge.py](../tests/test_bridge.py) for a mock. The receiver checks both account and cursor, uses a 72-hour overlap and commits a complete batch atomically. It does not mirror deletions or read state. Some connectors return bodies by default. The adapter projects headers only and does not send bodies to the local store. Recheck aliases and unusually delayed forwards manually. Dates and title prefixes may collide across sources.
