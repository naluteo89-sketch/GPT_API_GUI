"""설정: 실행 위치의 .env, 저장소 밖 API 키 파일, 모델 목록."""
import importlib.util
import os
from pathlib import Path

from dotenv import load_dotenv

# 명령을 실행한 폴더(프로젝트 루트)의 .env 를 읽는다.
load_dotenv(Path.cwd() / ".env")


def env_list(name: str, default: list[str]) -> list[str]:
    v = [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]
    return v or default


# API 키는 저장소 밖 파일의 변수에서 읽는다. 다른 위치·이름은 .env 의 KEY_FILE / KEY_VAR 로 지정.
KEY_FILE = Path(os.getenv("KEY_FILE", r"C:\keydata\gpt_key.py"))
KEY_VAR = os.getenv("KEY_VAR", "open_aikey")  # 대소문자 무시 (open_Aikey 도 인식)

# 대화 DB·이미지 저장 위치 (기본: 실행 폴더의 data/)
DATA_DIR = Path(os.getenv("DATA_DIR", "data")).resolve()
IMG_DIR = DATA_DIR / "images"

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
MAX_HISTORY = int(os.getenv("MAX_HISTORY", "40"))  # 맥락 복원 시 보낼 최대 메시지 수

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))


def load_api_key() -> tuple[str, str]:
    """(키, 출처 설명) 을 돌려준다. 키가 없으면 ("", 사유)."""
    if KEY_FILE.is_file():
        try:
            spec = importlib.util.spec_from_file_location("gpt_key", KEY_FILE)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            names = [n for n in vars(mod) if n.lower() == KEY_VAR.lower()]
            key = str(getattr(mod, names[0], "") or "").strip() if names else ""
            if key:
                return key, f"{KEY_FILE} ({names[0]})"
            reason = f"{KEY_FILE} 에 {KEY_VAR} 변수가 없거나 비어 있음"
        except Exception as e:
            reason = f"{KEY_FILE} 읽기 실패: {e}"
    else:
        reason = f"키 파일 없음: {KEY_FILE}"
    key = os.getenv("OPENAI_API_KEY", "").strip()  # 예비: 환경변수
    if key:
        return key, "환경변수 OPENAI_API_KEY"
    return "", reason


def mask(key: str) -> str:
    return f"{key[:5]}...{key[-4:]}" if len(key) > 12 else "****"
