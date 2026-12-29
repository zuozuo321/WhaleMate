# V2.3.0 功能导览与声音工坊

当前源码版本由 `app/version.py` 统一管理。Windows 入口为 `dist/WhaleMateV230/WhaleMateV230.exe`，课堂入口为同目录的 `Classroom.cmd`。源码开发可运行 `.\.venv\Scripts\python.exe main.py --demo`。安卓沿用 2.2.1。日常数据保持原路径，升级时先备份并退出旧版。详见 `README.md` 和 `docs/23_使用说明.md`。

- 聊天侧栏搜索标题与消息，首页更新鲸鱼图形，录音和播放收进「音频」。课堂空间提供六个功能页面的独立导览，日常空间保留手机协同。
- 声音工坊显示真实波形，V5 可调 0% 到 120% LoRA 强度，可在 70%、100%、115% 之间随机盲听，再保存与应用参数。`scripts/wm_lora.py` 在内存中恢复或调整权重。请保留本机 `build/gsv` 和外部解释器，模型不随便携包分发。
- 本机 `scripts.check_adapter` 的 V5 单句测试显示，冷启动与预热后的 100% 输出不同。切换 70%、115%、0% 再两次回到 100%，最后两份 WAV 的哈希都与预热后基准一致。该结果只验证本机同一句话的恢复，跨句发音仍需听评。
- 本机手机回环检查已验证配对、重复提交、双向续聊、跨会话记忆、重连和撤销。安卓真机移动网络、实际麦克风与蓝牙播放、在线供应商实连需要分别核验，不以回环或模拟接口替代。
- 再次构建前按 README 运行测试。`scripts/build.ps1` 生成目录式程序，然后分别运行 `scripts/archive.py` 和带 `--portable` 的命令。旧测试终端日志保留在工作目录，源码 ZIP 排除含本机路径的历史输出。

以下保留历次版本日志，旧版入口仅作历史记录。

# V2.2.6 句末保护
启动 dist/WhaleMateV226/WhaleMateV226.exe。保留 build/gsv，安卓继续沿用。services/tone.py 补足 900ms 尾部静音，services/audio.py 补句末标点，ui/session.py 统一增量与最终文字左边界。已缓存语音不变。
56 项定向测试通过。三条 V5 实际合成的 WAV 与 MP3 经本地 Whisper 回转，句尾均可识别。Qt 静音连续播放三段到达 3460/4380/3260 ms 末端。旧版测试同样曾到达播放结束信号，未能确定用户设备截尾原因。需要实际扬声器、蓝牙和安卓听评。

# V2.2.5 双语音引擎
运行 dist/WhaleMateV225/WhaleMateV225.exe，声音与音乐顶部选择 V5 Turbo 即时保存。保留 build/gsv，详情见 docs/21_V5语音.md。手机继续用安卓 2.2.1。原用户配置未改。
scripts/infer.py、services/audio.py 通过常驻工作进程切换引擎。四句中文实测 V5 输出 48 kHz，时长 2.92、2.48、2.36、3.12 秒。六对 CAMPPlus 余弦均值 0.8644，对照 V2.2.4 为 0.8170。两组参考不同，不能推断主观质量。55 项定向测试通过。待本人听评、多音字与英文、手机真机验证。
 
# V2.2.4 跨句音色校准
启动 dist/WhaleMateV224/WhaleMateV224.exe。声音与音乐 → 跨句音色校准。旧安卓端沿用。
scripts/infer.py 复用 CosyVoice2 的 CAMPPlus 说话人特征，每段先用种子 42。1–10 秒且与参考余弦相似度低于 0.70 时依次尝试 137、2026，达到阈值提前结束，保留最贴近参考的候选。阈值为经验值。关闭后恢复单次推理。
四句真实测试，原始参考无逐字稿。与参考平均相似度 0.711→0.741，六对句间均值 0.786→0.817，第三句变化，其余三句保留。模型内部指标不代表口音和文字准确率。逐字稿对照组句间 0.748，未自动切换。Whisper 逐字稿核验超时。54 项定向测试通过。

# V2.2.3 稳定合成
启动 dist/WhaleMateV223/WhaleMateV223.exe。沿用安卓 2.2.1。CosyVoice2 每片段设种子 42，情绪变速默认关闭。声音与音乐页可手动开启。
53 项定向测试通过。本机真实合成 A、B、A、A，三个 A 分别为中性、关心、开心，均为 5 秒，SHA256 相同。不同句子的主观口音待听评。复验 python -m scripts.check_consistency 参考.wav。

