"""
FastAPI 视频字幕/配音处理服务入口
"""
import uuid
import threading
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from tasks import tasks, process_video

app = FastAPI(title="视频字幕/配音处理服务")

# 挂载静态文件目录（前端页面）
app.mount("/static", StaticFiles(directory="static"), name="static")
# 挂载输出目录，供前端下载处理完成的视频
app.mount("/downloads", StaticFiles(directory="outputs"), name="downloads")


class TaskRequest(BaseModel):
    url: str
    mode: str  # "subtitle" 或 "dub"


@app.post("/api/tasks")
def create_task(req: TaskRequest):
    """创建新的视频处理任务"""
    if req.mode not in ("subtitle", "dub"):
        raise HTTPException(status_code=400, detail="mode 必须为 subtitle 或 dub")

    task_id = str(uuid.uuid4())
    tasks[task_id] = {
        "status": "pending",
        "progress": 0,
        "result_file": None,
        "error": None,
    }

    # 启动后台线程处理视频
    thread = threading.Thread(
        target=process_video, args=(task_id, req.url, req.mode), daemon=True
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