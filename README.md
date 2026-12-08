# GPT Chat

**API 키만 있으면 바로 쓰는, 내 마음대로 고쳐 쓰는 ChatGPT 스타일 GUI**

<p align="center">
  <img src="docs/images/01_main.png" alt="GPT Chat 메인 화면" width="900">
</p>

## 왜 만들었나
OpenAI API 키는 있지만 가끔은 터미널이나 코드 대신 **GUI로 편하게 쓰고 싶은 사람**(저 같은 유형)을 위해 만들었습니다.
완성된 서비스가 아니라 **직접 고쳐 쓰는 라이브러리**를 목표로 합니다.

- **모델 선택의 자유도** — 대화 모델을 골라 쓰고, API 키로 쓸 수 있는 모델은 자동으로 목록에 추가됩니다.
- **이미지 모델 세부 선택** — 이미지 생성·편집 모델과 크기를 따로 고를 수 있습니다.
- **페르소나 커스텀** — 챗봇의 역할·말투·전문 분야를 원하는 대로 정할 수 있습니다.
- **나만의 스타일** — 화면(`src/gptchat/static/index.html`) 하나만 고치면 디자인을 내 취향대로 바꿀 수 있습니다.
- **API 활용 경험** — Responses API 스트리밍, 이미지 도구, 함수 도구, 토큰 계산을 실제 코드로 다뤄 보며 익힐 수 있습니다.

## 빠른 시작
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
gptchat serve --open
```
API 키는 `C:\keydata\gpt_key.py`에 `open_aikey = "sk-..."`로 저장합니다. 자세한 설치·설정은 아래 상세 설명을 보세요.

---

## 상세 설명

### 기능
- **최신 모델**: 기본 `gpt-6-luna`, 그 밖에 `gpt-6.2-sol`, `gpt-6.2-astra`, `gpt-6.1-terra`, `gpt-5.5` 선택 (API 키로 쓸 수 있는 모델은 자동으로 목록에 추가)
- **이미지 생성·편집**: "고양이 그려줘"로 생성, 사진을 올리고 "배경을 바다로 바꿔줘"로 편집, 결과에 "좀 더 밝게"처럼 연속 수정
- **대화 이어쓰기**: 모든 대화를 `data/chat.db`에 저장해 언제든 이어서 대화, 끊긴 답변은 "이어서 작성"
- **장기 메모리**: "기억해줘"라고 하면 저장해서 모든 대화에 반영, 화면과 터미널에서 관리
- **토큰 예측치**: 입력창 옆 칸에 보내기 전 예상 입력 토큰·비용, 마지막 응답과 대화 누적 사용량 표시. 답변마다 입력·출력 토큰 표시
- **추론 노력 설정**: 상단 '노력'에서 none / low / medium / high / xhigh / max 선택 (기본은 모델 기본값). 높을수록 깊이 생각하지만 느려지고 추론 토큰이 늘어남. 답변 아래에 사용한 단계 표시
- **테마**: 🌙 다크 / ☀️ 화이트 / 💻 시스템(운영체제 설정 따름), `Ctrl+Shift+L`로 전환
- **페르소나 프리셋**: 예시 4종(코딩 도우미·번역가·이미지 디렉터·글쓰기 코치) + 내 프리셋 저장·전환, 상단 칩에 현재 페르소나 표시
- **대화 관리**: 제목·내용 검색(`Ctrl+K`), 📌 고정, 오늘/어제/지난 7일 등 날짜별 묶음, 이름 변경
- **메시지 편의**: 내 메시지 ✎ 수정 후 다시 보내기(빈 입력창에서 `↑`), 복사, 다시 보내기, 답변 🔊 소리 내어 읽기, 🎤 음성 입력(Chrome·Edge), 메시지 시간 표시, 맨 아래로 버튼
- **키보드 단축키**: ChatGPT와 같은 조합 (새 채팅 `Ctrl+Shift+O`, 마지막 답변 복사 `Ctrl+Shift+C`, 코드 복사 `Ctrl+Shift+;`, 사이드바 `Ctrl+Shift+S`, 중지 `Esc` 등, 전체 목록 `Ctrl+/`)
- **설정**: 글자 크기 4단계, 전송 키(Enter / Ctrl+Enter), 대화 내보내기(Markdown / JSON)

### 요구 사항
- Python 3.10 이상
- OpenAI API 키

### 설치

PowerShell에서 프로젝트 폴더로 이동한 뒤 실행합니다.

```powershell
# 1. 가상환경 만들고 켜기
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. 설치 (gptchat 명령이 등록됨)
#    잠금 파일이 있으면 그 버전 그대로 설치합니다
pip install -c requirements.lock.txt -e .
#    잠금 파일이 아직 없으면
pip install -e .
```

> `Activate.ps1` 실행이 막히면 한 번만 실행하세요:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
> (명령 프롬프트 cmd에서는 `.venv\Scripts\activate.bat`)

#### API 키
키는 저장소 **밖**의 파일에 둡니다. `C:\keydata\gpt_key.py` 파일을 만들고 아래처럼 씁니다.

```python
open_aikey = "sk-..."
```

변수 이름은 대소문자를 구분하지 않습니다(`open_Aikey`도 인식). 다른 위치나 이름을 쓰려면 `.env`에 `KEY_FILE=경로`, `KEY_VAR=변수명`을 지정합니다.

#### 설정 (선택)
```powershell
Copy-Item .env.example .env
```
모델, 시스템 프롬프트, 포트 등을 바꿀 수 있습니다. 비워 두면 기본값을 씁니다.

### 사용법

가상환경을 켠 상태(`.venv\Scripts\Activate.ps1`)에서 프로젝트 폴더 안에서 실행합니다.

```powershell
gptchat check            # 환경·패키지·API 키 점검
gptchat check --online   # 실제 API에 연결해 키와 모델까지 확인
gptchat serve            # 서버 실행 → http://127.0.0.1:8000
gptchat serve --open     # 실행하고 브라우저 열기
```

| 명령 | 설명 |
|---|---|
| `gptchat serve [--host H] [--port P] [--open] [--reload]` | 웹 서버 실행. `--reload`는 코드 수정 시 자동 재시작(개발용) |
| `gptchat check [--online]` | Python·패키지 버전, API 키, 설정 점검 |
| `gptchat memory list` | 기억한 내용 보기 |
| `gptchat memory add <내용>` | 기억 추가 (예: `gptchat memory add 나는 FastAPI를 주로 쓴다`) |
| `gptchat memory rm <번호>` | 기억 삭제 |
| `gptchat memory clear [-y]` | 기억 전체 삭제 |
| `gptchat conv list` / `gptchat conv rm <ID>` | 저장된 대화 보기 / 삭제 |
| `gptchat --version`, `gptchat -h` | 버전, 도움말 |

`gptchat` 대신 `python -m gptchat serve`처럼 실행해도 됩니다.

### 의존성 관리
| 파일 | 역할 |
|---|---|
| `pyproject.toml` | 직접 쓰는 패키지와 호환 범위 (openai 3.66 이상 4 미만, fastapi 0.165.x, uvicorn 0.52 이상 등), `gptchat` 명령 등록 |
| `requirements.lock.txt` | 설치된 모든 패키지의 정확한 버전. git에 커밋해서 어느 PC에서나 같은 버전 사용 |

```powershell
# 잠금 파일 만들기 (처음 설치 후 한 번)
pip freeze --exclude-editable > requirements.lock.txt