# V2.2.2 音色与腔调工坊
dist/WhaleMateV222/WhaleMateV222.exe → 声音与音乐。安卓沿用 2.2.1。
ui/workshop.py 管理试听和参数，services/tone.py 在说话合成后调音。51 项定向测试通过，真实 CosyVoice2 参考合成和四组 WAV 输出通过。未接入 GPT-SoVITS，未验证主观听感。
 
# V2.2.1 手机协同
启动 dist/WhaleMateV221/WhaleMateV221.exe，安卓安装 WhaleMate-V2.2.1-Android.apk，升级后重新配对。详见 docs/21_手机协同.md。
ui/mobile.py 按会话选择历史。services/phone_media.py 调用电脑语音和翻唱引擎。mobile/MainActivity.java 提供会话切换、自动语音和点播。电脑保存共享记忆，手机不复制记忆库。
已通过 python -m scripts.check_mobile、打包版 verify / smoke / demo smoke。临时库实测原音色朗读与《雨爱》片段，经本地回环接口下载，FFmpeg 解码通过。APK v2/v3 验签通过。待安卓真机蜂窝网络及实际听感验证。

# V2.2.0 安卓聊天
见 docs/21_手机协同.md。桌面端启动 dist/WhaleMateV220/WhaleMateV220.exe。手机使用签名 APK。回环双向收发、配对、撤销、重连、记忆和三个启动检查通过。待真机移动网络验证。
# WhaleMate V2.1.11 微信截图导入
启动 dist/WhaleMateV2111/WhaleMateV2111.exe。日常空间 → 记忆中心 → 精确事实 → 导入微信 → 微信截图。Windows 本地中文 OCR，针对浅色桌面微信气泡。先核对文字再保存。11 项回归通过。
# WhaleMate V2.1.10 蓝色大肥鱼
蓝色大肥鱼角色卡已设为默认并写入本机日常空间。群聊规则改为桌面一对一互动。离线增加角色称呼、外观与示例口吻，联网提示测试使用本地构建。23 项相关回归通过。
启动 dist/WhaleMateV2110/WhaleMateV2110.exe。
# WhaleMate V2.1.9 微信记忆导入
关闭旧版后启动 dist/WhaleMateV219/WhaleMateV219.exe，在日常空间选择记忆中心 → 导入微信。操作、限制及撤销见 docs/21_微信导入.md。旧机器人只读 SQLite 会话选择，支持文本、JSON、CSV、JSONL，聊天原文隔离、候选记忆复核、去重和撤销。36 项相关测试通过，包含临时旧库和 300 条虚构消息。仅确认本机旧库文件存在，未读取或导入真实记录。下一步在应用内由用户选择目标会话并核对内容。
# WhaleMate V2.1.8 语音响应和完整朗读
先关闭旧版，运行 dist/WhaleMateV218/WhaleMateV218.exe。说明见 README.md。修复手动朗读截断，识别合成进程复用，后台预加载和参考特征缓存。相关 53 项测试通过。三句原音色静音实测预热 24.53 秒，预热后加载时间 5.61、9.89、12.86 秒，三段均结束且 Whisper 复核内容完整。长文本只验证了分段和排队，不代表所有文本均可正确发音。未测试实际麦克风、扬声器及联网模型。
# WhaleMate V2.1.7 语音对话和翻唱记录
关闭旧版后启动 dist/WhaleMateV217/WhaleMateV217.exe。见 README.md。语音输入默认语音回，连续对话自动收音，文字输入可选始终语音回复。播放记录按会话隔离。129 项相关回归测试通过，三个启动检查通过。
静音测试使用临时库和 Windows 合成问句作为播放器测试音轨及 Whisper 输入，命中测试歌名，原参考 CosyVoice2 无逐字稿回复 4.82 秒且播放进度非零。未实测真人麦克风、真实联网模型、主观音质或重新转换整首歌曲。下一步在实际设备核验延迟和连续收音。
# WhaleMate V2.1.6 自动选曲
启动 dist/WhaleMateV216/WhaleMateV216.exe。已取消逐首确认，公开音轨不写入授权记录。62 项相关测试通过，空库联网实测雨爱自动换源并解码成功，未重跑翻唱。
# WhaleMate V2.1.5 个人非商用曲库
启动 dist/WhaleMateV215/WhaleMateV215.exe。新增 BY-NC、BY-NC-SA 搜索与筛选，网易云成功获取后记住确认版本，曲库发现可清除。保留旧版。曲库与点歌测试 60 项通过，未重新录音或执行全曲推理。
# WhaleMate V2.1.4 翻唱参数对照
启动 dist/WhaleMateV214/WhaleMateV214.exe，先关闭旧版。音乐页可选微信版常规或桌面版。已通过 226 项测试、三项打包启动检查和两首真实短片段静音测试。后续需要同源试听与长曲性能验证。详见 docs/21_翻唱预设.md 和 docs/regression214.txt。
# WhaleMate V2.1.3 已授权网易云版本
启动 dist/WhaleMateV213/WhaleMateV213.exe。旧版交付保留。音乐发现开关同时控制聊天联网，确认版本使用 services/verified_song.py，记录按空间存储，不打包授权、歌曲、成品。
验证 224 项通过，解压后 --verify、--smoke、--demo --smoke 均退出 0。两个已确认版本在空临时库中按聊天点歌流程完成完整音轨转换与 25 秒片段转换，Qt 静音进度非零。未做听感评价。详见 docs/regression213.txt。
 
