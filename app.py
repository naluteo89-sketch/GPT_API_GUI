"""GPT API 기반 ChatGPT 스타일 챗봇 - 백엔드 (FastAPI)

주요 기능
- 최신 모델 선택 (기본 GPT-6 Luna, GPT-6.2 Sol / Astra, GPT-6.1 Terra 등) + API에서 사용 가능한 모델 자동 조회
- 대화 저장(SQLite) + previous_response_id 로 대화 이어쓰기 (만료 시 기록으로 자동 복원)
- 장기 메모리: 모델이 save_memory / delete_memory 도구로 사용자 정보를 기억 → 모든 대화에 반영
- 이미지 생성·편집: Responses API image_generation 도구 (업로드한 사진 편집, 생성 이미지 연속 수정)
- API 키는 저장소 밖 C:/keydata/gpt_key.py (open_aikey) 에서 읽고, 브라우저로 보내지 않음
"""
import base64
import importlib.util
import json
import mimetypes
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import APIStatusError, AsyncOpenAI
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
IMG_DIR = DATA_DIR / "images"
IMG_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(BASE_DIR / ".env")


def env_list(name: str, default: list[str]) -> list[str]:
    v = [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]
    return v or default


# ---------------------------------------------------------------- API 키
# 키는 저장소 밖의 파일(C:\keydata\gpt_key.py 의 open_aikey 변수)에서 읽는다.
# 다른 위치를 쓰려면 .env 에 KEY_FILE=경로 를 지정.
KEY_FILE = Path(os.getenv("KEY_FILE", r"C:\keydata\gpt_key.py"))


def load_api_key() -> str:
    if KEY_FILE.is_file():
        try:
            spec = importlib.util.spec_from_file_location("gpt_key", KEY_FILE)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            key = str(getattr(mod, "open_aikey", "") or "").strip()
            if key:
                print(f"[안내] API 키를 {KEY_FILE} 에서 불러왔습니다.")
                return key
            print(f"[경고] {KEY_FILE} 에 open_aikey 변수가 없거나 비어 있습니다.")
        except Exception as e:
            print(f"[경고] {KEY_FILE} 을(를) 읽지 못했습니다: {e}")
    else:
        print(f"[경고] 키 파일이 없습니다: {KEY_FILE}")
    key = os.getenv("OPENAI_API_KEY", "").strip()  # 예비: 환경변수
    if key:
        print("[안내] 환경변수 OPENAI_API_KEY 를 사용합니다.")
    return key


