"""
任务管理与后台视频处理逻辑
"""
import os
import glob
import time
import asyncio
import subprocess

from faster_whisper import WhisperModel
from deep_translator import GoogleTranslator
import edge_tts
from pydub import AudioSegment

from config import cfg

# 全局任务字典
tasks = {}

DOWNLOADS_DIR = "downloads"
OUTPUTS_DIR = "outputs"


def update_task(task_id: str, status: str = None, progress: int = None,
                result_file: str = None, error: str = None):
    """更新任务状态的辅助函数"""
    task = tasks.get(task_id)
    if not task:
        return
    if status is not None:
        task["status"] = status
    if progress is not None:
        task["progress"] = progress
    if result_file is not None:
        task["result_file"] = result_file
    if error is not None:
        task["error"] = error


def find_downloaded_file(task_id: str) -> str:
    """在 downloads 目录中查找以 task_id 开头的原始下载文件"""
    pattern = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.*")
    files = glob.glob(pattern)
    for f in files:
        if not f.endswith("_audio.wav") and not f.endswith("_orig.mp4"):
            return f
    mp4_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.mp4")
    if os.path.exists(mp4_path):
        return mp4_path
    return files[0] if files else None


# 部分站点 (如 Bilibili) 对无浏览器特征的请求返回 HTTP 412，需带上 UA 和 Referer
YTDLP_HEADERS = [
    "--user-agent",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "--referer", "https://www.bilibili.com/",
]


def download_video(task_id: str, url: str) -> str:
    """使用 yt-dlp 下载视频"""
    update_task(task_id, status="downloading", progress=5)

    output_template = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.%(ext)s")
    argv = ["yt-dlp", *YTDLP_HEADERS,
            "-f", "bestvideo+bestaudio/best", "-o", output_template]
    if cfg.download.cookies_file:
        argv += ["--cookies", cfg.download.cookies_file]
    # 空=跟随环境代理; "direct"=传空 proxy 强制直连; 其他值=指定代理
    if cfg.download.proxy == "direct":
        argv += ["--proxy", ""]
    elif cfg.download.proxy:
        argv += ["--proxy", cfg.download.proxy]
    argv.append(url)

    # B 站等站点会对无 cookie 的请求间歇性返回 412，失败后自动重试
    for attempt in range(1, cfg.download.retries + 1):
        try:
            subprocess.run(argv, check=True, capture_output=True, text=True)
            break
        except subprocess.CalledProcessError:
            if attempt == cfg.download.retries:
                raise
            time.sleep(cfg.download.retry_sleep)

    downloaded = find_downloaded_file(task_id)
    if not downloaded:
        raise FileNotFoundError(f"未找到下载文件: {output_template}")

    mp4_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.mp4")
    if downloaded != mp4_path:
        os.rename(downloaded, mp4_path)

    update_task(task_id, progress=15)
    return mp4_path


def use_uploaded_file(task_id: str, upload_path: str) -> str:
    """处理上传的本地视频文件，统一转为 mp4"""
    update_task(task_id, status="processing_upload", progress=10)

    mp4_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.mp4")
    if upload_path.endswith(".mp4"):
        os.rename(upload_path, mp4_path)
    else:
        # 非 mp4 格式用 ffmpeg 转码
        subprocess.run(
            ["ffmpeg", "-y", "-i", upload_path, "-c:v", "libx264",
             "-c:a", "aac", mp4_path],
            check=True, capture_output=True, text=True,
        )
        os.remove(upload_path)

    update_task(task_id, progress=15)
    return mp4_path


def extract_audio(task_id: str, video_path: str) -> str:
    """使用 ffmpeg 提取音频为 16kHz WAV"""
    update_task(task_id, status="extracting_audio", progress=20)

    audio_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_audio.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vn", "-acodec", "pcm_s16le",
         "-ar", "16000", audio_path],
        check=True, capture_output=True, text=True,
    )

    update_task(task_id, progress=25)
    return audio_path


