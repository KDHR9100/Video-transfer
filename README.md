# 视频字幕/配音处理服务

基于 FastAPI 的视频字幕/配音处理工具。输入任意视频网址，自动完成语音识别、翻译、字幕生成，支持原声字幕和中文配音两种模式。

## 功能

- **原声 + 中文字幕**：保留原音频，识别语音并翻译为中文字幕烧录到视频
- **中文配音 + 中文字幕**：将原语音替换为中文 TTS 合成语音，同时嵌入中文字幕

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端框架 | FastAPI |
| 视频下载 | yt-dlp |
| 音频/视频处理 | ffmpeg |
| 语音识别 | faster-whisper (large-v3) |
| 翻译 | deep-translator (Google) |
| TTS 合成 | edge-tts (Xiaoxiao 女声) |
| 前端 | 原生 HTML/JS |

## 项目结构

```
├── main.py              # FastAPI 入口，路由定义
├── tasks.py             # 任务管理、后台处理逻辑
├── requirements.txt     # Python 依赖
├── downloads/           # 中间文件 (音频, srt 等)
├── outputs/             # 最终处理完成的视频
└── static/
    └── index.html       # 前端页面
```

## 安装

### 系统依赖

```bash
# Ubuntu/Debian
sudo apt install ffmpeg

# ffmpeg 需要支持 libass (字幕烧录)
```

### Python 依赖

```bash
pip install -r requirements.txt
```

> 注：yt-dlp 和 ffmpeg 为系统级依赖。yt-dlp 已通过 pip 安装，ffmpeg 需单独安装。

## 运行

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

浏览器访问 `http://localhost:8000`

## 使用说明

1. 在输入框中粘贴视频网址（支持 YouTube、Bilibili 等 yt-dlp 支持的平台）
2. 选择处理模式：原声字幕 或 中文配音
3. 点击"开始处理"，等待进度完成
4. 完成后点击"下载视频"获取结果

## 注意事项

- 首次运行会自动下载 Whisper large-v3 模型（约 3GB）
- 有 NVIDIA GPU 时自动使用 CUDA 加速，否则回退 CPU (int8)
- 配音模式使用 edge-tts 的 zh-CN-XiaoxiaoNeural 语音