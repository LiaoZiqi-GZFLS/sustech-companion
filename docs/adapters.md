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

### Private output, retention and recovery

`companion links --offset 60` selects a page. Use `--all` for all matching rows. Local CLI `--details` exposes sensitive titles and names in your terminal. Do not paste this into an agent. Default links output omits those fields. Review changes marked unverified when a directory is offline or another source has incomplete coverage.

`companion clear mail|oj|links|all --confirm` acts only on the active account and semester. Select one scope. Mail deletion removes the binding and its cursor. Each clear also resets the derived link history. All clears cached rows, not downloaded files, OS credentials or backups. `companion outlook unbind --confirm` also purges cached mail to prevent cross-mailbox mixing. Use `companion outlook backfill --confirm` after adding rules to reset the cursor. Rerun the adapter to fetch headers. Turning a source off alone retains earlier local data.

### Optional encrypted cache

Before the first sync use an empty private COMPANION_HOME and install the optional extra from the activated environment with `python -m pip install -e ".[encrypted]"`. Set top-level `encrypted = true` in config.toml. Give the MCP process the same absolute COMPANION_HOME. SQLCipher stores an encrypted database using a random key in Windows Credential Manager, macOS Keychain or Linux Secret Service. A working supported OS keyring and a compatible SQLCipher package are required. No automatic conversion or silent fallback is performed. Retain access to the original key and path. This does not encrypt config, terminal output, exported files, existing plaintext caches, downloaded materials or upstream CLI data. Use encrypted storage for those.

### Course-specific settings

Use style = "network" for project and lab labels or "presentation" for presentation-heavy courses. Otherwise the generic matcher applies. Short course aliases without teaching context are excluded from new imports. Existing weak matches are marked for review. Titles with multiple candidate courses are skipped.

Optional fields in [courses.CODE] use relative paths with forward slashes. records points to the Hydro list relative to the course folder. receipts points to the network results directory relative to project1. archive and archive_note are relative to each project folder. When archive_note is configured the accepted record URL must occur there before a package comparison is reported. A missing comparison is unknown. See [setup](setup.md) for the ready-to-use Windows connector.

## Blackboard review

Run these on demand in the activated environment.

```shell
companion sync --only bb
companion tasks --attention action
companion tasks --history --all-terms --state unknown --json
companion tasks --attention archive
companion review dismiss "COURSE:COLUMN"
companion tasks --attention dismissed
companion review restore "COURSE:COLUMN"
```

Use the exact local assignment ID from JSON. Preferences live in the account and term database, survive refresh, and are removed by clear all. They affect reminders only. The MCP has no dismissal tool. Use campus_tasks with history, allTerms and state for exact state counts. The broader category unknown includes mixed and in-progress attempts. Default tasks follow the date window and include undated items matching the current course title. For a complete audit use history and allTerms together.

- **state** comes from attempt evidence. For an unresolved 404 the helper may read My Grades and the current student's own linked receipt page. It checks course, user, column and title where available. A title match only suggests review. Missing pages, hidden items, blank grades and absent receipts cannot establish non-submission. Receipt matching covers only the displayed page. Page contents and receipt identities are discarded. The existing empty individual form check remains separate.
- **visibility** records content access when checked. A 403 does not reveal why the item was restricted.
- **validity** uses the configured term window. Dates more than 60 days before its start or explicit older course terms without a current or future deadline suggest historical items. For unresolved items a numeric suffix like (1) or _2 plus a submitted/completed base title in the same course suggests a possible copy. These are heuristics. The source records stay separate.
- **attention** separates action, review, archive, dismissed and done. Check coverage and warnings even when no action is listed.

中文速查：用 `--history --all-terms --state unknown --json` 核查全部未知项。按 `attention` 分开处理明确待办、待复核、历史、已忽略和已完成。疑似副本不会继承提交状态。仅在确认后使用本地 `review dismiss`，用 `review restore` 撤销。两者只对当前账号和学期生效。
