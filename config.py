"""
集中配置管理 - 所有超参数和模型配置
通过 .env 文件覆盖默认值
"""
import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class WhisperConfig:
    """语音识别配置"""
    model: str = os.getenv("WHISPER_MODEL", "large-v3")
    device: str = os.getenv("WHISPER_DEVICE", "auto")  # auto / cuda / cpu
    compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "auto")  # auto / float16 / int8 / int8_float16
    beam_size: int = int(os.getenv("WHISPER_BEAM_SIZE", "5"))
    language: str = os.getenv("WHISPER_LANGUAGE", "")  # 空=自动检测, 或指定如 "en", "ja"
    vad_filter: bool = os.getenv("WHISPER_VAD_FILTER", "true").lower() == "true"


@dataclass
class TranslateConfig:
    """翻译配置"""
    provider: str = os.getenv("TRANSLATE_PROVIDER", "dashscope")  # dashscope / google / openai
    # DashScope (通义千问) - 兼容 OpenAI 格式
    dashscope_api_key: str = os.getenv("DASHSCOPE_API_KEY", "")
    dashscope_base_url: str = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    dashscope_model: str = os.getenv("DASHSCOPE_MODEL", "qwen-turbo")
    # OpenAI 兼容接口 (备用)
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")
    # 翻译超参数
    temperature: float = float(os.getenv("TRANSLATE_TEMPERATURE", "0.3"))
    max_tokens: int = int(os.getenv("TRANSLATE_MAX_TOKENS", "1024"))
    batch_size: int = int(os.getenv("TRANSLATE_BATCH_SIZE", "10"))  # 批量翻译句数


@dataclass
class DownloadConfig:
    """视频下载配置 (yt-dlp)"""
    cookies_file: str = os.getenv("YTDLP_COOKIES_FILE", "")  # cookies.txt 路径，可降低 412 反爬拦截并解锁高清
    proxy: str = os.getenv("YTDLP_PROXY", "")  # 空=跟随系统环境; "direct"=强制直连(国内站点推荐); 或填代理地址
    retries: int = int(os.getenv("YTDLP_RETRIES", "4"))  # 下载失败重试次数
    retry_sleep: int = int(os.getenv("YTDLP_RETRY_SLEEP", "3"))  # 重试间隔秒数


@dataclass
class TTSConfig:
    """语音合成配置"""
    voice: str = os.getenv("TTS_VOICE", "zh-CN-XiaoxiaoNeural")
    rate: str = os.getenv("TTS_RATE", "+0%")  # 语速调整: -50% ~ +100%
    volume: str = os.getenv("TTS_VOLUME", "+0%")  # 音量调整
    pitch: str = os.getenv("TTS_PITCH", "+0Hz")  # 音调调整


@dataclass
class SubtitleConfig:
    """字幕样式配置"""
    font_name: str = os.getenv("SUBTITLE_FONT", "Microsoft YaHei")
    font_size: int = int(os.getenv("SUBTITLE_FONT_SIZE", "24"))
    primary_colour: str = os.getenv("SUBTITLE_COLOUR", "&H00FFFFFF&")  # 白色
    outline_colour: str = os.getenv("SUBTITLE_OUTLINE_COLOUR", "&H00000000&")  # 黑色描边
    outline: int = int(os.getenv("SUBTITLE_OUTLINE", "2"))
    margin_v: int = int(os.getenv("SUBTITLE_MARGIN_V", "30"))  # 底部边距


@dataclass
class ServerConfig:
    """服务配置"""
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8000"))
    max_upload_size_mb: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "500"))


@dataclass
class AppConfig:
    """应用总配置"""
    whisper: WhisperConfig = field(default_factory=WhisperConfig)
    translate: TranslateConfig = field(default_factory=TranslateConfig)
    download: DownloadConfig = field(default_factory=DownloadConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)
    server: ServerConfig = field(default_factory=ServerConfig)


# 全局单例
cfg = AppConfig()