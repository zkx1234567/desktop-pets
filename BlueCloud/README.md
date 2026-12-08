# Codex 桌宠完整工程

版本：2026-11-11 打磨版。平台：Windows x64。

## 直接运行
解压后双击 BlueCloud.exe，不需要安装 Python。不要在 ZIP 内直接运行。
Start-Blue-Cloud.cmd 是同目录启动入口。

## 工程内容
- blue_cloud.py：Win32 外壳——透明分层窗口、鼠标输入、右键菜单、系统托盘、控制面板、设置保存。
- pet.py：桌宠的“大脑”和渲染器（状态机、巡游、互动、提醒、专注计时、合成画面），不依赖 Win32，可离线模拟。
- anim.py：缓动、阻尼弹簧（挤压拉伸/倾斜）、帧采样。
- effects.py：粒子（爱心、星星、Zzz、彩纸、尘土）、对话气泡、脚下阴影。
- sprites.py：切分雪碧图、按脚底基线对齐各动作行、按缩放预生成帧。
- physics.py：重力、回弹、水平惯性与撞墙反弹。
- actions.py：各动作的状态与时长。
- lines.py：全部台词。
- agent_lines.py：Agent / 电脑操作感应的台词（由 Antigravity 撰写，22 类）。
- agent_watch.py：只读跟读 ~/.codex/sessions 下的 rollout 记录 + 进程快照，推断 Codex 的工作状态；也可单独运行：`python agent_watch.py` 实时打印，`python agent_watch.py 某个rollout.jsonl` 回放。
- pet_agent.py：Agent 感应在桌宠上的表现（工作姿势、道具、状态标签、全屏隐藏、陪打字）。
- agent_sheet.py：把所有 Agent 状态渲染成一张总览图。
- settings.py：设置读写（%APPDATA%\BlueCloud\settings.json）。
- preview.py：不开窗口，把所有动作渲染成一张总览图，用于检查动画。
- test_core.py：物理、动作、弹簧、设置以及整套交互流程的模拟测试。
- test_agent.py：工具分类、rollout 回放、在线/离线、各工作姿势、聊天/出错/打字/全屏/双宠联动的测试。
- spritesheet.png / blue_cloud.ico：动画素材与图标。
- BlueCloud.spec / Build.cmd / requirements.txt：构建配置与依赖。
- 使用说明.txt：交互操作。

## 从源码运行或构建
安装 Python 3.12 x64（或在工程目录建好 .venv），然后：

    python -m pip install -r requirements.txt
    python blue_cloud.py
    python test_core.py
    python test_agent.py
    python agent_sheet.py agent.png
    python preview.py preview.png

双击 Build.cmd：安装依赖、跑测试、打包，并把新的 BlueCloud.exe 放回工程目录。构建需要网络下载依赖。
Build.cmd 会优先使用工程目录下的 .venv。

## 开机自启动
如果之前配置过启动快捷方式，它仍指向旧位置的 BlueCloud.exe，本工程不会修改它。
若要改用新版：按 Win+R，输入 shell:startup，把新 BlueCloud.exe 的快捷方式放进去，并移除旧快捷方式，避免重复启动。

## Agent 感应（2026-12-08）
- 状态来源：Codex 自己写的 rollout JSONL（task_started / reasoning / custom_tool_call 与 function_call / *_output / item_completed / task_complete / turn_aborted）。exec 工具里的 `tools.apply_patch`、`tools.exec_command`、`tools.web__run` 等决定道具；只读命令（Get-Content、rg、ls……）算“读代码”。
- 只看今天和昨天目录里 20 分钟内改过的文件；新发现的文件静默回放最后 256 KB 以确定当前阶段；15 分钟没有新记录的会话不算活跃，30 分钟不增长就不再跟踪。
- 每 3 秒做一次进程快照：没有 codex 进程就进入离线，清空会话，桌宠不再响应。
- 打字检测：GetLastInputInfo 变化而鼠标没动记为一次按键，2 秒内 5 次算在打字；全屏用 SHQueryUserNotificationState。
- ClawdPet 端是同一套状态机（AgentWatch.cs，读 ~/.claude/projects）。

