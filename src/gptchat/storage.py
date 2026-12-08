"""저장소: SQLite(대화·메시지·메모리)와 이미지 파일."""
import base64
import json
import mimetypes
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from . import config

_db: sqlite3.Connection | None = None
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations(
    id TEXT PRIMARY KEY, title TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, role TEXT, content TEXT,
    images TEXT DEFAULT '[]', meta TEXT DEFAULT '{}', response_id TEXT, created REAL);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id, id);
CREATE TABLE IF NOT EXISTS memories(
    id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT, created REAL);
"""


def ensure_dirs() -> None:
    config.IMG_DIR.mkdir(parents=True, exist_ok=True)


def _conn() -> sqlite3.Connection:
    """처음 쓸 때 DB 를 연다 (CLI 명령마다 불필요하게 만들지 않도록)."""
    global _db
    if _db is None:
        ensure_dirs()
        _db = sqlite3.connect(config.DATA_DIR / "chat.db", check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.executescript(SCHEMA)
    return _db


def q(sql: str, args: tuple = (), one: bool = False):
    with _lock:
        db = _conn()
        cur = db.execute(sql, args)
        db.commit()
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def ins(sql: str, args: tuple) -> int:
    with _lock:
        db = _conn()
        cur = db.execute(sql, args)
        db.commit()
        return cur.lastrowid


# ---------------------------------------------------------------- 대화
def list_conversations() -> list[dict]:
    return [dict(r) for r in q("SELECT id, title, updated FROM conversations ORDER BY updated DESC")]


def get_conversation(conv_id: str):
    return q("SELECT * FROM conversations WHERE id=?", (conv_id,), one=True)


def create_conversation(title: str) -> str:
    conv_id, now = uuid.uuid4().hex[:12], time.time()
    q("INSERT INTO conversations(id, title, created, updated) VALUES(?,?,?,?)", (conv_id, title, now, now))
    return conv_id


def rename_conversation(conv_id: str, title: str) -> None:
    q("UPDATE conversations SET title=? WHERE id=?", (title.strip()[:80] or "새 채팅", conv_id))


def touch_conversation(conv_id: str) -> None:
    q("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conv_id))


def delete_conversation(conv_id: str) -> None:
    q("DELETE FROM messages WHERE conv_id=?", (conv_id,))
    q("DELETE FROM conversations WHERE id=?", (conv_id,))


def msg_dict(r) -> dict:
    return {
        "id": r["id"], "role": r["role"], "content": r["content"] or "",
        "images": json.loads(r["images"] or "[]"), "meta": json.loads(r["meta"] or "{}"),
    }


def list_messages(conv_id: str) -> list[dict]:
    return [msg_dict(r) for r in q("SELECT * FROM messages WHERE conv_id=? ORDER BY id", (conv_id,))]


# ---------------------------------------------------------------- 이미지 파일
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


def save_image_bytes(data: bytes, ext: str = "png") -> str:
    ensure_dirs()
    name = f"{uuid.uuid4().hex}.{ext}"
    (config.IMG_DIR / name).write_bytes(data)
    return f"/images/{name}"


def save_data_url(url: str) -> str:
    header, b64 = url.split(",", 1)
    mime = header[5:].split(";")[0]
    return save_image_bytes(base64.b64decode(b64), EXT.get(mime, "png"))


def store_image(src: str) -> str:
    """새 업로드(data URL)는 파일로 저장하고, 이미 저장된 /images/... 경로(다시 보내기)는 그대로 쓴다."""
    if src.startswith("/images/"):
        if (config.IMG_DIR / Path(src).name).is_file():
            return f"/images/{Path(src).name}"
        raise ValueError("다시 보낼 이미지 파일을 찾을 수 없습니다.")
    return save_data_url(src)


def to_data_url(path_url: str) -> str:
    p = config.IMG_DIR / Path(path_url).name  # 경로 조작 방지
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


# ---------------------------------------------------------------- 메모리
def list_memories() -> list[dict]:
    return [dict(r) for r in q("SELECT id, content, created FROM memories ORDER BY id")]


def add_memory(content: str) -> int:
    return ins("INSERT INTO memories(content, created) VALUES(?,?)", (content.strip(), time.time()))


def get_memory(mid: int):
    return q("SELECT id, content FROM memories WHERE id=?", (mid,), one=True)


def delete_memory(mid: int) -> None:
    q("DELETE FROM memories WHERE id=?", (mid,))


def clear_memories() -> None:
    q("DELETE FROM memories")
