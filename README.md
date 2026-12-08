# Desktop Pets · Clawd & Codex 桌宠

![Clawd 和 Codex](docs/hero.png)

两只住在 Windows 任务栏上的桌宠：橙色像素小怪 **Clawd**（Claude 吉祥物风格）和蓝色云朵终端 **Codex**。
它们各自是独立的小程序，**完全离线运行**，不联网；同时打开时，两只会在桌面上互相串门、聊天、玩游戏。
它们还能**感应你的 AI 在干什么**：Clawd 看着 Claude，Codex 看着 Codex，思考、改代码、跑命令、等你确认……各有各的动作（见下文「Agent 感应」）。

> 同人作品，与 Anthropic、OpenAI 无关。Claude / Codex 名称与形象归各自所有者。

## 下载运行

到 [Releases](../../releases) 下载 `desktop-pets-windows.zip`，解压后：

| 程序 | 运行 | 依赖 |
|---|---|---|
| `ClawdPet/ClawdPet.exe` | 双击 | Windows 自带的 .NET Framework 4.x，无需安装 |
| `BlueCloud/BlueCloud.exe` | 双击 | 无（已打包 Python 运行时） |

两个都开着，就能看到它们互动。退出：右键桌宠 →「退出」，或在托盘图标上右键。

## Clawd

![Clawd 动作一览](docs/clawd-actions.png)

*Clawd 的 12 种动作：待机、东张西望、散步、跳跃、挥手、跳舞、睡觉、思考、被拎起、下落、落地、开心。*

- **单击** 摸摸它（冒爱心）；**双击** 报时；**按住拖动** 拎起来，松手会掉回任务栏。
- 眼睛会跟着鼠标看；会自己走走停停、跳一跳、跳舞、打瞌睡，深夜更容易睡着。
- **右键菜单**：现在几点、做个动作、和 Codex 玩、番茄钟（25 分钟）、久坐喝水提醒（每 45 分钟）、自由走动、大小（小/中/大）、开机自启。
- 整点报时，隔一阵会冒一句闲聊。
- 设置保存在 `%APPDATA%\ClawdPet\settings.txt`。

技术：C# + WPF（`PetWindow.cs` 主体，`AgentWatch.cs` / `PetAgent.cs` 是 Agent 感应），像素形象全部用代码绘制，没有图片素材。

## Codex

![Codex 动作一览](docs/codex-actions.png)

*Codex 的动作序列（每行一个动作，从左到右是时间帧）：待机眨眼、散步、挥手小跳、开心庆祝、伸懒腰、睡觉、四处张望、思考、抚摸、拖动抛出、摔晕、专注计时。*

- **单击** 挥手小跳；在它身上 **来回蹭** 是抚摸；**拖动后甩出去** 会撞墙反弹，从高处摔下会晕一会儿；**双击** 暂停/继续巡游。
- 挤压拉伸的弹簧动画、脚下阴影、落地尘土、彩纸、爱心、星星等粒子效果。
- 专注计时（25/50 分钟）、整点报时、每 30/45/60 分钟休息提醒；离开电脑 5 分钟会自己睡着，回来时醒来迎接。
- 亲密度系统、跟随鼠标、三档大小、置顶开关；托盘里有控制面板。
- 设置保存在 `%APPDATA%\BlueCloud\settings.json`。

详细操作见 [BlueCloud/使用说明.txt](BlueCloud/使用说明.txt)，工程结构见 [BlueCloud/README.md](BlueCloud/README.md)。

技术：Python + Win32（ctypes）分层透明窗口，Pillow 合成画面，PyInstaller 打包。

## 两只一起玩

两个程序通过 Windows 注册窗口消息 `DesktopPetLink.v1` 广播位置和事件，不走网络。

