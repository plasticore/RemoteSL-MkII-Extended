# Live 13.0b29 原生 Step Sequencer 调查

本机 2026-12-17。运行时只枚举类成员，没有向当前工程写入音符或转换 Clip。筛选词为 step、seq、row、midi_clip、pattern、grid、clip_type、convert。本机原始日志未随仓库分发。

- Remote Script 能读取 Live.Clip.MidiClipType.step_sequencer 以及 Clip.midi_clip_type，支持类型变化监听。在 Clip、Clip.View、ClipSlot、Song 等检查对象上未发现逐步读写或行集合入口。内置 ableton/v3/control_surface/components/note_editor 明确对该类型禁用普通 MIDI 音符编辑。
- 本机 App-Resources/Schema/13.0_13013.txt 9058–9086 行的 Rows、Steps、StepList 是工程存储结构。每步的 IsOn、Velocity、Chance、PitchDeviation、Offset、Length、Repeat、Span、RepeatVelocityRamp 都是基础类型。行级 IsActivated 和 IsSoloed 等使用 Remoteable 类型。程序里另有 StepSequencerRowRemoteMappings 符号。不能因此推定单步可 MIDI Learn，也不能从工程字段推出 Python 方法。
- [官方 Beta 说明](https://www.ableton.com/en/release-notes/live-13-beta/) 对 Extensions SDK 和 Python Remote Script 需分开理解。[SDK 入口](https://ableton.github.io/extensions-sdk/) 在本次访问中指向 Centercode 测试资料，未验证完整 SDK 类型声明。没有断言所有外部接口均不可能。
- 保留原生 Clip，避免自动转换导致行长、播放方向、重复等发生变化。现有即时编辑路径是普通 MIDI 音符 Clip。未实现原生逐步写入，也未采用屏幕坐标点击或修改实时工程文件。后续应先以空白工程确认 MIDI Map 是否可选择单步，或在新版接口里找到对应的行和步对象，再测试开关、撤销、切行和 LED 回读。
