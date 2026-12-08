"""OpenAI Responses API 호출: 스트리밍, 이미지 생성·편집, 메모리 도구, 대화 이어쓰기.

openai-python SDK 타입 기준
- 스트림 이벤트: ResponseStreamEvent (type 문자열로 구분)
- 이미지 결과: ImageGenerationCall(result, status, output_format, error)
- 이미지 도구: tool_param.ImageGeneration(model, size, partial_images 0~3, action 기본 auto)
- 함수 도구: FunctionToolParam(name, parameters, strict)
"""
import base64
import json
import time
import traceback
from collections.abc import AsyncIterator

from openai import APIStatusError, AsyncOpenAI

from . import config, storage

# ---------------------------------------------------------------- 클라이언트
_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        key, source = config.load_api_key()
        if key:
            print(f"[안내] API 키를 불러왔습니다 ({source})")
        else:
            print(f"[경고] API 키가 없습니다 - {source}")
        # 키가 없어도 서버는 뜨도록 자리표시 값을 넣고, 실제 요청에서 401 오류를 화면에 보여준다.
        _client = AsyncOpenAI(api_key=key or "missing-api-key")
    return _client


# ---------------------------------------------------------------- 메모리 도구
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
        mid = storage.add_memory(content)
        return {"ok": True, "memory_id": mid}, f"메모리 저장: {content}"
    if name == "delete_memory":
        mid = int(args.get("memory_id") or 0)
        row = storage.get_memory(mid)
        if not row:
            return {"ok": False, "error": "해당 번호 없음"}, None
        storage.delete_memory(mid)
        return {"ok": True}, f"메모리 삭제: {row['content']}"
    return {"ok": False, "error": f"알 수 없는 도구 {name}"}, None


# ---------------------------------------------------------------- 요청 구성
IMAGE_SIZES = {"auto", "1024x1024", "1024x1536", "1536x1024"}  # tool_param.ImageGeneration.size


def build_instructions(system: str, use_memory: bool) -> str:
    parts = [system.strip() or config.DEFAULT_SYSTEM]
    parts.append("사용자가 이미지 생성·편집을 요청하면 image_generation 도구를 사용하세요. "
                 "사용자가 올린 사진이나 앞서 만든 이미지를 수정해 달라고 하면 그 이미지를 바탕으로 편집하세요.")
    if use_memory:
        body = "\n".join(f"- [{m['id']}] {m['content']}" for m in storage.list_memories()) or "(아직 없음)"
        parts += [MEMORY_GUIDE, "## 사용자에 대해 기억하고 있는 내용\n" + body]
    return "\n\n".join(parts)


def build_tools(image_model: str, image_size: str, use_memory: bool) -> list[dict]:
    img = {"type": "image_generation", "model": image_model, "partial_images": 2}
    if image_size in IMAGE_SIZES and image_size != "auto":
        img["size"] = image_size
    return [img, *(MEMORY_TOOLS if use_memory else [])]


def user_item(text: str, images: list[str], with_images: bool = True) -> dict:
    """images: 저장된 /images/... 경로 또는 data URL"""
    content = []
    if text:
        content.append({"type": "input_text", "text": text})
    for u in images:
        if with_images:
            url = u if u.startswith("data:") else storage.to_data_url(u)
            content.append({"type": "input_image", "image_url": url})
        else:
            content.append({"type": "input_text", "text": "[이미지 첨부됨]"})
    return {"role": "user", "content": content or [{"type": "input_text", "text": "(빈 메시지)"}]}


def history_items(conv_id: str, upto_id: int) -> list[dict]:
    """previous_response_id 를 쓸 수 없을 때(만료 등) DB 기록으로 맥락을 다시 만든다."""
    rows = storage.q("SELECT * FROM messages WHERE conv_id=? AND id<=? ORDER BY id", (conv_id, upto_id))
    rows = rows[-config.MAX_HISTORY:]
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


def emit(kind: str, **kw) -> str:
    return json.dumps({"t": kind, **kw}, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- 토큰 사용량
def add_usage(total: dict, usage) -> None:
    """ResponseUsage(input_tokens, output_tokens, input_tokens_details.cached_tokens,
    output_tokens_details.reasoning_tokens) 를 누적한다. 도구 호출로 여러 번 요청하면 모두 합산."""
    if not usage:
        return
    total["input"] += usage.input_tokens or 0
    total["output"] += usage.output_tokens or 0
    total["cached"] += getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0) or 0
    total["reasoning"] += getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", 0) or 0


def approx_tokens(text: str) -> int:
    """API 계산이 불가할 때의 어림값: 영문 약 4자/토큰, 한글 등은 약 1.5자/토큰."""
    ascii_n = sum(1 for ch in text if ord(ch) < 128)
    return round(ascii_n / 4 + (len(text) - ascii_n) / 1.5)