- 靠近时每隔几分钟碰面一次：打招呼、聊天、击掌、一起跳舞。
- 右键任意一只 →「和 Codex 玩 / 和 Clawd 玩」可以指定：猜拳、你追我跑、贴贴、一起午睡、赛跑、捉迷藏、送礼物、一起唱歌、吓一跳、跟我做。
- 一只被摸，另一只会吃醋；一只跳舞，另一只跟着跳；把 Codex 甩到 Clawd 身上，Clawd 会被吓一跳；一只退出后，另一只会问“回家了吗？”。

消息格式见 [BlueCloud/README.md](BlueCloud/README.md#和-clawd-桌宠互动)。

## Agent 感应

| Clawd ← Claude | Codex ← Codex |
|---|---|
| ![Clawd 的 Agent 状态](docs/clawd-agent.png) | ![Codex 的 Agent 状态](docs/codex-agent.png) |

- **感应谁**：Clawd 感应 Claude（Claude Code 命令行或 Claude 桌面版的 Code 页），Codex 感应 Codex（Codex 桌面版或 `codex exec`）。
- **怎么感应**：只读取本机已有的会话记录（`%USERPROFILE%\.claude\projects`、`%USERPROFILE%\.codex\sessions`），并检查对应进程是否在运行。不联网、不改任何配置、不装 hooks。
- **程序没打开就不响应**：检测不到 claude / codex 进程时感应自动关闭，桌宠照常玩；打开后自动恢复。
- **聊天和干活分开**：没用工具的一轮是「聊天」，桌宠做个说话动作；用了工具的一轮是「干活」，按当前工具换道具——思考（小火花）、改代码（笔记本）、跑命令（滚动绿字的显示器）、读代码（纸和放大镜）、查网页（转动的地球）、派子代理（小分身）、做计划（写字板）、等你确认（跳动的问号）、其他工具（齿轮）。多个会话同时跑时头顶抛接小球。
- **脚下状态标签**：「思考中 · 第 N 步」「工具名 · 用时」「等你确认」。
- **一轮结束**：完成后庆祝并报出步数和用时；出错会摔晕；被中断会吓一跳；超过 10 分钟会提醒一句。
- **两只联动**：一只的 AI 在干活时，另一只不会拉它去玩，偶尔给它加油；完成或出错时另一只也会说一句。
- **电脑操作感应**：你连续打字时陪你一起敲键盘；离开 5 分钟睡着，回来时打招呼；有全屏程序（游戏、视频、演示）时自动淡出隐藏。打字检测只看「有输入且鼠标没动」，不记录按键内容。
- 右键菜单「Agent 感应」里可以分别关掉：工作状态感应 / 状态标签 / 电脑操作感应 / 全屏隐藏。
- 台词由 Antigravity 撰写。

## 从源码构建

**Clawd**（不需要安装任何东西，用系统自带的 `csc.exe`）：

```powershell
powershell -ExecutionPolicy Bypass -File ClawdPet\build.ps1
```

生成 `ClawdPet\ClawdPet.exe`。运行 `ClawdPet.exe --shots <目录>` 可以把所有动作和 Agent 状态渲染成总览图（poses.png、agent.png）；`ClawdPet.exe --watch-test <会话.jsonl> <输出.txt>` 回放一份 Claude 会话记录，输出识别出的状态事件。

**Codex**（需要 Python 3.12 x64）：

```powershell
cd BlueCloud
python -m pip install -r requirements.txt
python blue_cloud.py          # 直接运行
python test_core.py           # 测试
python test_agent.py          # Agent 感应测试
python agent_sheet.py a.png   # Agent 状态总览图
python agent_watch.py         # 实时打印 Codex 状态
python preview.py preview.png # 动作总览图
Build.cmd                     # 测试 + 打包成 BlueCloud.exe
```

## 目录

```
ClawdPet/     Clawd 源码（src/*.cs）与构建脚本
BlueCloud/    Codex 源码、雪碧图、图标、打包配置
docs/         README 用到的图片
```
