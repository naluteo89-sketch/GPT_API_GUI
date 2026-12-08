"""GPT API 기반 ChatGPT 스타일 챗봇."""
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("gptchat")
except PackageNotFoundError:  # 설치하지 않고 소스에서 바로 실행한 경우
    __version__ = "0.0.0-dev"
