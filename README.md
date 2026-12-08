# GPT Chat

GPT API로 동작하는 ChatGPT 스타일 웹 챗봇입니다. 터미널에서 `gptchat` 명령으로 실행합니다.

- **최신 모델**: 기본 `gpt-6-luna`, 그 밖에 `gpt-6.2-sol`, `gpt-6.2-astra`, `gpt-6.1-terra`, `gpt-5.5` 선택 (API 키로 쓸 수 있는 모델은 자동으로 목록에 추가)
- **이미지 생성·편집**: "고양이 그려줘"로 생성, 사진을 올리고 "배경을 바다로 바꿔줘"로 편집, 결과에 "좀 더 밝게"처럼 연속 수정
- **대화 이어쓰기**: 모든 대화를 `data/chat.db`에 저장해 언제든 이어서 대화, 끊긴 답변은 "이어서 작성"
- **장기 메모리**: "기억해줘"라고 하면 저장해서 모든 대화에 반영, 화면과 터미널에서 관리

## 요구 사항
- Python 3.10 이상
- OpenAI API 키

## 설치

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

### API 키
키는 저장소 **밖**의 파일에 둡니다. `C:\keydata\gpt_key.py` 파일을 만들고 아래처럼 씁니다.

```python
open_aikey = "sk-..."
```

변수 이름은 대소문자를 구분하지 않습니다(`open_Aikey`도 인식). 다른 위치나 이름을 쓰려면 `.env`에 `KEY_FILE=경로`, `KEY_VAR=변수명`을 지정합니다.

### 설정 (선택)
```powershell
Copy-Item .env.example .env
```
모델, 시스템 프롬프트, 포트 등을 바꿀 수 있습니다. 비워 두면 기본값을 씁니다.

## 사용법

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

## 의존성 관리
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

## 동작 방식
- **이어쓰기**: Responses API의 `previous_response_id`로 직전 응답을 잇습니다. 이전 이미지까지 맥락에 남아서 연속 편집이 됩니다. 저장된 응답이 만료되면(`previous_response_not_found`) DB 기록으로 맥락을 자동 복원합니다.
- **메모리**: 모델에 `save_memory` / `delete_memory` 함수 도구를 주고, 저장된 메모리는 매 요청마다 지시문에 넣습니다.
- **이미지**: `image_generation` 도구를 씁니다. 생성 중에는 미리보기(`partial_images`)를 먼저 보여 주고, 결과는 `data/images/`에 저장합니다.

## 구조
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
data/                    대화 DB·이미지 (자동 생성, git 제외)
```

## 주의
- API 키는 저장소 밖(`C:\keydata\gpt_key.py`)에만 있고, git과 브라우저 어디에도 들어가지 않습니다.
- 이미지 생성은 텍스트보다 요금이 훨씬 비쌉니다.
- `--host 0.0.0.0`으로 실행하면 같은 네트워크의 다른 PC에서도 접속할 수 있습니다. 다만 인증이 없어서 접속한 사람 모두 내 API 키로 사용하고, 대화와 메모리도 함께 보게 됩니다.
