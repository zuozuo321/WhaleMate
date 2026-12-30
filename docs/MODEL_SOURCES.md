# WhaleMate 2.3.1 模型来源与使用说明

本清单对应 Windows 离线音频版。WhaleMate 实现聊天、情感和记忆算法及音频流程集成。以下模型和第三方引擎由各自作者提供。离线文字聊天使用规则，不包含 DeepSeek 等聊天模型权重。

## 大肥鱼语音

- **大肥鱼专属音色**来自 [@铭言sir](https://space.bilibili.com/386992101) 发布的 [seed200/MYSIR_DFY_YU1](https://modelscope.cn/models/seed200/MYSIR_DFY_YU1)。模型文件为 `yu_kaiyuan3-e15.ckpt` 和 `yu_kaiyuan3_e5_s690_l32.pth`。配套参考 MP3 转为单声道 WAV，同时作为默认歌唱音色参考。未重新训练或改写磁盘权重。工坊的 LoRA 强度调节在内存中完成。
- 按模型来源标注 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans)，请署名、注明改动、仅作非商业使用，改编作品按相同方式共享。模型作者对原始训练素材的授权说明尚不完整。音色使用和素材传播请分别核对权利。
- [RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) 提供推理代码。V5 Turbo 基础权重和声码器来自 [lj1995/GPT-SoVITS](https://huggingface.co/lj1995/GPT-SoVITS/tree/main/gsv-v5-pretrained)。中文 RoBERTa、HuBERT 来自 [AI-ModelScope/GPT-SoVITS](https://modelscope.cn/models/AI-ModelScope/GPT-SoVITS)。本地适配包括轻量语言检测和缺少 G2PW 时的拼音回退。
- 备用引擎为 [FunAudioLLM/CosyVoice](https://github.com/FunAudioLLM/CosyVoice)，使用 [iic/CosyVoice2-0.5B](https://modelscope.cn/models/iic/CosyVoice2-0.5B) 和 [Matcha-TTS](https://github.com/shivammehta25/Matcha-TTS)。

## 语音识别与翻唱

|用途|上游项目与模型|
|---|---|
|语音转文字|[SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) 和 [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small)|
|人声分离|[Meta Demucs](https://github.com/facebookresearch/demucs)，HTDemucs 权重 `955717e8-8726e21a.th`|
|歌声音色转换|[Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc)，[Plachta/Seed-VC](https://huggingface.co/Plachta/Seed-VC) 的 44 kHz F0 版本|
|歌声特征与音高|[OpenAI Whisper Small](https://huggingface.co/openai/whisper-small)、[FunASR CAMPPlus](https://huggingface.co/funasr/campplus)、[lj1995/VoiceConversionWebUI 中的 RMVPE](https://huggingface.co/lj1995/VoiceConversionWebUI/blob/main/rmvpe.pt)|
|歌声波形生成|[NVIDIA BigVGAN v2 44 kHz](https://huggingface.co/nvidia/bigvgan_v2_44khz_128band_512x)|

## 分发说明

音频处理使用 [FFmpeg](https://ffmpeg.org/) 的 [Gyan Windows 构建](https://www.gyan.dev/ffmpeg/builds/)，运行环境使用 [Python](https://www.python.org/) 和 [PyTorch](https://pytorch.org/)。各项目保留原有许可，不对所有组件统一重新授权。许可文件见包内 licenses、Audio/bin/LICENSE、引擎目录和 Python 包元数据。请仅使用有权处理的歌曲与参考音频。