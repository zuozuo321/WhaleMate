# 大肥鱼情感伙伴 WhaleMate V2.3.1

WhaleMate 是一款 Windows 桌面聊天软件。会话和记忆保存在本机。你可以查看回复用到的记忆、检查模拟情绪的变化原因、调节说话音色，也可以通过安卓手机续聊。

## 模型来源与署名

大肥鱼音色与配套参考来自 [@铭言sir](https://space.bilibili.com/386992101) 的 [MYSIR_DFY_YU1](https://modelscope.cn/models/seed200/MYSIR_DFY_YU1)，按 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans) 标注。参考音频由 MP3 转为 WAV。仅供非商业学习。

[完整模型来源、改动和许可说明](docs/MODEL_SOURCES.md) 包含 GPT-SoVITS、CosyVoice2、Whisper、Demucs、Seed-VC、BigVGAN、RMVPE 等上游项目。各组件保留各自许可。

## 完整离线版

前往 [v2.3.1-offline](https://github.com/zuozuo321/WhaleMate/releases/tag/v2.3.1-offline)，下载所有 WM231 开头的 ZIP 和 Install-WhaleMate.cmd 到同一目录，双击脚本校验和解压。打开 WhaleMate231 内的 WhaleMateV231.exe。语音识别、V5、CosyVoice2、分离、翻唱和混音均使用随包资源。需要兼容的 NVIDIA 显卡和驱动，聊天大模型仍需在线配置。详情见 [完整离线版说明](docs/23_完整离线版.md)。仅限非商业个人学习。

## 普通版启动

**Windows 10/11 x64** 用户请完整解压 `WM231-App.zip`，保留同目录的 `_internal` 文件夹。

| 想做什么 | 怎么打开 |
| --- | --- |
| 直接试用，不接触日常聊天 | 双击 `Classroom.cmd`，在左下角打开「功能导览」 |
| 使用原来的日常会话 | 先退出旧版，再双击 `WhaleMateV231.exe` |
| 运行新编译的版本 | 在源码目录打开 `dist\WhaleMateV231\WhaleMateV231.exe` |
| 用安卓手机续聊 | 在日常空间打开「手机协同」，安卓客户端沿用 V2.2.1，需同一 Tailscale 网络 |

课堂空间使用虚构数据和离线规则，基础文字功能无需微信、显卡、API Key 或本地模型。日常空间沿用 V2.1 系列的数据位置。升级前建议通过「设置 → 数据 → 备份数据库」另存一份，请勿同时运行两个版本。

## 功能入口

- **聊天**　左栏搜索会话标题和消息正文。点击「本轮记忆」查看检索依据。聊天框上方的「音频」可展开录音和播放控件。
- **记忆中心**　查看时间线、来源、强度与关联，置顶或恢复记忆，检查漫游记录。日常空间可在「精确事实 → 导入微信」预览和核对旧记录。
- **情感中心**　切换最近 24 小时、7 天或 30 天。选择事件，查看本地规则命中的词、数值更新和回复策略。
- **声音工坊**　调整六项声音参数。已配置 GPT-SoVITS V5 Turbo 的电脑还可以调节 LoRA 强度、盲听三档并保存预设。
- **音乐与翻唱**　管理曲库，对有权使用的音源制作选段或整曲。分离与转换需要独立模型环境。
- **设置**　配置模型、角色与表情、聊天和记忆策略，导出或备份本机数据。

**声音模型、参考录音、歌曲、FFmpeg、CUDA、Tailscale 与安卓安装包均不包含在普通轻量包内。** 已有本机语音环境的用户请保留原来的模型目录和 `build\gsv`。换机后在「声音工坊」重新指定可信目录并做环境检查。V5 大肥鱼模型来自 [@铭言sir](https://modelscope.cn/models/seed200/MYSIR_DFY_YU1)，许可说明见 `21_V5语音.md`，仅供非商业使用。

详细说明请先看 **`23_使用说明.md`**。便携版说明与程序同目录，源码版说明位于 `docs`。旧版专题文档保留原始版本号和旧按钮名，启动文件与页面入口以 V2.3.1 为准。

## 源码运行与验证

使用 Python 3.11 x64，在源码根目录打开 PowerShell。首次安装依赖需要网络。

```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe main.py --demo
```

解释器位置不同可运行 `.\scripts\setup.ps1 -Python "实际的 Python 3.11 解释器路径"`。不带 `--demo` 的源码启动进入开发空间。退出窗口后按需运行检查和打包。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe main.py --verify
.\.venv\Scripts\python.exe -m scripts.check_mobile
.\scripts\build.ps1
.\.venv\Scripts\python.exe scripts\archive.py
.\.venv\Scripts\python.exe scripts\archive.py --portable
```

`--verify` 在临时库检查界面、记忆和聊天，联网接口使用进程内模拟响应。`scripts.check_mobile` 在本机回环地址验证配对和同步，不能替代安卓真机外网测试。真实音频验证需要额外的本机环境，说明见 `23_使用说明.md`。
