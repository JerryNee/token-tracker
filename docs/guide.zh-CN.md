# 在多台电脑上记录用量

每台电脑读取自己的本地日志。Git 仓库保存按设备、工具、模型和 UTC 时间段汇总的记录。GitHub Actions 会从这些记录生成 README 和主页统计图。另一台电脑没有运行采集时，这里只能看到它最后一次写入的记录。

[打开在线交互看板](https://jerrynee.github.io/token-tracker/)。每次用量数据更新并通过测试后，GitHub Actions 会重新生成看板。GitHub Pages 只部署生成的单个 HTML 文件。

## 只在本机预览

需要 Python 3.9 或更高版本。Python 3.14 自带 Zstandard 支持。较早的版本可以安装 `zstandard` 或把 `zstd` 放到 PATH 中。缺少解压支持时会跳过压缩会话并发出提示。

```sh
# 查看当前仓库已有的各设备记录
python3 tracker.py --synced --all --devices

# 只读扫描，不写入、不联网
python3 sync.py --dry-run

# 将本机快照合并到本地数据，然后刷新 README、SVG 和离线看板
python3 sync.py --local
python3 report.py --dashboard
```

用浏览器打开 `.preview/dashboard.html`。可以筛选设备和最近 30 天、90 天或全部记录。选中柱形图后，用左右方向键逐段查看数据，按 Esc 回到汇总。网页不请求外部资源。看板与 README 的统计窗口以数据中最近一天为准，命令行的相对日期以今天为准。

## 新增或迁移电脑

1. 每台电脑各自克隆同一个仓库，确认 `git remote -v` 指向要使用的仓库。先检查 `python3 sync.py --help` 包含 `--dry-run`。**老版本不解析选项，运行就会推送**。
2. 第一次用 `python3 sync.py --dry-run --device studio` 查看变化。把 `studio` 换成该机器独有的标签。迁移已有记录时使用原 ID，可以用 `python3 tracker.py --synced --all --devices` 查看。
3. 确认后运行 `python3 sync.py --local --device studio`。成功后标签保存在当前用户的 `~/.config/token-tracker/device`，后续同步无需重复指定。新设备省略标签时会分配随机名称。只读试算不会保存临时名称。
4. 要上传汇总时，先在最新版代码上确认工作分支是跟踪 `origin/main` 的 `main`，再运行 `python3 sync.py`。它用本机日志和远端最新数据重新合并，仅推送 `data/usage.ndjson`。本地手工修订和代码改动不会随同步发布。

已登记的设备沿用以下 ID。修改显示名只需调整 [device.py](../device.py) 中的 `display_name`，不要更换 ID 重新导入同一批日志。

| 显示名 | 历史 ID |
| --- | --- |
| MacBook Pro | `Jerrys-MacBook-Pro-403.local` |
| ROG | `Jerry-de-ROG` |
| XR4Empathy | `XR4Empathy` |

有并发推送时，脚本会在新版本上重新合并，最多尝试三次。工作区有改动时保留本地状态，不会自动暂存或提交它们。处理完本地改动后用 `git pull --ff-only` 更新本地视图。如果本地有未推送的提交，脚本会停止并提示。

如果费用变化明显高于历史水平，先核对设备 ID、归档文件、模型变更和增量。只有确认属于合理补录时才使用 `--allow-cost-spike`。这个选项仅放宽费用阈值，仍会检查数据格式和重复设备。可以用 `python3 sync.py --local --allow-cost-spike` 只在本地写入。

## 日常查询

```sh
python3 tracker.py --today --projects
python3 tracker.py --synced --days 30 --tools
python3 tracker.py --device Jerry-de-ROG --days 90 --daily --models
python3 tracker.py --synced --all --devices
```

本机视图按当地日期读取当前还在磁盘上的会话。同步账本使用 UTC，可能保留已清理的旧日志用量。项目名只在本机视图可用。

## 定时同步

确认更新后的代码已发布、设备已登记且手动同步成功，再设置自动上传。

- **macOS** 可先用 `bash setup_auto_sync.sh --dry-run` 检查配置。执行 `bash setup_auto_sync.sh` 会替换同名 LaunchAgent，安排登录用户每天中午 12 点同步。它在 `~/.local/share/token-tracker/repo` 单独克隆代码，避开后台任务无法读取桌面文件的问题。日志在 `~/.local/share/token-tracker/logs/`。停止任务时运行 `launchctl bootout gui/$(id -u)/com.token-tracker.sync`，移走 `~/Library/LaunchAgents/com.token-tracker.sync.plist` 可阻止下次登录时再次加载。
- **Windows** 在任务计划程序中选择同一用户，程序填 Python 的绝对路径，参数填带引号的 `sync.py` 绝对路径，起始目录填仓库根目录。先验证该用户在非交互运行时能访问 Git 和会话目录。
- **Linux** 可用当前用户的 crontab，例如 `0 12 * * * /usr/bin/python3 /home/me/token-tracker/sync.py`。请替换成实际路径，并确认任务能找到 Git 和 Zstandard。

## 统计口径

- **Claude Code** 读取 `~/.claude/projects` 下的会话和子代理。相同消息 ID 保留用量最完整的一次。
- **Codex** 读取 `~/.codex/sessions` 和 `archived_sessions` 下的 JSONL 及其压缩版本。按轮次识别模型，结合分叉关系、累计值和单次用量过滤历史回放。无法确认模型时保留为 `codex-openai`。
- **Antigravity CLI** 从 `~/.tokentracker/tracker/queue.jsonl` 读取最新的半小时快照。正常扫描只读队列。如果需要先运行已安装的 `tokentracker-cli sync --auto`，可在发布时使用 `python3 sync.py --refresh`。
- **总量** 包含非缓存输入、输出、缓存写入和缓存读取，另外保留来源给出的未分类差额。Codex 输入中的缓存部分单独列出。工具上报的事件次数不能直接当作人的对话数。
- **历史记录** 会按同一设备和时间段合并。Codex 在同一小时内切换模型时，只有新快照覆盖原有各项计数才整体替换。如果日志不完整，保留旧记录并提示。人工核对后可以在本地独立修订。
- **估算** 使用 [pricing.py](../pricing.py) 中的价格快照。未知模型计入用量，费用标记为缺失。订阅实际扣款可能与估算不同。

## GitHub 展示与隐私

运行 `python3 report.py` 会重建 README 的两个 usage 标记之间的内容，以及 `assets/usage*.svg`。个人主页可以用下面的片段引用汇总图。请先在统计仓库中发布这些图片。主页图片只展示累计量、缓存读取、工具分布、设备数和最多 52 周的趋势。

```html
<a href="https://github.com/JerryNee/token-tracker">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/JerryNee/token-tracker/main/assets/usage-compact-dark.svg">
  <source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/JerryNee/token-tracker/main/assets/usage-compact.svg">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/JerryNee/token-tracker/main/assets/usage-dark.svg">
  <img width="100%" src="https://raw.githubusercontent.com/JerryNee/token-tracker/main/assets/usage.svg" alt="My weekly AI coding activity including cache reads">
</picture>
</a>
```

公开仓库中的设备 ID、时间段、模型和计数任何人都能读取。新版同步不写入提示词、会话 ID 或项目路径。历史文件 `data/requests.ndjson` 曾包含项目名和请求 ID，新版不读取也不更新它。此改版不会擦除已有 Git 历史。

## 验证

```sh
python3 -m unittest discover -s tests
python3 report.py --dashboard
```

测试使用临时目录和本地模拟的 Git 远端，不会安装系统任务或推送到 GitHub。
