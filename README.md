# 视频字幕/配音处理服务

基于 FastAPI 的视频字幕/配音处理工具。支持**视频网址下载**和**本地文件上传**两种输入方式，自动完成语音识别、中文翻译、字幕生成与烧录，提供「原声 + 中文字幕」和「中文配音 + 中文字幕」两种处理模式。

## 功能特性

- **双输入方式**：粘贴视频网址（yt-dlp 支持的平台，如 YouTube、Bilibili），或直接上传本地视频文件（非 mp4 格式自动用 ffmpeg 转码）
- **原声 + 中文字幕**：保留原始音频，识别语音并翻译为中文，字幕烧录到画面
- **中文配音 + 中文字幕**：用 edge-tts 按字幕时间轴合成中文语音、替换原音轨，同时烧录中文字幕
- **多翻译引擎**：支持阿里 DashScope 通义千问（默认）、OpenAI 兼容接口、Google 翻译，通过配置一键切换
- **实时进度**：前端每 3 秒轮询任务状态，展示下载/识别/翻译/合成/烧录各阶段进度（0-100%）
- **集中配置**：模型、翻译引擎、TTS 音色语速、字幕样式、服务参数全部通过 `.env` 覆盖默认值

## 处理流程

```
获取视频 (yt-dlp 下载 / 本地上传并统一转码为 mp4)
        │
        ▼
ffmpeg 提取音频 (16kHz WAV)
        │
        ▼
faster-whisper 语音识别 (自动选择 CUDA/CPU)
        │
        ▼
逐句翻译为中文 (DashScope / OpenAI / Google)
        │
        ▼
[配音模式] edge-tts 合成中文语音 → 叠加到与视频等长的静音轨 → 替换原音轨
        │
        ▼
生成 SRT 字幕文件
        │
        ▼
ffmpeg 烧录字幕 → outputs/{task_id}.mp4
```

任务状态流转：
`pending → downloading / processing_upload → extracting_audio → transcribing → translating → (synthesizing_speech → replacing_audio) → creating_srt → burning_subtitles → finished / error`

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端框架 | FastAPI + uvicorn |
| 视频下载 | yt-dlp |
| 音频/视频处理 | ffmpeg（需含 libass 以支持字幕烧录） |
| 语音识别 | faster-whisper（默认 large-v3，自动 CUDA float16 / CPU int8） |
| 翻译 | DashScope 通义千问（默认）/ OpenAI 兼容接口 / deep-translator (Google) |
| TTS 合成 | edge-tts（默认 zh-CN-XiaoxiaoNeural 女声） |
| 音轨合成 | pydub |
| 配置管理 | python-dotenv + dataclass（config.py） |
| 前端 | 原生 HTML/JS（static/index.html） |

## 项目结构

```
├── main.py              # FastAPI 入口：任务创建/查询路由、静态资源挂载
├── tasks.py             # 任务管理与后台处理流水线（下载→识别→翻译→配音→烧录）
├── config.py            # 集中配置管理，从 .env 读取
├── requirements.txt     # Python 依赖
├── .env.example         # 配置模板，复制为 .env 使用
├── downloads/           # 中间文件（原始视频、音频、srt、tts 片段等）
├── outputs/             # 最终成品视频，通过 /downloads/{task_id}.mp4 提供下载
└── static/
    └── index.html       # 前端页面（网址/上传双 Tab、进度条、结果下载）
```

## 快速开始

### 1. 系统依赖

```bash
# Ubuntu/Debian（ffmpeg 需包含 libass 以支持字幕烧录）
sudo apt install ffmpeg
```

### 2. Python 依赖

```bash
pip install -r requirements.txt
```

### 3. 配置

```bash
cp .env.example .env
# 编辑 .env，至少填写翻译引擎的 API Key：
#   DASHSCOPE_API_KEY=sk-xxx
# 或将 TRANSLATE_PROVIDER 改为 google（无需 Key）/ openai
```

### 4. 启动

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

浏览器访问 `http://localhost:8000`，也可访问 `http://localhost:8000/docs` 查看自动生成的 API 文档。

## 配置说明

所有配置项均可通过 `.env` 覆盖默认值，完整列表见 `.env.example`：