def transcribe_audio(task_id: str, audio_path: str) -> list:
    """使用 faster-whisper 进行语音识别"""
    update_task(task_id, status="transcribing", progress=30)

    device = cfg.whisper.device
    compute_type = cfg.whisper.compute_type

    if device == "auto" or compute_type == "auto":
        try:
            import torch
            if torch.cuda.is_available():
                device = "cuda" if device == "auto" else device
                compute_type = "float16" if compute_type == "auto" else compute_type
            else:
                device = "cpu" if device == "auto" else device
                compute_type = "int8" if compute_type == "auto" else compute_type
        except ImportError:
            device = "cpu" if device == "auto" else device
            compute_type = "int8" if compute_type == "auto" else compute_type

    model = WhisperModel(cfg.whisper.model, device=device, compute_type=compute_type)

    transcribe_kwargs = {"beam_size": cfg.whisper.beam_size}
    if cfg.whisper.language:
        transcribe_kwargs["language"] = cfg.whisper.language
    if cfg.whisper.vad_filter:
        transcribe_kwargs["vad_filter"] = True

    segments_iter, info = model.transcribe(audio_path, **transcribe_kwargs)

    segments = []
    for segment in segments_iter:
        segments.append({
            "start": segment.start,
            "end": segment.end,
            "text": segment.text.strip(),
        })

    update_task(task_id, progress=50)
    return segments


def translate_segments(task_id: str, segments: list) -> list:
    """将文本翻译为中文，根据配置选择翻译引擎"""
    update_task(task_id, status="translating", progress=55)

    translated = []
    total = len(segments)
    provider = cfg.translate.provider

    for i, seg in enumerate(segments):
        try:
            if provider == "dashscope":
                zh_text = _translate_dashscope(seg["text"])
            elif provider == "openai":
                zh_text = _translate_openai(seg["text"])
            else:
                translator = GoogleTranslator(source="auto", target="zh-CN")
                zh_text = translator.translate(seg["text"])
        except Exception:
            zh_text = seg["text"]
        translated.append({
            "start": seg["start"],
            "end": seg["end"],
            "text": zh_text,
        })
        progress = 55 + int((i + 1) / max(total, 1) * 10)
        update_task(task_id, progress=progress)

    return translated


def _translate_dashscope(text: str) -> str:
    """使用阿里 DashScope (通义千问) 翻译，兼容 OpenAI SDK"""
    from openai import OpenAI
    client = OpenAI(
        api_key=cfg.translate.dashscope_api_key,
        base_url=cfg.translate.dashscope_base_url,
    )
    resp = client.chat.completions.create(
        model=cfg.translate.dashscope_model,
        temperature=cfg.translate.temperature,
        max_tokens=cfg.translate.max_tokens,
        messages=[
            {"role": "system", "content": "将以下内容翻译为简体中文，只输出翻译结果，不要解释。"},
            {"role": "user", "content": text},
        ],
    )
    return resp.choices[0].message.content.strip()


def _translate_openai(text: str) -> str:
    """使用 OpenAI 兼容接口翻译"""
    from openai import OpenAI
    client = OpenAI(
        api_key=cfg.translate.openai_api_key,
        base_url=cfg.translate.openai_base_url,
    )
    resp = client.chat.completions.create(
        model=cfg.translate.openai_model,
        temperature=cfg.translate.temperature,
        max_tokens=cfg.translate.max_tokens,
        messages=[
            {"role": "system", "content": "将以下内容翻译为简体中文，只输出翻译结果，不要解释。"},
            {"role": "user", "content": text},
        ],
    )
    return resp.choices[0].message.content.strip()


