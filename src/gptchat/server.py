"""FastAPI 웹 서버: 채팅 UI, 대화·메모리 API, 채팅 스트리밍."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, chat, config, storage

STATIC_DIR = Path(__file__).resolve().parent / "static"

storage.ensure_dirs()  # /images 마운트 전에 폴더가 있어야 함
app = FastAPI(title="GPT Chat", version=__version__)


# ---------------------------------------------------------------- 요청 모델
class TitleBody(BaseModel):
    title: str


class MemoryBody(BaseModel):
    content: str


class ChatRequest(BaseModel):
    conv_id: str | None = None
    text: str = ""
    images: list[str] = []          # data URL
    model: str | None = None
    image_model: str | None = None
    image_size: str = "auto"
    system: str | None = None
    use_memory: bool = True
    regenerate: bool = False


# ---------------------------------------------------------------- 화면·설정
@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/config")
async def get_config():
    return {
        "models": await chat.available_models(), "default_model": config.DEFAULT_MODEL,
        "image_models": config.IMAGE_MODELS, "default_image_model": config.DEFAULT_IMAGE_MODEL,
        "default_system": config.DEFAULT_SYSTEM,
    }


# ---------------------------------------------------------------- 대화
@app.get("/api/conversations")
async def list_convs():
    return storage.list_conversations()


@app.get("/api/conversations/{conv_id}")
async def get_conv(conv_id: str):
    conv = storage.get_conversation(conv_id)
    if not conv:
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    return {"id": conv["id"], "title": conv["title"], "messages": storage.list_messages(conv_id)}


@app.patch("/api/conversations/{conv_id}")
async def rename_conv(conv_id: str, body: TitleBody):
    storage.rename_conversation(conv_id, body.title)
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
async def delete_conv(conv_id: str):
    storage.delete_conversation(conv_id)
    return {"ok": True}


# ---------------------------------------------------------------- 메모리
@app.get("/api/memories")
async def list_memories():
    return storage.list_memories()


@app.post("/api/memories")
async def add_memory(body: MemoryBody):
    if not body.content.strip():
        raise HTTPException(400, "내용이 비어 있습니다.")
    return {"id": storage.add_memory(body.content)}


@app.delete("/api/memories/{mid}")
async def delete_memory(mid: int):
    storage.delete_memory(mid)
    return {"ok": True}


@app.delete("/api/memories")
async def clear_memories():
    storage.clear_memories()
    return {"ok": True}


# ---------------------------------------------------------------- 채팅 (NDJSON 스트리밍)
@app.post("/api/chat")
async def post_chat(req: ChatRequest):
    try:
        gen = chat.start_chat(
            conv_id=req.conv_id, text=req.text, images=req.images, model=req.model,
            image_model=req.image_model, image_size=req.image_size, system=req.system,
            use_memory=req.use_memory, regenerate=req.regenerate,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return StreamingResponse(
        gen, media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


app.mount("/images", StaticFiles(directory=config.IMG_DIR), name="images")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