| 分组 | 变量 | 说明 | 默认值 |
|------|------|------|--------|
| 语音识别 | `WHISPER_MODEL` | faster-whisper 模型名 | `large-v3` |
| | `WHISPER_DEVICE` | `auto` / `cuda` / `cpu` | `auto` |
| | `WHISPER_COMPUTE_TYPE` | `auto` / `float16` / `int8` 等 | `auto` |
| | `WHISPER_BEAM_SIZE` | 束搜索宽度 | `5` |
| | `WHISPER_LANGUAGE` | 源语言，留空自动检测 | 空 |
| | `WHISPER_VAD_FILTER` | VAD 过滤静音段 | `true` |
| 翻译 | `TRANSLATE_PROVIDER` | `dashscope` / `openai` / `google` | `dashscope` |
| | `DASHSCOPE_API_KEY` / `DASHSCOPE_BASE_URL` / `DASHSCOPE_MODEL` | 通义千问配置 | `qwen-turbo` |
| | `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` | OpenAI 兼容接口配置 | `gpt-3.5-turbo` |
| | `TRANSLATE_TEMPERATURE` / `TRANSLATE_MAX_TOKENS` | LLM 翻译超参 | `0.3` / `1024` |
| | `TRANSLATE_BATCH_SIZE` | 批量翻译句数（预留，暂未生效） | `10` |
| 下载 | `YTDLP_COOKIES_FILE` | 浏览器导出的 cookies.txt 路径，可显著降低 B 站等站点 412 反爬拦截，并解锁登录后清晰度（如 1080p60/4K） | 空 |
| | `YTDLP_PROXY` | 下载代理：留空跟随系统环境；`direct` 强制直连（国内站点推荐）；或填代理地址 | 空 |
| | `YTDLP_RETRIES` / `YTDLP_RETRY_SLEEP` | 下载失败重试次数 / 间隔秒数 | `4` / `3` |
| 语音合成 | `TTS_VOICE` | edge-tts 音色 | `zh-CN-XiaoxiaoNeural` |
| | `TTS_RATE` / `TTS_VOLUME` / `TTS_PITCH` | 语速 / 音量 / 音调 | `+0%` / `+0%` / `+0Hz` |
| 字幕样式 | `SUBTITLE_FONT` / `SUBTITLE_FONT_SIZE` | 字体 / 字号 | Microsoft YaHei / `24` |
| | `SUBTITLE_COLOUR` / `SUBTITLE_OUTLINE_COLOUR` | 字色 / 描边色（ASS 格式） | 白字黑边 |
| | `SUBTITLE_OUTLINE` / `SUBTITLE_MARGIN_V` | 描边宽度 / 底部边距 | `2` / `30` |
| 服务 | `HOST` / `PORT` | 监听地址 / 端口（预留，当前以 uvicorn 命令行为准） | `0.0.0.0` / `8000` |
| | `MAX_UPLOAD_SIZE_MB` | 上传大小限制（预留，暂未生效） | `500` |

## API

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/tasks` | 创建任务。表单字段：`url`（与 `file` 二选一）、`file`（上传视频）、`mode`（`subtitle` 或 `dub`）。返回 `{"task_id": "..."}` |
| `GET` | `/api/tasks/{task_id}` | 查询任务状态，返回 `status`、`progress`（0-100）、`result_file`、`error` |
| `GET` | `/` | 前端页面 |
| `GET` | `/downloads/{task_id}.mp4` | 下载处理完成的视频 |

## 使用说明

1. 打开首页，在「视频网址 / 上传文件」两个 Tab 中选择输入方式（上传支持点击选择和拖拽）
2. 选择处理模式：**原声 + 中文字幕** 或 **中文配音 + 中文字幕**
3. 点击「开始处理」，通过进度条观察各阶段进展
4. 完成后点击「下载视频」获取成品

## 注意事项

- **网页视频下载依赖 yt-dlp 对目标站点的可用性**：B 站等站点会对无浏览器特征的请求返回 412，本项目已在下载命令中内置浏览器 UA/Referer 并支持失败重试；若仍频繁被拦截，建议配置 `YTDLP_COOKIES_FILE`（浏览器登录后导出 cookies.txt）。未登录状态下 B 站最高可下载 1080p 30fps
- 首次运行会自动下载 Whisper 模型（large-v3 约 3GB）并缓存到本地；国内网络建议设置环境变量 `HF_ENDPOINT=https://hf-mirror.com` 加速
- 检测到 NVIDIA GPU 时自动使用 CUDA (float16)，否则回退 CPU (int8)
- 翻译默认调用 DashScope，请确保 `.env` 中 API Key 有效；单句翻译失败时自动回退为原文
- 任务状态保存在内存中，服务重启后历史任务记录会丢失
- `downloads/` 中的中间文件不会自动清理，请定期手动清理

## 后续优化方向

- **性能**：Whisper 模型目前每个任务都重新加载，可改为启动时加载一次全局复用；逐句调用翻译 API 较慢，可按 `TRANSLATE_BATCH_SIZE` 批量翻译；上传文件目前整块读入内存，可改为流式写盘并真正启用 `MAX_UPLOAD_SIZE_MB` 限制
- **配音质量**：TTS 语音按句叠加到时间轴起点，语速未与句长匹配，长句可能互相重叠，可按可用时长动态调整语速
- **可靠性**：任务状态存内存，可持久化（SQLite/Redis）并增加任务取消、列表接口；中间文件增加自动清理（TTL 或完成后清理）
- **部署**：增加 Dockerfile 与 docker-compose（含 ffmpeg 依赖）；`HOST`/`PORT` 配置项接入 `main.py`
- **依赖瘦身**：`torch` 仅用于判断 CUDA 可用，可改用 ctranslate2 的设备检测，省去约 2GB 依赖