# WhaleMate V2.1.2 聊天自动点歌
入口 dist/WhaleMateV212/WhaleMateV212.exe。V2.1、V2.1.1 原包保留。聊天点名后先查本地，缺歌时默认联网检索可用开放音轨，直接制作并播放，课堂演示关闭联网。见 docs/21_聊天自动点歌.md。
回归 211 项通过，解压后 --verify、--smoke、--demo --smoke 通过。临时库实测 Emptyverse，第一版误将弱人声段跳过转换，已修复为自动换段，复测实际完成 Seed-VC 转换、混音与静音播放。听感、任意指定歌曲的可得性不能保证。复现脚本 python -m scripts.online_song_verify 会联网并使用本机模型。
主要文件 core/sound.py、services/request_song.py、services/audio.py、ui/music.py、ui/catalog.py。
 
# WhaleMate V2.1.1 曲库自动加载
启动 dist/WhaleMateV211/WhaleMateV211.exe。源目录仍为 WhaleMate-V2.1，V2.1 原始源码包、便携包和 dist/WhaleMateV21 保留，共用 V2.1 数据目录，不要同时启动。
音乐 → 发现与订阅。新模块 services/catalog.py 与 ui/catalog.py。网络刷新和授权目录订阅默认关闭，演示空间禁止联网。
184 项通过，解压版 --verify、--smoke、--demo --smoke 全部退出 0。测试临时库启动时加载网易云 20 条及本地干声 1 首，聊天轮次 0。B 站公开检索曾返回 412，另一次成功 19 条，Openverse 限流，后续需复验。详情见 docs/21_曲库自动加载.md。

## 历史状态
# WhaleMate V2.1

Windows 本地增量版本，V2.0 和 V1 目录及交付包保留。当前源码在同级 WhaleMate-V2.1。程序入口 dist/WhaleMateV21/WhaleMateV21.exe，源码 .\.venv\Scripts\python.exe main.py --demo。

## 阶段记录
- 核对 V2 状态和资源，源码包隔离建环境。旧库未打开。补装 QtMultimedia，基线 126 项通过。
- 接入 CPU 转写和 Windows、CosyVoice2 语音。修正初次 WeText 查询外部元数据的问题，增加离线拦截。录音、草稿、持续交互、流式分句、独立音色配置、情感速度和会话取消接入 UI。
- 实测 Demucs、Seed-VC、FFmpeg 并实现分段交叉淡化、三层缓存、点歌和接续。修复重混恢复位置、草稿覆盖、过期任务回调和技术词大小写问题。
- 164 项回归通过，--verify、--smoke、--demo --smoke 和 --audio-check 通过。静音 UI 点歌、暂停、调低伴奏并接续通过。具体数字与方法见 docs/21_测试报告.md。
- 交付源码与 Windows x64 目录式便携版。独立模型资源、本机配置及音频不入包。下次优先复核真实语音设备、授权音色、真人唱段音高与接缝。歌曲卡片固定在聊天输入区上方，单槽制作，尚未实现多曲排队。