def _conversation_context(conv_id: str | None) -> tuple[str | None, int | None, dict | None]:
    """(직전 response_id, 마지막 메시지 id, 직전 답변 usage)"""
    if not (conv_id and storage.get_conversation(conv_id)):
        return None, None, None
    last = storage.q("SELECT id FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT 1", (conv_id,), one=True)
    prev = storage.q("SELECT response_id, meta FROM messages WHERE conv_id=? AND role='assistant' "
                     "ORDER BY id DESC LIMIT 1", (conv_id,), one=True)
    usage = json.loads(prev["meta"] or "{}").get("usage") if prev else None
    return (prev["response_id"] if prev else None), (last["id"] if last else None), usage


async def estimate_input(*, conv_id: str | None, text: str, images: list[str], model: str | None,
                         image_model: str | None, image_size: str, system: str | None,
                         use_memory: bool) -> dict:
    """다음 요청의 입력 토큰 예측. responses.input_tokens.count 로 정확히 계산하고, 실패하면 어림값."""
    model = model or config.DEFAULT_MODEL
    instructions = build_instructions(system or config.DEFAULT_SYSTEM, use_memory)
    tools = build_tools(image_model or config.DEFAULT_IMAGE_MODEL, image_size, use_memory)
    prev, last_id, last_usage = _conversation_context(conv_id)
    new_item = user_item(text.strip(), images)

    params = {"model": model, "instructions": instructions, "tools": tools}
    if prev:
        params.update(previous_response_id=prev, input=[new_item])
    elif last_id:  # 이전 맥락이 없거나 끊김 → 기록 전체
        params["input"] = history_items(conv_id, last_id) + [new_item]
    else:
        params["input"] = [new_item]

    try:
        count = await get_client().responses.input_tokens.count(**params)
        tokens, method = count.input_tokens, "api"
    except Exception as e:
        print(f"[안내] 토큰 계산 API 실패, 어림값 사용: {e}")
        ctx = (last_usage["input"] + last_usage["output"]) if (prev and last_usage) else 0
        tokens = ctx + approx_tokens(instructions) + approx_tokens(text) + 1000 * len(images)
        method = "approx"
    price = config.price_of(model)
    return {
        "input_tokens": tokens, "method": method, "model": model,
        "cost": config.cost_usd(model, tokens), "price": list(price) if price else None,
    }


