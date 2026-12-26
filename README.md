# SUSTech Companion

[Review uncertain Blackboard tasks](docs/adapters.md#blackboard-review)

[Migration, backup, restore and upgrades](docs/maintenance.md)

[中文指南](README.zh-CN.md) · [Configuration & adapters](docs/adapters.md) · [Privacy](SECURITY.md) · [Contributing](CONTRIBUTING.md)

A local academic assistant for Southern University of Science and Technology. Ask **“What changed since I last checked, what have I submitted, and what needs my attention?”** Use the terminal directly or connect an agent over stdio.

- Compare TIS schedules and exams with Blackboard submissions, notices and deadlines. Keep timestamps and incomplete reads visible.
- Inspect degree progress and download selected materials incrementally. The MCP server can list materials but cannot download them.
- Optionally match course mail, project folders and saved OJ receipts. Distinguish an accepted run from later failures. No background jobs.

Unofficial and independent. This is a source-available, **noncommercial** release. Review [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) before use.

## Quick start

**No Git?** Download the **-complete.zip** asset from [Releases](https://github.com/LiaoZiqi-GZFLS/sustech-companion/releases), verify the SHA-256 file, extract it and run `python bootstrap.py`. Python 3.12+, Node 24, npm and network access are required. GitHub's automatic source ZIP is incomplete.

Activate the environment as below. Try `companion demo` without an account. Use `companion setup` to log in and review course matches. See the [setup guide](docs/setup.md) for Codex, Claude Desktop, Cursor, and the optional Windows Codex Outlook adapter.

### Git installation

Use Git, Python 3.12+ and Node 24 with npm. Start in a trusted directory. Review the pinned submodule and npm lifecycle scripts before installation.

```sh
git clone --recurse-submodules https://github.com/LiaoZiqi-GZFLS/sustech-companion.git
cd sustech-companion
python bootstrap.py
```

Activate the checkout's environment with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in bash. No global CLI or agent configuration is installed.

```sh
companion doctor
companion init
node vendor/sustech-cli/dist/cli.js auth status
# Only if you need to sign in, use the interactive terminal
node vendor/sustech-cli/dist/cli.js auth login
companion sync
companion brief --days 14
companion tasks --history
companion updates --days 7
companion changes --after 0
```

The first uncached query can initialize a snapshot. Use `sync` for a fresh read and `status` for coverage. Add `--json` to snapshot commands. The default calendar uses Asia/Shanghai. Some classes have no reliable term label. Review `tasks --all-terms --history` for ambiguous cases. An unknown individual attempt does not establish that a group missed its submission.

## Agent setup

Add the [Skill](skills/sustech-companion/SKILL.md) to a compatible client and register an **absolute** command path. Example for a TOML client:

```toml
[mcp_servers.sustech-companion]
command = "/absolute/path/sustech-companion/.venv/bin/companion"
args = ["mcp"]
```

On Windows use the absolute path to `.venv/Scripts/companion.exe` with forward slashes. Use a private chat. Agent results can contain personal data. The server opens no TCP port.

| Tool group | MCP tools |
| --- | --- |
| Snapshot | campus_sync, campus_status, campus_changes |
| Planning | campus_brief, campus_courses, campus_exams, campus_tasks, campus_updates |
| Evidence | campus_links, campus_materials, campus_degree |

## Architecture

```mermaid
flowchart LR
  A[Terminal or Agent] --> B[Python CLI / stdio MCP]
  B --> C[Local SQLite snapshots]
  B --> D[Pinned CLI fork]
  D --> E[TIS and Blackboard]
  B --> F[Academic notices and calendar]
  G[Opt-in mail and local evidence] --> C
```

The [fork](https://github.com/LiaoZiqi-GZFLS/sustech-cli) tracks [wormforce/sustech-cli](https://github.com/wormforce/sustech-cli). The gitlink pins a reviewed revision because parts of the Blackboard adapter depend on internal modules. The Python package is installed in editable mode and needs the built submodule. A detached wheel alone is insufficient. See [adapter limits](docs/adapters.md) before relying on submission or credit information.
