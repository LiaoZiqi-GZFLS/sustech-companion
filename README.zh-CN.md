# 南科大个人教学助手

[复核 BB 未知状态及管理本地提醒](docs/adapters.md#blackboard-review)

[旧版迁移、备份、恢复与升级](docs/maintenance.md)

[English](README.md) · [数据源与配置](docs/adapters.md) · [隐私边界](SECURITY.md)

适合在需要时问一句“最近有什么通知，哪些作业交了，接下来要做什么”。也可以完全用命令行查询。项目独立于学校，采用 [PolyForm Noncommercial 1.0.0](LICENSE)，仅限许可允许的用途。

## 快速开始

从 [Release](https://github.com/LiaoZiqi-GZFLS/sustech-companion/releases) 下载 **-complete.zip** 附件可免 Git 安装。解压后运行 `python bootstrap.py`，仍需 Python 3.12+、Node 24 和网络。在 Windows 运行 `.venv/Scripts/companion demo` 无需登录。运行 `.venv/Scripts/companion setup` 进入向导，然后执行 `.venv/Scripts/companion sync`。详见 [安装、课程映射、Agent 与 Outlook 接入](docs/setup.md)。

## Git 安装

准备 Git、Python 3.12 以上版本、Node 24 和 npm。安装会在当前工程创建虚拟环境，编译指定提交的 CLI 子模块。不会注册后台任务或覆盖已安装的 Skill。

```powershell
git clone --recurse-submodules https://github.com/LiaoZiqi-GZFLS/sustech-companion.git
cd sustech-companion
python bootstrap.py
.venv/Scripts/companion doctor
.venv/Scripts/companion init
node vendor/sustech-cli/dist/cli.js auth status
```

如果没有登录，请在本人终端运行 `node vendor/sustech-cli/dist/cli.js auth login`。上游 CLI 使用自己的凭据存储，已有登录时无需重新登录。切勿把密码或校邮授权码发给助手。

## 常用查询

在 PowerShell 激活 `.venv\Scripts\Activate.ps1`，或在以下命令前加上 `.venv/Scripts/`。Linux 和 macOS 使用 `. .venv/bin/activate`。

```sh
companion sync
companion status
companion brief --days 14
companion exams
companion tasks --history
companion updates --days 7
companion changes --after 0
companion degree
companion courses
companion materials --course CS101 --mode folders
companion links --refresh
```

- 首次无缓存时可能触发同步。后续按需调用 sync，或用 sync --only bb 单独更新。单源同步后其他来源可能尚无数据。
- 先看覆盖范围和读取时间。部分读取失败时保留历史结果。个人未尝试、小组已提交和无法读取应区别看待。学分分析仅作参考。
- 课件按目录选择。先用 folders 获取目录编号，再加 --folder 编号 和 --mode list。明确需要保存时改为 --mode sync。verify 会重新下载核验。同一课程请避免并发写入。
- 默认不读邮箱和本地项目。按[适配说明](docs/adapters.md)设置课程、可选路径和回执类型。links --refresh 只刷新本地证据，不会访问实时 OJ 或自动拉取邮箱。
- 接入 Agent 时参考 [MCP 配置](README.md#agent-setup)，按需安装 [Skill](skills/sustech-companion/SKILL.md)。不要覆盖同名的个人定制版本。

## 示例

> 汇总未来两周的考试和作业，先列需要我确认的项目。把有提交凭证、仅发现本地文件和平台状态未知的任务分别列出。

建议先运行一次 sync 建立基线。后续用 changes 查看变化，检查公告是否更新截止时间。所有日期按北京时间解释。个人数据仅应在受信任的环境中使用。

### 隐私和复核

使用 Git 递归克隆。GitHub 自动生成的源码 ZIP 缺少子模块。运行 `companion tasks --category overdue` 查看过期且个人未尝试的记录，其他分类为 pending、submitted、unknown。小组提交需要单独核对。若 missingSources 非空，不能根据空结果判断没有安排。用 `companion links --all` 读取全部匹配，默认隐藏候选文件名和邮件原题。仅在本人终端按需使用 --details。[缓存清理、解绑、回填与加密配置](docs/adapters.md#private-output-retention-and-recovery)。
