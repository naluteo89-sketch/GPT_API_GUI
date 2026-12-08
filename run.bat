@echo off
chcp 65001 > nul
cd /d "%~dp0"

if not exist ".venv" (
    echo [1/3] 가상환경 생성 중...
    python -m venv .venv
)

call .venv\Scripts\activate.bat

echo [2/3] 패키지 설치 확인 중...
pip install -q -r requirements.txt

if not exist ".env" copy .env.example .env > nul

if not exist "C:\keydata\gpt_key.py" (
    echo.
    echo [안내] 키 파일이 없습니다: C:\keydata\gpt_key.py
    echo        아래 내용으로 파일을 만든 뒤 다시 실행하세요.
    echo        open_aikey = "sk-..."
    pause
    exit /b
)

echo [3/3] 서버 시작 - 브라우저에서 http://127.0.0.1:8000 접속
start "" http://127.0.0.1:8000
python app.py
pause
