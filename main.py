"""
FastAPI 视频字幕/配音处理服务入口
支持两种输入方式：URL 下载 / 本地文件上传
"""
import os
import uuid
import shutil
import threading
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from config import cfg
from tasks import tasks, process_video

app = FastAPI(title="视频字幕/配音处理服务")

# 挂载静态文件目录（前端页面）
app.mount("/static", StaticFiles(directory="static"), name="static")
# 挂载输出目录，供前端下载处理完成的视频
app.mount("/downloads", StaticFiles(directory="outputs"), name="downloads")

DOWNLOADS_DIR = "downloads"


@app.post("/api/tasks")
async def create_task(
    url: str = Form(default=""),
    mode: str = Form(default="subtitle"),
    file: UploadFile = File(default=None),
):
    """
    创建视频处理任务
    - 方式1: 传入 url 字段（视频网址）
    - 方式2: 上传 file 字段（本地视频文件）
    - mode: subtitle（原声+字幕）或 dub（中文配音+字幕）
    """
    if mode not in ("subtitle", "dub"):
        raise HTTPException(status_code=400, detail="mode 必须为 subtitle 或 dub")

    if not url and not file:
        raise HTTPException(status_code=400, detail="请提供视频网址或上传视频文件")

    task_id = str(uuid.uuid4())
    tasks[task_id] = {
        "status": "pending",
        "progress": 0,
        "result_file": None,
        "error": None,
    }

    upload_path = None
    if file:
        # 保存上传文件到 downloads 目录
        ext = os.path.splitext(file.filename or "video.mp4")[1] or ".mp4"
        upload_path = os.path.join(DOWNLOADS_DIR, f"{task_id}_upload{ext}")
        with open(upload_path, "wb") as f:
            content = await file.read()
            f.write(content)

    # 启动后台线程处理视频
    thread = threading.Thread(
        target=process_video,
        kwargs={"task_id": task_id, "url": url or None,
                "mode": mode, "upload_path": upload_path},
        daemon=True,
    )
    thread.start()

    return {"task_id": task_id}


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    """查询任务状态"""
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    return tasks[task_id]


@app.get("/")
def index():
    """返回前端页面"""
    return FileResponse("static/index.html")