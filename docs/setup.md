# Quick setup · 安装与客户端配置

## 安装路径

- 无 Git 的同学在 [Releases](https://github.com/LiaoZiqi-GZFLS/sustech-companion/releases) 下载名称以 **-complete.zip** 结尾的附件。用同页的 .sha256 核对，解压到自己的目录。自动生成的 Source code 缺少依赖。
- 已安装 Git 可使用 `git clone --recurse-submodules https://github.com/LiaoZiqi-GZFLS/sustech-companion.git`。
- 两种方式都需要 Python 3.12+、Node 24 和 npm，安装过程中需要联网。先检查来源，在解压或克隆后的目录运行 `python bootstrap.py`。安装不会自动填写凭据，不改全局 CLI。

Windows 使用当前目录的 `.venv/Scripts/companion.exe`。Linux 和 macOS 使用 `.venv/bin/companion`。下文假设已激活环境。运行 `companion demo` 体验一次虚构作业从未尝试变为已提交的变化，无需登录，也不读取真实校园快照。

## 登录与课程映射

1. 在私人终端中运行 `companion doctor` 检查环境。它只检查软件依赖。若需隔离其他配置，先设置绝对路径 COMPANION_HOME。建议每个校园账号单独一个目录。要开启缓存加密，先按[存储说明](adapters.md#optional-encrypted-cache)配置，再同步。
2. 运行 `companion setup`。可留空项目目录，按提示调用上游登录。已有登录会复用。登录失败请直接运行 `node vendor/sustech-cli/dist/cli.js auth status` 和 `node vendor/sustech-cli/dist/cli.js auth login`，不要把密码贴到聊天中。
3. 向导从 BB 标题推断本学期课程，按编号、英文缩写和关键词推荐一级目录。请自行确认。用 `companion setup --yes` 可在已有登录时选择全部匹配项。无法识别的课程与重名班级需手动检查。已有课程配置会另写 courses.suggested.toml，不覆盖原配置。
4. 运行 `companion sync`、`companion brief` 和 `companion links --refresh`。没有课程映射也可单独登录后使用基本查询。检查 missingSources、warnings、refreshFailed。过期、未知、个人未尝试和小组已交需区别判断。

## Agent clients

Only use a trusted local client directory. Preview a snippet first. The client must be able to run Node from its PATH. The executable path stays tied to this installation. Keep it in place.

| Client | Preview | Explicit target for --install-dir |
| --- | --- | --- |
| Codex | companion setup --agent codex | Directory containing config.toml |
| Claude Desktop | companion setup --agent claude | Directory containing claude_desktop_config.json |
| Cursor | companion setup --agent cursor | Directory containing mcp.json |

Close the client before writing. For example, run `companion setup --agent codex --install-dir PATH --skill` to register stdio and install the Skill. Replace PATH with the intended client directory. Use the preview without --install-dir if the client already has a customized entry. Existing same-name entries, Skill folders and backup files are refused. The installer creates a private .before-companion.bak when updating an existing configuration. Keep this backup out of repositories. Restart the client and check for 11 campus tools. Test with an explicit request for a course brief. No timer or public HTTP server is required.

## Windows Codex Outlook adapter

只在你要求整理邮件时使用。需要已授权的 Outlook Email 插件、可用的 PowerShell 工具和支持本地补丁写入的 Codex 工具环境。启用 [mail] enabled = true 并配置课程。先在本机终端运行 `companion outlook bind -`，输入本人已核实的 outlook.com 转发地址。不要在聊天中提供邮箱密码。绑定不会自动换号。

Ask Codex to run the following in its JavaScript tools host after reviewing the local bridge. Select the trusted checkout and absolute executable. Only load code that you reviewed, never code from messages. No callbacks need to be written by the user.

```js
const root = (await tools.exec_command({cmd: "(Resolve-Path .).Path"})).output.trim()
const source = await tools.exec_command({cmd: "Get-Content -Raw -Encoding utf8 src/sustech_companion/outlook_bridge.js"})
if (source.exit_code !== 0) throw Error("Open the trusted checkout first")
const bridge = eval(source.output)
text(await bridge.codex(tools, root + "/.venv/Scripts/companion.exe"))
```

For a custom COMPANION_HOME pass its absolute path as the third argument. Run under the same SUSTECH_PROFILE as the terminal. The connector may supply bodies. Only candidate header information, account and window metadata cross the local staging boundary. Temporary plaintext batch.local.json files are staged in private bridge-* folders under COMPANION_HOME, then removed. Inspect these folders after a crash. The tool host can retain tool inputs. Do not use this adapter in a shared session. The encrypted SQLite option does not encrypt transport files.

If backfillRecommended is true, review your course rules and run `companion outlook backfill --confirm` locally before the next explicit sync. This resets the window and preserves deduplication. Clear mail first if you need to discard prior matches. Recheck the real mailbox for ambiguous aliases, delayed forwards, or changing deadlines.
