"""
任务管理与后台视频处理逻辑
"""
import os
import glob
import asyncio
import subprocess

from dotenv import load_dotenv
from faster_whisper import WhisperModel
from deep_translator import GoogleTranslator
import edge_tts
from pydub import AudioSegment

# 加载 .env 配置
load_dotenv()

# 全局任务字典
tasks = {}

DOWNLOADS_DIR = "downloads"
OUTPUTS_DIR = "outputs"

# 从环境变量读取配置
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "large-v3")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "auto")
TRANSLATE_PROVIDER = os.getenv("TRANSLATE_PROVIDER", "google")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")
TTS_VOICE = os.getenv("TTS_VOICE", "zh-CN-XiaoxiaoNeural")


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


def download_video(task_id: str, url: str) -> str:
    """使用 yt-dlp 下载视频"""
    update_task(task_id, status="downloading", progress=5)

    output_template = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.%(ext)s")
    subprocess.run(
        ["yt-dlp", "-f", "bestvideo+bestaudio/best", "-o", output_template, url],
        check=True,
        capture_output=True,
        text=True,
    )

    downloaded = find_downloaded_file(task_id)
    if not downloaded:
        raise FileNotFoundError(f"未找到下载文件: {output_template}")

    mp4_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_orig.mp4")
    if downloaded != mp4_path:
        os.rename(downloaded, mp4_path)

    update_task(task_id, progress=15)
    return mp4_path


def extract_audio(task_id: str, video_path: str) -> str:
    """使用 ffmpeg 提取音频为 16kHz WAV（适合 Whisper 识别）"""
    update_task(task_id, status="extracting_audio", progress=20)

    audio_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_audio.wav")
    # -vn: 不要视频流
    # -acodec pcm_s16le: 16位PCM编码
    # -ar 16000: 采样率16kHz（Whisper推荐）
    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vn", "-acodec", "pcm_s16le",
         "-ar", "16000", audio_path],
        check=True,
        capture_output=True,
        text=True,
    )

    update_task(task_id, progress=25)
    return audio_path


def transcribe_audio(task_id: str, audio_path: str) -> list:
    """使用 faster-whisper 进行语音识别"""
    update_task(task_id, status="transcribing", progress=30)

    # 根据 .env 配置决定设备和计算类型
    device = WHISPER_DEVICE
    compute_type = WHISPER_COMPUTE_TYPE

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

    model = WhisperModel(WHISPER_MODEL, device=device, compute_type=compute_type)
    segments_iter, info = model.transcribe(audio_path, beam_size=5)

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
    """将文本翻译为中文，支持 google / openai 两种翻译方式"""
    update_task(task_id, status="translating", progress=55)

    translated = []
    total = len(segments)

    for i, seg in enumerate(segments):
        try:
            if TRANSLATE_PROVIDER == "openai" and OPENAI_API_KEY:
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


def _translate_openai(text: str) -> str:
    """使用 OpenAI API 翻译"""
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_API_KEY)
    resp = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "将以下内容翻译为简体中文，只输出翻译结果。"},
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
    communicate = edge_tts.Communicate(text, voice=TTS_VOICE)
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
    # -c:v copy: 视频流直接复制不重新编码
    # -map 0:v:0: 取第一个输入的视频流
    # -map 1:a:0: 取第二个输入的音频流
    # -shortest: 以最短的流为准截断
    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-i", dub_path,
         "-c:v", "copy", "-map", "0:v:0", "-map", "1:a:0", "-shortest",
         new_video_path],
        check=True,
        capture_output=True,
        text=True,
    )

    update_task(task_id, progress=80)
    return new_video_path


def burn_subtitles(task_id: str, video_path: str, srt_path: str) -> str:
    """使用 ffmpeg 将字幕烧录到视频中"""
    update_task(task_id, status="burning_subtitles", progress=85)

    output_path = os.path.join(OUTPUTS_DIR, f"{task_id}.mp4")

    # 将路径中的反斜杠替换为正斜杠（ffmpeg subtitles 滤镜要求）
    srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")

    # subtitles 滤镜: force_style 设置字体、字号、颜色
    vf_filter = (
        f"subtitles={srt_escaped}:"
        f"force_style='FontName=Microsoft YaHei,FontSize=24,"
        f"PrimaryColour=&H00FFFFFF&'"
    )

    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vf", vf_filter,
         "-c:a", "copy", output_path],
        check=True,
        capture_output=True,
        text=True,
    )

    update_task(task_id, progress=95)
    return output_path


def process_video(task_id: str, url: str, mode: str):
    """
    视频处理主流程：
    1. 下载视频
    2. 提取音频
    3. 语音识别 (Whisper)
    4. 翻译为中文
    5. [配音模式] 合成中文语音并替换音轨
    6. 生成 SRT 字幕
    7. 烧录字幕到视频
    """
    try:
        video_path = download_video(task_id, url)
        audio_path = extract_audio(task_id, video_path)
        segments = transcribe_audio(task_id, audio_path)
        translated_segments = translate_segments(task_id, segments)

        if mode == "dub":
            dub_path = generate_dub_audio(task_id, translated_segments, video_path)
            video_path = replace_audio(task_id, video_path, dub_path)

        srt_path = create_srt(task_id, translated_segments)
        output_path = burn_subtitles(task_id, video_path, srt_path)

        update_task(task_id, status="finished", progress=100,
                    result_file=f"/downloads/{task_id}.mp4")

    except subprocess.CalledProcessError as e:
        error_msg = f"命令执行失败: {e.cmd}\n{e.stderr}"
        update_task(task_id, status="error", error=error_msg)
    except Exception as e:
        update_task(task_id, status="error", error=str(e))