# ---------------------------------------------------------------- 채팅 실행
def start_chat(*, conv_id: str | None, text: str, images: list[str], model: str | None,
               image_model: str | None, image_size: str, system: str | None,
               use_memory: bool, regenerate: bool, edit_from: int | None = None,
               reasoning_effort: str | None = None) -> AsyncIterator[str]:
    """요청을 DB 에 반영하고 NDJSON 스트림 생성기를 돌려준다. 잘못된 요청은 ValueError."""
    now = time.time()
    if not (conv_id and storage.get_conversation(conv_id)):
        title = (text.strip().splitlines() or ["이미지"])[0][:30] or "이미지"
        conv_id = storage.create_conversation(title)

    if edit_from and not regenerate:  # 메시지 수정: 해당 메시지부터 지우고 새로 보냄
        storage.delete_messages_from(conv_id, edit_from)

    if regenerate:
        last_user = storage.q("SELECT * FROM messages WHERE conv_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                              (conv_id,), one=True)
        if not last_user:
            raise ValueError("다시 생성할 메시지가 없습니다.")
        storage.q("DELETE FROM messages WHERE conv_id=? AND id>?", (conv_id, last_user["id"]))
        user_id, text, images = last_user["id"], last_user["content"] or "", json.loads(last_user["images"])
    else:
        if not text.strip() and not images:
            raise ValueError("메시지가 비어 있습니다.")
        text, images = text.strip(), [storage.store_image(u) for u in images]
        user_id = storage.ins("INSERT INTO messages(conv_id, role, content, images, created) VALUES(?,?,?,?,?)",
                              (conv_id, "user", text, json.dumps(images), now))

    # 이어쓰기: 직전 assistant 응답 id 를 previous_response_id 로 사용
    prev_row = storage.q("SELECT response_id FROM messages WHERE conv_id=? AND role='assistant' AND id<? "
                         "ORDER BY id DESC LIMIT 1", (conv_id, user_id), one=True)
    has_prior = storage.q("SELECT 1 FROM messages WHERE conv_id=? AND id<? LIMIT 1", (conv_id, user_id), one=True)
    prev_id = prev_row["response_id"] if prev_row else None

    model = model or config.DEFAULT_MODEL
    instructions = build_instructions(system or config.DEFAULT_SYSTEM, use_memory)
    tools = build_tools(image_model or config.DEFAULT_IMAGE_MODEL, image_size, use_memory)
    effort = (reasoning_effort or config.DEFAULT_REASONING or "").lower()
    effort = effort if effort in config.REASONING_EFFORTS else ""

    async def generate():
        client = get_client()
        yield emit("conv", id=conv_id)
        text_out, images_out, notes, resp_id, error, msg_id = "", [], [], None, None, None
        usage = {"input": 0, "output": 0, "cached": 0, "reasoning": 0}

        def usage_meta() -> dict:
            return {**usage, "cost": config.cost_usd(model, usage["input"], usage["output"])}
        prev = prev_id
        inp = [user_item(text, images)] if (prev or not has_prior) else history_items(conv_id, user_id)
        fallback_used = False
        try:
            for _ in range(6):  # 도구 호출 반복 상한
                params = {"model": model, "input": inp, "tools": tools, "stream": True, "store": True}
                if instructions:
                    params["instructions"] = instructions
                if prev:
                    params["previous_response_id"] = prev
                if effort:  # 추론 노력: none | low | medium | high | xhigh | max
                    params["reasoning"] = {"effort": effort}
                try:
                    stream = await client.responses.create(**params)
                except APIStatusError as e:
                    # 저장된 이전 응답이 만료/삭제됨 (400, code=previous_response_not_found) → 기록으로 복원
                    expired = (getattr(e, "code", None) == "previous_response_not_found"
                               or getattr(e, "param", None) == "previous_response_id")
                    if prev and not fallback_used and expired:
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
                        if item.type == "image_generation_call":
                            if item.result:
                                fmt = item.output_format or "png"  # png | webp | jpeg | gif | svg
                                url = storage.save_image_bytes(base64.b64decode(item.result),
                                                               "jpg" if fmt == "jpeg" else fmt)
                                images_out.append(url)
                                yield emit("image", url=url)
                            elif item.status == "failed":
                                msg = getattr(item.error, "message", None) if item.error else None
                                yield emit("status", d=f"⚠️ 이미지 생성 실패: {msg or '원인 미상'}")
                        elif item.type == "function_call":  # ResponseFunctionToolCall
                            calls.append(item)
                    elif t == "response.completed":
                        resp_id = ev.response.id
                        add_usage(usage, getattr(ev.response, "usage", None))
                    elif t == "response.incomplete":
                        resp_id = ev.response.id
                        add_usage(usage, getattr(ev.response, "usage", None))
                        reason = getattr(ev.response.incomplete_details, "reason", None) or "알 수 없음"
                        yield emit("status", d=f"답변이 중간에 끝났습니다 (사유: {reason}). '이어서 작성'을 눌러 주세요.")
                    elif t == "response.failed":
                        add_usage(usage, getattr(ev.response, "usage", None))
                        raise RuntimeError(getattr(ev.response.error, "message", None) or "응답 생성 실패")
                    elif t == "error":  # ResponseErrorEvent: code / message / param (최상위)
                        nested = getattr(ev, "error", None)
                        msg = getattr(ev, "message", None) or getattr(nested, "message", None) or str(ev)
                        code = getattr(ev, "code", None)
                        raise RuntimeError(f"{msg} ({code})" if code else msg)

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
            yield emit("usage", **usage_meta())
            if not text_out and not images_out:
                raise RuntimeError("모델 응답이 비어 있습니다 (텍스트·이미지 없음).")
        except Exception as e:
            error = str(e) if isinstance(e, (APIStatusError, RuntimeError)) else f"{type(e).__name__}: {e}"
            print(f"\n[오류] 대화 {conv_id} / 모델 {model}: {error}", flush=True)
            if not isinstance(e, (APIStatusError, RuntimeError)):
                traceback.print_exc()
            yield emit("error", d=error)
        finally:  # 중지·오류가 나도 받은 부분과 오류 내용은 저장 (화면을 다시 불러와도 보이도록)
            if text_out or images_out or error:
                meta = {"notes": notes, "model": model}
                if effort:
                    meta["effort"] = effort
                if any(usage.values()):
                    meta["usage"] = usage_meta()
                if error:
                    meta["error"] = error
                msg_id = storage.ins(
                    "INSERT INTO messages(conv_id, role, content, images, meta, response_id, created) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (conv_id, "assistant", text_out, json.dumps(images_out),
                     json.dumps(meta, ensure_ascii=False), None if error else resp_id, time.time()),
                )
            storage.touch_conversation(conv_id)
        yield emit("done", message_id=msg_id)

    return generate()


async def available_models() -> list[str]:
    """설정의 모델 목록 + API 키로 실제 쓸 수 있는 gpt 모델."""
    models = list(config.CHAT_MODELS)
    try:
        listed = {m.id async for m in get_client().models.list()}
        available = [m for m in config.CHAT_MODELS if m in listed]
        extra = sorted(
            (m for m in listed if m.startswith("gpt-") and m not in config.CHAT_MODELS
             and not any(x in m for x in ("image", "audio", "realtime", "tts", "transcribe", "search", "embedding"))
             and not m[-10:].replace("-", "").isdigit()),  # 날짜 스냅샷 제외
            reverse=True,
        )[:15]
        if available:
            models = available + extra
    except Exception as e:
        print(f"[안내] 모델 목록 조회 실패 (기본 목록 사용): {e}")
    if config.DEFAULT_MODEL not in models:
        models.insert(0, config.DEFAULT_MODEL)
    return models