def format_srt_time(seconds: float) -> str:
    """将秒数转换为 SRT 时间格式: HH:MM:SS,mmm"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def create_srt(task_id: str, segments: list) -> str:
    """根据翻译后的 segments 创建 SRT 字幕文件"""
    update_task(task_id, status="creating_srt", progress=70)

    srt_path = os.path.join(DOWNLOADS_DIR, f"{task_id}.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, 1):
            f.write(f"{i}\n")
            f.write(f"{format_srt_time(seg['start'])} --> {format_srt_time(seg['end'])}\n")
            f.write(f"{seg['text']}\n\n")

    update_task(task_id, progress=75)
    return srt_path


async def synthesize_speech(text: str, output_path: str):
    """使用 edge-tts 合成中文语音"""
    communicate = edge_tts.Communicate(
        text,
        voice=cfg.tts.voice,
        rate=cfg.tts.rate,
        volume=cfg.tts.volume,
        pitch=cfg.tts.pitch,
    )
    await communicate.save(output_path)


def generate_dub_audio(task_id: str, segments: list, video_path: str) -> str:
    """为配音模式生成中文语音音轨"""
    update_task(task_id, status="synthesizing_speech", progress=60)

    probe_cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", video_path
    ]
    result = subprocess.run(probe_cmd, check=True, capture_output=True, text=True)
    duration_ms = int(float(result.stdout.strip()) * 1000)

    silent_track = AudioSegment.silent(duration=duration_ms)

    total = len(segments)
    for i, seg in enumerate(segments):
        tts_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_tts_{i}.mp3")

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(synthesize_speech(seg["text"], tts_path))
        finally:
            loop.close()

        if os.path.exists(tts_path):
            speech = AudioSegment.from_mp3(tts_path)
            start_ms = int(seg["start"] * 1000)
            silent_track = silent_track.overlay(speech, position=start_ms)

        progress = 60 + int((i + 1) / max(total, 1) * 10)
        update_task(task_id, progress=progress)

    dub_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_dub.wav")
    silent_track.export(dub_path, format="wav")

    return dub_path


def replace_audio(task_id: str, video_path: str, dub_path: str) -> str:
    """将原视频音频替换为中文配音"""
    update_task(task_id, status="replacing_audio", progress=75)

    new_video_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_newaudio.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-i", dub_path,
         "-c:v", "copy", "-map", "0:v:0", "-map", "1:a:0", "-shortest",
         new_video_path],
        check=True, capture_output=True, text=True,
    )

    update_task(task_id, progress=80)
    return new_video_path


def burn_subtitles(task_id: str, video_path: str, srt_path: str) -> str:
    """使用 ffmpeg 将字幕烧录到视频中"""
    update_task(task_id, status="burning_subtitles", progress=85)

    output_path = os.path.join(OUTPUTS_DIR, f"{task_id}.mp4")

    srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")

    sc = cfg.subtitle
    vf_filter = (
        f"subtitles={srt_escaped}:"
        f"force_style='FontName={sc.font_name},FontSize={sc.font_size},"
        f"PrimaryColour={sc.primary_colour},OutlineColour={sc.outline_colour},"
        f"Outline={sc.outline},MarginV={sc.margin_v}'"
    )

    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vf", vf_filter,
         "-c:a", "copy", output_path],
        check=True, capture_output=True, text=True,
    )

    update_task(task_id, progress=95)
    return output_path


def process_video(task_id: str, url: str = None, mode: str = "subtitle",
                  upload_path: str = None):
    """
    视频处理主流程：
    1. 获取视频（URL下载 或 本地上传）
    2. 提取音频
    3. 语音识别 (Whisper)
    4. 翻译为中文
    5. [配音模式] 合成中文语音并替换音轨
    6. 生成 SRT 字幕
    7. 烧录字幕到视频
    """
    try:
        # 步骤1: 获取视频
        if upload_path:
            video_path = use_uploaded_file(task_id, upload_path)
        else:
            video_path = download_video(task_id, url)

        # 步骤2: 提取音频
        audio_path = extract_audio(task_id, video_path)

        # 步骤3: 语音识别
        segments = transcribe_audio(task_id, audio_path)

        # 步骤4: 翻译为中文
        translated_segments = translate_segments(task_id, segments)

        # 步骤5: 配音模式
        if mode == "dub":
            dub_path = generate_dub_audio(task_id, translated_segments, video_path)
            video_path = replace_audio(task_id, video_path, dub_path)

        # 步骤6: 创建 SRT 字幕文件
        srt_path = create_srt(task_id, translated_segments)

        # 步骤7: 烧录字幕
        output_path = burn_subtitles(task_id, video_path, srt_path)

        # 完成
        update_task(task_id, status="finished", progress=100,
                    result_file=f"/downloads/{task_id}.mp4")

    except subprocess.CalledProcessError as e:
        error_msg = f"命令执行失败: {e.cmd}\n{e.stderr}"
        update_task(task_id, status="error", error=error_msg)
    except Exception as e:
        update_task(task_id, status="error", error=str(e))