# 업데이트: 호환 범위 안에서 최신으로 → 충돌 검사 → 잠금 파일 갱신
pip install -U -e .
pip check
pip freeze --exclude-editable > requirements.lock.txt
```

코드는 OpenAI 공식 SDK [openai-python](https://github.com/openai/openai-python)의 Responses API 타입(`ResponseStreamEvent`, `ImageGenerationCall`, `tool_param.ImageGeneration`, `FunctionToolParam`)에 맞춰 작성했습니다.

### 동작 방식
- **이어쓰기**: Responses API의 `previous_response_id`로 직전 응답을 잇습니다. 이전 이미지까지 맥락에 남아서 연속 편집이 됩니다. 저장된 응답이 만료되면(`previous_response_not_found`) DB 기록으로 맥락을 자동 복원합니다.
- **메모리**: 모델에 `save_memory` / `delete_memory` 함수 도구를 주고, 저장된 메모리는 매 요청마다 지시문에 넣습니다.
- **토큰 예측치**: 보내기 전 입력 토큰은 OpenAI 토큰 계산 API(`responses.input_tokens.count`)로 정확히 셉니다. 실패하면 어림값(≈, 노란색)을 보여 줍니다. 실제 사용량은 응답의 `usage`(입력·출력·캐시·추론 토큰)이고, 도구 호출로 여러 번 요청하면 합산합니다. 비용은 `.env`의 `MODEL_PRICES` 단가로 계산한 예상치이며, 캐시 할인과 이미지 생성 요금은 들어가지 않습니다.
- **이미지**: `image_generation` 도구를 씁니다. 생성 중에는 미리보기(`partial_images`)를 먼저 보여 주고, 결과는 `data/images/`에 저장합니다.

### 구조
```
pyproject.toml           패키지 정보·의존성·gptchat 명령 등록
requirements.lock.txt    의존성 잠금 (pip freeze로 생성)
.env.example             설정 예시 (.env는 git 제외)
src/gptchat/
├─ cli.py                터미널 명령 (serve / check / memory / conv)
├─ server.py             FastAPI 라우트
├─ chat.py               OpenAI 호출·스트리밍·도구 처리
├─ storage.py            SQLite·이미지 파일·메모리
├─ config.py             .env, API 키 파일, 모델 설정
└─ static/index.html     채팅 화면
docs/images/             README 스크린샷
data/                    대화 DB·이미지 (자동 생성, git 제외)
```

### 주의
- API 키는 저장소 밖(`C:\keydata\gpt_key.py`)에만 있고, git과 브라우저 어디에도 들어가지 않습니다.
- 이미지 생성은 텍스트보다 요금이 훨씬 비쌉니다.
- `--host 0.0.0.0`으로 실행하면 같은 네트워크의 다른 PC에서도 접속할 수 있습니다. 다만 인증이 없어서 접속한 사람 모두 내 API 키로 사용하고, 대화와 메모리도 함께 보게 됩니다.