# ---------------------------------------------------------------- 설정
API_KEY = load_api_key()
CHAT_MODELS = env_list("OPENAI_MODELS", ["gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-5.5"])
DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-6-luna").strip()
IMAGE_MODELS = env_list(
    "IMAGE_MODELS",
    ["gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "gpt-image-2.5-sunburst", "gpt-image-2.5-flare"],
)
DEFAULT_IMAGE_MODEL = os.getenv("IMAGE_MODEL", IMAGE_MODELS[0]).strip()
DEFAULT_SYSTEM = os.getenv(
    "SYSTEM_PROMPT",
    "당신은 친절하고 유능한 AI 어시스턴트입니다. 사용자가 쓰는 언어로 답하고, 필요하면 마크다운을 사용하세요.",
)
MAX_HISTORY = int(os.getenv("MAX_HISTORY", "40"))  # 기록 복원 시 보낼 최대 메시지 수

if not API_KEY:
    print(f"[경고] API 키가 없습니다. {KEY_FILE} 에 open_aikey = \"sk-...\" 를 작성하세요.")

client = AsyncOpenAI(api_key=API_KEY or None)
app = FastAPI(title="GPT Chatbot")

# ---------------------------------------------------------------- DB
db = sqlite3.connect(DATA_DIR / "chat.db", check_same_thread=False)
db.row_factory = sqlite3.Row
db_lock = threading.Lock()
db.executescript(
    """
    CREATE TABLE IF NOT EXISTS conversations(
        id TEXT PRIMARY KEY, title TEXT, created REAL, updated REAL);
    CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, role TEXT, content TEXT,
        images TEXT DEFAULT '[]', meta TEXT DEFAULT '{}', response_id TEXT, created REAL);
    CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id, id);
    CREATE TABLE IF NOT EXISTS memories(
        id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT, created REAL);
    """
)


def q(sql: str, args: tuple = (), one: bool = False):
    with db_lock:
        cur = db.execute(sql, args)
        db.commit()
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def ins(sql: str, args: tuple) -> int:
    with db_lock:
        cur = db.execute(sql, args)
        db.commit()
        return cur.lastrowid


def msg_dict(r) -> dict:
    return {
        "id": r["id"], "role": r["role"], "content": r["content"] or "",
        "images": json.loads(r["images"] or "[]"), "meta": json.loads(r["meta"] or "{}"),
    }


# ---------------------------------------------------------------- 이미지 파일
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


def save_image_bytes(data: bytes, ext: str = "png") -> str:
    name = f"{uuid.uuid4().hex}.{ext}"
    (IMG_DIR / name).write_bytes(data)
    return f"/images/{name}"


def save_data_url(url: str) -> str:
    header, b64 = url.split(",", 1)
    mime = header[5:].split(";")[0]
    return save_image_bytes(base64.b64decode(b64), EXT.get(mime, "png"))


def to_data_url(path_url: str) -> str:
    p = IMG_DIR / Path(path_url).name  # 경로 조작 방지
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def user_item(text: str, images: list[str], with_images: bool = True) -> dict:
    content = []
    if text:
        content.append({"type": "input_text", "text": text})
    for u in images:
        if with_images:
            content.append({"type": "input_image", "image_url": to_data_url(u)})
        else:
            content.append({"type": "input_text", "text": "[이미지 첨부됨]"})
    return {"role": "user", "content": content or [{"type": "input_text", "text": "(빈 메시지)"}]}


def history_items(conv_id: str, upto_id: int) -> list[dict]:
    """previous_response_id 를 쓸 수 없을 때(만료 등) DB 기록으로 맥락을 다시 만든다."""
    rows = q("SELECT * FROM messages WHERE conv_id=? AND id<=? ORDER BY id", (conv_id, upto_id))
    rows = rows[-MAX_HISTORY:]
    items, user_img_budget = [], 3  # 최근 사용자 메시지 3개까지만 이미지 원본 포함
    for r in reversed(rows):
        imgs = json.loads(r["images"] or "[]")
        if r["role"] == "user":
            items.append(user_item(r["content"], imgs, with_images=user_img_budget > 0))
            if imgs:
                user_img_budget -= 1
        else:
            text = (r["content"] or "") + (f"\n\n[이 답변에서 이미지 {len(imgs)}장을 생성함]" if imgs else "")
            if text.strip():
                items.append({"role": "assistant", "content": text})
    return list(reversed(items))


# ---------------------------------------------------------------- 메모리
MEMORY_GUIDE = """## 장기 메모리 사용 규칙
- 사용자가 "기억해줘"라고 하거나, 앞으로의 대화에 계속 도움이 될 정보(이름, 직업, 선호, 진행 중인 프로젝트, 자주 쓰는 설정 등)를 말하면 save_memory 도구로 저장하세요.
- 한 번만 쓰이는 정보, 일시적인 감정, 민감한 개인정보(주민번호·계좌·비밀번호·건강 정보 등)는 저장하지 마세요.
- 이미 저장된 내용과 같은 것은 다시 저장하지 말고, 바뀐 정보는 delete_memory 로 옛 항목을 지운 뒤 새로 저장하세요.
- 사용자가 잊어달라고 하면 delete_memory 를 사용하세요.
- 기억한 내용은 자연스럽게 활용하되, "메모리에 따르면" 같은 표현은 쓰지 마세요."""

MEMORY_TOOLS = [
    {
        "type": "function",
        "name": "save_memory",
        "description": "앞으로의 대화에도 유용한 사용자 정보를 장기 메모리에 저장한다.",
        "parameters": {
            "type": "object",
            "properties": {"content": {"type": "string", "description": "저장할 내용 (한 문장, 간결하게)"}},
            "required": ["content"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "delete_memory",
        "description": "틀렸거나 바뀌었거나 사용자가 잊어달라고 한 메모리 항목을 삭제한다.",
        "parameters": {
            "type": "object",
            "properties": {"memory_id": {"type": "integer", "description": "삭제할 메모리 번호"}},
            "required": ["memory_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def run_tool(name: str, args_json: str) -> tuple[dict, str | None]:
    try:
        args = json.loads(args_json or "{}")
    except json.JSONDecodeError:
        args = {}
    if name == "save_memory":
        content = (args.get("content") or "").strip()
        if not content:
            return {"ok": False, "error": "내용이 비어 있음"}, None
        mid = ins("INSERT INTO memories(content, created) VALUES(?,?)", (content, time.time()))
        return {"ok": True, "memory_id": mid}, f"메모리 저장: {content}"
    if name == "delete_memory":
        mid = int(args.get("memory_id") or 0)
        row = q("SELECT content FROM memories WHERE id=?", (mid,), one=True)
        if not row:
            return {"ok": False, "error": "해당 번호 없음"}, None
        q("DELETE FROM memories WHERE id=?", (mid,))
        return {"ok": True}, f"메모리 삭제: {row['content']}"
    return {"ok": False, "error": f"알 수 없는 도구 {name}"}, None


def build_instructions(system: str, use_memory: bool) -> str:
    parts = [system.strip() or DEFAULT_SYSTEM]
    parts.append("사용자가 이미지 생성·편집을 요청하면 image_generation 도구를 사용하세요. "
                 "사용자가 올린 사진이나 앞서 만든 이미지를 수정해 달라고 하면 그 이미지를 바탕으로 편집하세요.")
    if use_memory:
        mems = q("SELECT id, content FROM memories ORDER BY id")
        body = "\n".join(f"- [{m['id']}] {m['content']}" for m in mems) or "(아직 없음)"
        parts += [MEMORY_GUIDE, "## 사용자에 대해 기억하고 있는 내용\n" + body]
    return "\n\n".join(parts)


def build_tools(image_model: str, image_size: str, use_memory: bool) -> list[dict]:
    img = {"type": "image_generation", "model": image_model, "partial_images": 2}
    if image_size and image_size != "auto":
        img["size"] = image_size
    return [img, *(MEMORY_TOOLS if use_memory else [])]


# ---------------------------------------------------------------- 기본 라우트
@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/config")
async def config():
    models = list(CHAT_MODELS)
    try:  # API 키로 실제 쓸 수 있는 모델을 조회해 목록 보강
        listed = {m.id for m in (await client.models.list()).data}
        available = [m for m in CHAT_MODELS if m in listed]
        extra = sorted(
            (m for m in listed if m.startswith("gpt-") and m not in CHAT_MODELS
             and not any(x in m for x in ("image", "audio", "realtime", "tts", "transcribe", "search", "embedding"))
             and not m[-10:].replace("-", "").isdigit()),  # 날짜 스냅샷 제외
            reverse=True,
        )[:15]
        if available:
            models = available + extra
    except Exception as e:
        print(f"[안내] 모델 목록 조회 실패 (기본 목록 사용): {e}")
    if DEFAULT_MODEL not in models:
        models.insert(0, DEFAULT_MODEL)
    return {
        "models": models, "default_model": DEFAULT_MODEL,
        "image_models": IMAGE_MODELS, "default_image_model": DEFAULT_IMAGE_MODEL,
        "default_system": DEFAULT_SYSTEM,
    }


# ---------------------------------------------------------------- 대화 관리
class TitleBody(BaseModel):
    title: str


@app.get("/api/conversations")
async def list_convs():
    rows = q("SELECT id, title, updated FROM conversations ORDER BY updated DESC")
    return [dict(r) for r in rows]


@app.get("/api/conversations/{conv_id}")
async def get_conv(conv_id: str):
    conv = q("SELECT * FROM conversations WHERE id=?", (conv_id,), one=True)
    if not conv:
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    rows = q("SELECT * FROM messages WHERE conv_id=? ORDER BY id", (conv_id,))
    return {"id": conv["id"], "title": conv["title"], "messages": [msg_dict(r) for r in rows]}


@app.patch("/api/conversations/{conv_id}")
async def rename_conv(conv_id: str, body: TitleBody):
    q("UPDATE conversations SET title=? WHERE id=?", (body.title.strip()[:80] or "새 채팅", conv_id))
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
async def delete_conv(conv_id: str):
    q("DELETE FROM messages WHERE conv_id=?", (conv_id,))
    q("DELETE FROM conversations WHERE id=?", (conv_id,))
    return {"ok": True}


# ---------------------------------------------------------------- 메모리 관리
class MemoryBody(BaseModel):
    content: str


@app.get("/api/memories")
async def list_memories():
    return [dict(r) for r in q("SELECT id, content, created FROM memories ORDER BY id")]


@app.post("/api/memories")
async def add_memory(body: MemoryBody):
    if not body.content.strip():
        raise HTTPException(400, "내용이 비어 있습니다.")
    mid = ins("INSERT INTO memories(content, created) VALUES(?,?)", (body.content.strip(), time.time()))
    return {"id": mid}


@app.delete("/api/memories/{mid}")
async def delete_memory(mid: int):
    q("DELETE FROM memories WHERE id=?", (mid,))
    return {"ok": True}


@app.delete("/api/memories")
async def clear_memories():
    q("DELETE FROM memories")
    return {"ok": True}


# ---------------------------------------------------------------- 채팅 (스트리밍)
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


def emit(kind: str, **kw) -> str:
    return json.dumps({"t": kind, **kw}, ensure_ascii=False) + "\n"


@app.post("/api/chat")
async def chat(req: ChatRequest):
    now = time.time()
    conv_id = req.conv_id
    conv = q("SELECT * FROM conversations WHERE id=?", (conv_id,), one=True) if conv_id else None
    if not conv:
        conv_id = uuid.uuid4().hex[:12]
        title = (req.text.strip().splitlines() or ["이미지"])[0][:30] or "이미지"
        q("INSERT INTO conversations(id, title, created, updated) VALUES(?,?,?,?)", (conv_id, title, now, now))

    if req.regenerate:
        last_user = q("SELECT * FROM messages WHERE conv_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                      (conv_id,), one=True)
        if not last_user:
            raise HTTPException(400, "다시 생성할 메시지가 없습니다.")
        q("DELETE FROM messages WHERE conv_id=? AND id>?", (conv_id, last_user["id"]))
        user_id, text, images = last_user["id"], last_user["content"] or "", json.loads(last_user["images"])
    else:
        if not req.text.strip() and not req.images:
            raise HTTPException(400, "메시지가 비어 있습니다.")
        text, images = req.text.strip(), [save_data_url(u) for u in req.images]
        user_id = ins("INSERT INTO messages(conv_id, role, content, images, created) VALUES(?,?,?,?,?)",
                      (conv_id, "user", text, json.dumps(images), now))

    # 이어쓰기: 직전 assistant 응답 id 를 previous_response_id 로 사용
    prev_row = q("SELECT response_id FROM messages WHERE conv_id=? AND role='assistant' AND id<? "
                 "ORDER BY id DESC LIMIT 1", (conv_id, user_id), one=True)
    has_prior = q("SELECT 1 FROM messages WHERE conv_id=? AND id<? LIMIT 1", (conv_id, user_id), one=True)
    prev_id = prev_row["response_id"] if prev_row else None

    model = req.model or DEFAULT_MODEL
    instructions = build_instructions(req.system or DEFAULT_SYSTEM, req.use_memory)
    tools = build_tools(req.image_model or DEFAULT_IMAGE_MODEL, req.image_size, req.use_memory)

    async def generate():
        yield emit("conv", id=conv_id)
        text_out, images_out, notes, resp_id, error = "", [], [], None, None
        prev = prev_id
        inp = [user_item(text, images)] if (prev or not has_prior) else history_items(conv_id, user_id)
        fallback_used = False
        try:
            for _ in range(6):  # 도구 호출 반복 상한
                try:
                    stream = await client.responses.create(
                        model=model, instructions=instructions, input=inp, tools=tools,
                        previous_response_id=prev, stream=True, store=True,
                    )
                except APIStatusError as e:
                    # 저장된 이전 응답이 만료/삭제된 경우 → DB 기록으로 맥락 복원 후 재시도
                    if prev and not fallback_used and e.status_code in (400, 404) and "previous" in str(e).lower():
                        fallback_used, prev = True, None
                        inp = history_items(conv_id, user_id)
                        yield emit("status", d="이전 맥락이 만료되어 대화 기록으로 복원했습니다.")
                        continue
                    raise

                calls = []
                async for ev in stream:
                    t = ev.type
                    if t == "response.output_text.delta":
                        text_out += ev.delta
                        yield emit("text", d=ev.delta)
                    elif t in ("response.image_generation_call.in_progress",
                               "response.image_generation_call.generating"):
                        yield emit("status", d="🎨 이미지를 만드는 중...")
                    elif t == "response.image_generation_call.partial_image":
                        yield emit("partial", b64=ev.partial_image_b64)
                    elif t == "response.output_item.done":
                        item = ev.item
                        if item.type == "image_generation_call" and getattr(item, "result", None):
                            fmt = getattr(item, "output_format", None) or "png"
                            url = save_image_bytes(base64.b64decode(item.result), "jpg" if fmt == "jpeg" else fmt)
                            images_out.append(url)
                            yield emit("image", url=url)
                        elif item.type == "function_call":
                            calls.append(item)
                    elif t == "response.completed":
                        resp_id = ev.response.id
                    elif t == "response.failed":
                        err = getattr(ev.response, "error", None)
                        raise RuntimeError(getattr(err, "message", None) or "응답 생성 실패")
                    elif t == "error":
                        raise RuntimeError(getattr(ev, "message", None) or str(ev))

                if not calls or not resp_id:
                    break
                outputs = []
                for c in calls:
                    result, note = run_tool(c.name, c.arguments)
                    if note:
                        notes.append(note)
                        yield emit("memory", d=note)
                    outputs.append({"type": "function_call_output", "call_id": c.call_id,
                                    "output": json.dumps(result, ensure_ascii=False)})
                prev, inp = resp_id, outputs
        except Exception as e:
            error = str(e)
            yield emit("error", d=error)
        finally:  # 중지·오류가 나도 받은 부분까지는 저장
            msg_id = None
            if text_out or images_out:
                meta = {"notes": notes, "model": model}
                if error:
                    meta["error"] = error
                msg_id = ins(
                    "INSERT INTO messages(conv_id, role, content, images, meta, response_id, created) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (conv_id, "assistant", text_out, json.dumps(images_out),
                     json.dumps(meta, ensure_ascii=False), None if error else resp_id, time.time()),
                )
            q("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conv_id))
        yield emit("done", message_id=msg_id)

    return StreamingResponse(
        generate(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


app.mount("/images", StaticFiles(directory=IMG_DIR), name="images")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"챗봇 실행 중 → http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)