## 本版改动
动画
- 所有动作行按脚底基线对齐，切换动作不再上下跳动；动作之间有短暂交叉淡入。
- 全身使用阻尼弹簧做挤压/拉伸：起跳前下蹲、腾空拉长、落地压扁回弹；拖动时身体像被拎着一样摆动。
- 跳跃按上升/最高点/下落切换帧；走路有加减速，步频跟随实际速度，转身和撞墙有反馈。
- 待机改为慢呼吸 + 随机眨眼 + 偶尔的小动作；睡觉有入睡过渡、深呼吸和飘起的 Zzz。
- 用上了雪碧图里原先闲置的四行：摔晕、小动作、冒汗（被拎起/专注）、思考。
- 脚下阴影随高度变化；落地有尘土；庆祝有彩纸；抚摸有爱心；摔晕有星星。

功能
- 对话气泡：按时间段问候、互动回应、闲聊，可在菜单关闭；点击气泡可提前关掉。
- 抚摸：鼠标在 Codex 身上来回蹭几下。
- 抛掷：拖动后带速度松手会被甩出去，撞墙反弹，从高处摔下会晕一会儿。
- 跟随鼠标、三档大小、窗口置顶开关。
- 专注计时（25/50 分钟）：Codex 陪你埋头工作，结束时庆祝并弹出托盘通知。
- 整点报时、每 30/45/60 分钟休息提醒。
- 离开电脑 5 分钟 Codex 自动睡着，回来时醒来迎接。
- 亲密度：互动累积，升级有提示。
- 设置、位置、亲密度自动保存，下次启动恢复。

和 Clawd 桌宠互动
- 两个程序用同一条注册窗口消息 `DesktopPetLink.v1` 通信：wParam 低字节 1 = 位置广播（每 0.2 秒，
  lParam 低 16 位是身体中心 x、高 16 位是脚底 y，物理像素；wParam 第二字节是标志位 1 睡着 / 2 忙 / 4 腾空 / 8 自己的 AI 正在干活），
  2 = 事件（第二字节是事件号，第三字节是参数）。
- 事件号：1 打招呼、2 聊天（参数是对话编号）、3 击掌、4 跳舞由 Codex 发起；5 被摸、6 睡着、7 摔了、
  8 开始专注、9 专注完成、10 被拎起两边都会发；12 是“来找你玩”的请求。
- 新增事件号：20 猜拳（参数低 2 位是 Codex 的手势、高 2 位是 Clawd 的，0 石头 1 剪刀 2 布）、
  21 你追我跑（Clawd 追到发 22，放弃发 23）、24 贴贴、25 一起午睡（谁先醒发 26）、27 Codex 被甩出去撞到 Clawd。
  12 的参数是指定的玩法编号，0 表示随机。
- 第三批事件号：30 赛跑（参数 bit0 = Codex 赢，bit1 = 往右跑）、32 捉迷藏（Clawd 找到发 33，认输发 34；
  Codex 被用户点出来也发 34）、35 送礼物（Clawd 回礼发 36）、37 合唱、38 吓一跳、39 跟我做、
  41 “我在跳舞，一起来”（两边都会发）。
- Agent 事件号：50 自己的 AI 完成一轮（参数是步数，最多 255）、51 自己的 AI 出错。对方标志位带 8 时不会发起游戏。
- 聊天台词在 lines.py 的 TALKS 和 ClawdPet 的 Talks 里各存一半，改动时两边要按编号对齐。
- 对方 1.5 秒没有广播就视为不在。

细节
- 适配系统缩放（高分屏不再变小变糊），面板使用系统主题和微软雅黑。
- 脚底贴着任务栏上沿；画面不变时不重绘，待机约占单核 4%。
