# CS2 KillCut

> 丢一个 `.dem`，自动剪出 CS2 击杀集锦。

[![CI](https://github.com/Tinkles12/cs2-killcut/actions/workflows/ci.yml/badge.svg)](https://github.com/Tinkles12/cs2-killcut/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

CS2 KillCut 读取 Counter-Strike 2 的 `.dem` 回放，自动定位目标玩家的击杀/多杀，驱动本地 CS2 逐段渲染录制，再用 FFmpeg 剪成带片头、选手数据条、转场和可选 BGM 的高光视频。

这是一个命令行工具，适合想把整场 demo 快速整理成击杀集锦、又不想手动找 tick、切视角、录屏和剪辑的玩家。

![CS2 KillCut preview](docs/preview.jpg)

<sub>示例片段：Tinkles 的 AWP 击杀，1920×1080 / 60fps，默认使用 CS2 原生 HUD 和击杀信息，并叠加小尺寸命中准星。完整示例成片约 1 分 45 秒，来自 `dust2awp.dem`。</sub>

<details>
<summary>查看片头标题卡</summary>

![CS2 KillCut intro card](docs/intro.jpg)

</details>

## 工作流程

```mermaid
flowchart LR
    A[".dem 文件"] --> B["demoparser2<br/>解析击杀与回合"]
    B --> C["高光筛选<br/>合并连杀 / 计算 tick 区间"]
    C --> D["CS2 Video Generator<br/>CS2 引擎回放并离线渲染"]
    D --> E["FFmpeg + Pillow<br/>片头 / 数据条 / 转场 / 配乐"]
    E --> F["MP4 击杀集锦"]
```

## 功能

- 自动解析 `player_death`、`round_start`、`round_end`。
- 默认选择击杀最多的玩家，也可以用名字/SteamID 指定。
- 按武器筛选，例如只剪 AWP 击杀。
- 同一回合内相邻击杀自动合并成多杀高光。
- 按多杀、AWP、爆头、盲狙、穿墙、跳杀等加权评分，选出 Top N。
- 通过 [CS2 Video Generator (CSVG)](https://github.com/CS2OpenDev/CS2VideoGenerator) 调用 CS2 引擎回放：
  - tick 精确；
  - 引擎离线渲染（`startmovie`），不是 OBS 录屏；
  - 支持指定观战玩家、HUD 风格和逐片段录制。
- 默认使用 CS2 原生 HUD 和原生击杀信息（`--hud full`）。
- 每个击杀叠加一个小尺寸命中准星；数据条放在底部居中，尽量不挡住原生 HUD。
- KILL 大字播报、闪白和合成提示音作为可选效果，需要时可单独开启。
- 自动生成片头、片尾和每个片段的数据条，支持中文玩家名。
- 可选背景音乐混音。
- 自动选择可用编码器：优先 `libx264`，没有时用 NVIDIA `h264_nvenc`。
- 支持复用已录制片段重新剪辑，不用重新打开 CS2。
- 支持 `plan` 只分析不出片，方便先看高光清单。

## 环境要求

| 项目 | 说明 |
|---|---|
| 系统 | Windows 10/11（自动录制后端 CSVG 的 win-x64 包） |
| 游戏 | 已安装 Counter-Strike 2，且当前 Windows 用户已登录本机 Steam |
| Python | 3.10+；安装脚本推荐用 Python 3.12 |
| 包管理器 | [uv](https://docs.astral.sh/uv/) |
| 录制依赖 | [CS2 Video Generator](https://github.com/CS2OpenDev/CS2VideoGenerator)（安装脚本自动下载） |
| 剪辑依赖 | FFmpeg + ffprobe（安装脚本自动下载完整构建） |
| 网络 | 首次安装需要下载 Python 包、CSVG 和 FFmpeg |

> 仓库不包含任何 `.dem` 文件或游戏素材。第一次安装环境后，后续日常使用只需要提供 `.dem`。

## 快速开始

在 PowerShell 中执行：

```powershell
git clone https://github.com/Tinkles12/cs2-killcut.git
cd cs2-killcut
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

安装脚本会：

1. 创建 `.venv` 并安装 `killcut` 及 Python 依赖；
2. 下载 CSVG 到 `.tools\csvg`；
3. 下载 FFmpeg/ffprobe 到 `.tools\ffmpeg`。

完成后先自检：

```powershell
.\.venv\Scripts\killcut.exe doctor
```

`csvg doctor` 里的 InEngine 验证状态和帧格式提示是 CSVG 自己的已知说明；只要没有 FAIL，就可以继续。第一次启动 CS2 时 CSVG 会临时修改游戏文件并在结束后恢复，详见下面的[安全说明](#安全说明)。

## 使用

### 1. 看 demo 里有哪些玩家

```powershell
killcut players "D:\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\dust2awp.dem"
```

### 2. 先看高光计划（不录制）

```powershell
killcut plan "D:\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\dust2awp.dem" --weapon awp --top 0 --json out\plan.json
```

示例输出：

```text
Map: de_dust2 · 16 rounds · 122 kills
Player: Tinkles (76561198987445148) · 29 kills · 17 AWP · selected by auto (top fragger)
Highlights: 16 clips · 17 kills · 1:40 of gameplay · weapon filter: AWP

  #   R  CLIP          KILLS   LENGTH    START  WEAPONS
  1   3  SOLO KILL         1     6.0s   185.2s  AWP
 ...
 13  12  DOUBLE KILL       2    10.2s  1173.9s  AWP
 ...
```

### 3. 录制并自动剪辑

不指定玩家时自动选击杀最多的人：

```powershell
killcut render "D:\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\dust2awp.dem" --weapon awp --top 0 --out out\dust2awp.mp4
```

指定玩家、加了 BGM 和标题：

```powershell
killcut render "D:\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\dust2awp.dem" `
  --player Tinkles --weapon awp --top 0 `
  --title "DUST2 AWP" --music bgm.mp3 --out out\dust2awp.mp4
```

默认输出到 `out\<demo 文件名>_<玩家名>.mp4`。

## 命令参考

```text
killcut players <demo.dem>
killcut plan    <demo.dem> [高光参数] [--json PATH]
killcut render  <demo.dem> [高光参数] [录制/剪辑参数]
killcut doctor  [--no-csvg-doctor]
```

### 高光参数

| 参数 | 默认值 | 说明 |
|---|---:|---|
| `--player`, `-p` | 自动选击杀最多者 | 玩家显示名、前缀或 SteamID |
| `--weapon`, `-w` | 无 | 只保留指定武器，可重复，例如 `--weapon awp --weapon ssg08` |
| `--chain-gap` | `8` 秒 | 同回合内相邻击杀不超过该间隔时合并成一段 |
| `--pre` | `4` 秒 | 第一次击杀前多录的游戏时间 |
| `--post` | `2` 秒 | 最后一次击杀后多录的游戏时间 |
| `--min-kills` | `1` | 少于该击杀数的片段丢弃 |
| `--top` | `12` | 按评分取前 N 段；`0` 表示全部，按时间顺序输出 |

### 录制/剪辑参数

| 参数 | 默认值 | 说明 |
|---|---:|---|
| `--out PATH` | `out\<demo>_<player>.mp4` | 输出视频 |
| `--work-dir PATH` | `<demo名>_<玩家名>_work` | 工作目录，保存分析、原始录制和剪辑素材 |
| `--music PATH` | 无 | 可选背景音乐，循环混入游戏原声 |
| `--title TEXT` | 玩家名 | 片头主标题 |
| `--fps` | `60` | 输出帧率 |
| `--width` / `--height` | `1920` / `1080` | 输出分辨率 |
| `--speed` | `1.0` | 回放速度；`0.5` 表示 2 倍慢动作（CSVG 逐帧渲染） |
| `--hud` | `full` | HUD 预设：`full`（默认，原生 HUD + 击杀信息）、`minimal`、`clean`、`none` |
| `--clip-options` | 无 | 直接传 CSVG 的 clipOptions 字符串，覆盖 `--hud` |
| `--no-kill-feedback` | 关闭 | 关闭自定义命中准星以及所有可选击杀效果 |
| `--kill-banner` | 关闭 | 开启顶部大号 KILL 播报 |
| `--kill-flash` | 关闭 | 开启击杀瞬间闪白 |
| `--kill-sound` | 关闭 | 开启合成击杀提示音 |
| `--encoder` | `auto` | `auto`、`libx264`、`h264_nvenc` |
| `--no-intro` / `--no-outro` | 关闭 | 不生成片头/片尾 |
| `--skip-capture` | 关闭 | 复用工作目录里已经录制好的片段 |
| `--skip-edit` | 关闭 | 只录制，不运行 FFmpeg 剪辑 |
| `--capture-provider` | `InEngine` | CSVG 捕获提供者；通常保持默认 |
| `--force` | 关闭 | 跳过 CSVG 的版本兼容性阻断 |
| `--csvg` / `--ffmpeg` / `--ffprobe` | 自动发现 | 手动指定工具路径 |
| `--cs2-root` / `--steam-dir` | 自动发现 | 手动指定 CS2/Steam 目录 |

HUD 预设对应 CSVG 的 flags：

- `full` = `Default`：X 光、第一人称、原生 HUD、助攻（默认）；
- `minimal` = `NoHudDefault`：保留击杀提示，隐藏大部分 HUD；
- `clean` = `TrueViewEnabled,XrayEnabled`：干净画面 + X 光；
- `none` = `TrueViewEnabled`：尽量无 HUD。

### 击杀反馈

默认只叠加一个**小尺寸命中准星**，击杀信息使用 CS2 游戏原生 HUD。大号 KILL 播报、闪白和合成提示音都已默认关闭，需要时可单独打开：

```powershell
--kill-banner   # 顶部 KILL 播报
--kill-flash    # 击杀瞬间闪白
--kill-sound    # 合成提示音
```

如果连小命中准星也不想要，加 `--no-kill-feedback`。底部数据条位于画面底部居中，避免遮挡左下角生命值和右下角弹药等原生 HUD。

## 输出结构

`render` 会在工作目录保留中间产物，方便重剪：

```text
out/
├── dust2awp_Tinkles.mp4
└── dust2awp_Tinkles_work/
    ├── analysis.json
    ├── csvg-compilation.json
    ├── captures/            # CSVG 原始录制
    ├── edit/
    │   ├── cards/           # 片头、片尾、数据条 PNG
    │   ├── clips/           # 每个高光片段
    │   ├── kill_feedback/   # 命中准星及可选的击杀播报/闪白/提示音素材
    │   ├── intro.mp4
    │   ├── outro.mp4
    │   └── master.mp4
    └── logs/                # capture.log / edit.log
```

只改剪辑风格时可以用：

```powershell
killcut render "D:\...\demo.dem" --player Tinkles --skip-capture --music new.mp3 --out out\new.mp4
```

它会重新生成标题卡、数据条和所有转场，但不会重新录制 CS2。

如果改变了帧率、分辨率、HUD、速度、武器筛选或 `--top` 等会影响录制内容的参数，`--skip-capture` 会拒绝复用旧片段并提示你重新录制，避免拼入错误的素材。

## 安全说明

录制由独立的开源项目 CS2 Video Generator 完成。使用时需要了解：

- CSVG 为控制 demo 回放，会**临时**修改 CS2 安装：
  - 向 `gameinfo.gi` 添加插件搜索路径；
  - 安装录制插件到游戏目录；
  - 修改 `game/core/cfg` 相关配置。
- 它会以 `-insecure -novid -allow_third_party_software` 启动 CS2（仅本地回放，不连接对局服务器）。
- 启动前会备份将要修改的文件，结束后恢复；你也可手动备份/恢复/清理：

```powershell
.tools\csvg\csvg-0.10.1-win-x64\csvg.exe backup
.tools\csvg\csvg-0.10.1-win-x64\csvg.exe restore --all
.tools\csvg\csvg-0.10.1-win-x64\csvg.exe cleanup
```

- **不要在录制期间连接 VAC 安全服务器**，也不要把修改后的 CS2 安装拿去正常匹配。
- 如果录制异常退出、游戏没有恢复，请先运行 `csvg restore --all`，或在 Steam 中“验证游戏文件完整性”。
- 本项目没有作弊、绕过检测或服务器通信功能，也不与 Valve 存在关联。
- 如对账号风险敏感，建议使用不常用的 Steam 账号在离线/本地 demo 场景下录制。请自行评估并承担使用第三方录制插件的风险。
- 背景音乐请使用你有权使用的素材。

## 常见问题

### `Access to the path ... is denied`

CSVG 需要修改 CS2 游戏目录并写入当前用户配置。请确认：

1. 用普通 PowerShell 运行，而不是受限沙箱；
2. 当前 Windows 用户对 CS2 安装目录和 `%LOCALAPPDATA%\Cs2VideoGenerator` 有写权限；
3. 文件没有被只读属性、安全软件或文件完整性级别限制。

如果 PowerShell 能往游戏目录写文件，但 `python` / `csvg` 写不进去，可能是项目目录带有低完整性标记（`icacls <目录>` 里出现 `Mandatory Label\Low Mandatory Level`）。把项目复制到一个普通目录后再运行。

如果之前录制中断，先执行 `csvg restore --all`。

### 找不到玩家

先运行：

```powershell
killcut players demo.dem
```

然后复制准确的名字或 SteamID 传给 `--player`。名字带特殊符号或中文时用双引号包起来。

### 没有生成视频，提示 Expected N clips but found M

至少有一个片段录制失败。打开工作目录下的 `logs\capture.log`，搜索 `fail` 或 `Access`。多数情况下是 CS2 启动失败、目录权限或 CSVG 与当前 CS2 版本不兼容。可尝试更新 CSVG 或运行 `csvg doctor`。

### 没有可用的 H.264 编码器

安装完整 FFmpeg（包含 `libx264`），或使用：

```powershell
killcut render ... --encoder h264_nvenc
```

仅当你使用 NVIDIA 显卡且当前 FFmpeg 支持 NVENC 时可用。

### FFmpeg 报 PNG decoder not found

个别软件附带的精简 FFmpeg 不带 PNG 解码器。本工具的数据条和标题卡是 PNG，请使用完整 FFmpeg 构建；`doctor` 也会报告当前路径。

### 第一次安装下载失败

安装脚本从 GitHub Releases 下载 CSVG 和 FFmpeg。如果网络访问 GitHub 不稳定，可以手动下载：

- CSVG：<https://github.com/CS2OpenDev/CS2VideoGenerator/releases>
- FFmpeg：<https://github.com/BtbN/FFmpeg-Builds/releases>

解压到 `.tools\csvg` 和 `.tools\ffmpeg`，然后运行 `killcut doctor`。`killcut` 会自动在这些目录里递归查找可执行文件。

## 开发

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.venv\Scripts\python.exe -m pytest
```

代码结构：

```text
src/killcut/
├── cli.py          # 命令行入口
├── demo.py         # demoparser2 事件解析
├── highlights.py   # 高光合并、评分和筛选
├── planning.py     # 计划 JSON / CSVG compilation.json
├── render.py       # 录制 → 剪辑流水线
├── editor.py       # FFmpeg 片段处理、拼接和混音
├── cards.py        # 片头/片尾/数据条（Pillow）
└── tools.py        # 工具发现、CS2/Steam 探测、进程运行
```

测试只覆盖解析结果之外的纯逻辑和卡片生成，不会启动 CS2。

## 致谢

- [CS2 Video Generator](https://github.com/CS2OpenDev/CS2VideoGenerator)：CS2 demo 回放与离线录制后端（MIT）。
- [demoparser2](https://pypi.org/project/demoparser2/)：CS2 demo 解析库。
- [FFmpeg](https://ffmpeg.org/)：编码、拼接和混音。
- [Pillow](https://python-pillow.org/)：标题卡和数据条绘制。

## License

[MIT](LICENSE)

---

## English (short)

CS2 KillCut turns a Counter-Strike 2 `.dem` file into an automatically edited kill highlight reel. It finds a player's kills with `demoparser2`, groups multi-kills into tick ranges, drives [CS2 Video Generator](https://github.com/CS2OpenDev/CS2VideoGenerator) to render those ranges in the CS2 engine, and edits the result with FFmpeg and Pillow. It is a Windows-first CLI. See the Chinese sections above for setup, safety notes and all options.
