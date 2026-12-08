"""터미널 명령어: gptchat serve | check | memory | conv"""
import argparse
import datetime as dt
import sys
import webbrowser
from importlib.metadata import PackageNotFoundError, version

from . import __version__, config


def _out(*a) -> None:
    print(*a, flush=True)


# ---------------------------------------------------------------- serve
def cmd_serve(args) -> int:
    import uvicorn

    host, port = args.host or config.HOST, args.port or config.PORT
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"
    key, source = config.load_api_key()
    _out(f"GPT Chat {__version__}")
    _out(f"  API 키 : {'불러옴 (' + source + ')' if key else '없음 - ' + source}")
    _out(f"  데이터 : {config.DATA_DIR}")
    _out(f"  주소   : {url}  (종료: Ctrl+C)")
    if host in ("0.0.0.0", "::"):
        _out("  [주의] 외부 접속이 열려 있습니다. 인증이 없으니 신뢰할 수 있는 네트워크에서만 쓰세요.")
    if args.open:
        webbrowser.open(url)
    uvicorn.run("gptchat.server:app", host=host, port=port, reload=args.reload, log_level=args.log_level)
    return 0


# ---------------------------------------------------------------- check
def cmd_check(args) -> int:
    ok = True
    _out(f"Python   : {sys.version.split()[0]}" + ("" if sys.version_info >= (3, 10) else "  ✗ 3.10 이상 필요"))
    ok &= sys.version_info >= (3, 10)
    for pkg in ("openai", "fastapi", "uvicorn", "pydantic", "python-dotenv"):
        try:
            _out(f"{pkg:<9}: {version(pkg)}")
        except PackageNotFoundError:
            _out(f"{pkg:<9}: ✗ 설치 안 됨")
            ok = False

    key, source = config.load_api_key()
    if key:
        _out(f"API 키   : ✓ {config.mask(key)} ({source})")
    else:
        _out(f"API 키   : ✗ {source}")
        _out(f'           {config.KEY_FILE} 에  open_aikey = "sk-..."  를 작성하세요.')
        ok = False
    _out(f"데이터   : {config.DATA_DIR}")
    _out(f"대화 모델: {config.DEFAULT_MODEL} (목록: {', '.join(config.CHAT_MODELS)})")
    _out(f"이미지   : {config.DEFAULT_IMAGE_MODEL}")

    if args.online and key:
        from openai import OpenAI

        try:
            ids = {m.id for m in OpenAI(api_key=key).models.list()}
            _out(f"API 연결 : ✓ 사용 가능한 모델 {len(ids)}개")
            for m in [config.DEFAULT_MODEL, config.DEFAULT_IMAGE_MODEL]:
                _out(f"           {m}: {'✓' if m in ids else '✗ 이 키로는 목록에 없음'}")
        except Exception as e:
            _out(f"API 연결 : ✗ {e}")
            ok = False
    _out("결과     : " + ("정상" if ok else "문제 있음"))
    return 0 if ok else 1


# ---------------------------------------------------------------- memory
def cmd_memory(args) -> int:
    from . import storage

    if args.action == "list":
        mems = storage.list_memories()
        if not mems:
            _out("기억한 내용이 없습니다.")
        for m in mems:
            _out(f"#{m['id']:<4} {m['content']}")
    elif args.action == "add":
        text = " ".join(args.text).strip()
        if not text:
            _out("추가할 내용을 입력하세요. 예) gptchat memory add 나는 Python을 주로 쓴다")
            return 1
        _out(f"저장했습니다 (#{storage.add_memory(text)})")
    elif args.action == "rm":
        row = storage.get_memory(args.id)
        if not row:
            _out(f"#{args.id} 항목이 없습니다.")
            return 1
        storage.delete_memory(args.id)
        _out(f"삭제했습니다: {row['content']}")
    elif args.action == "clear":
        if not args.yes and input("기억한 내용을 모두 삭제할까요? [y/N] ").strip().lower() != "y":
            _out("취소했습니다.")
            return 1
        storage.clear_memories()
        _out("모두 삭제했습니다.")
    return 0


# ---------------------------------------------------------------- conv
def cmd_conv(args) -> int:
    from . import storage

    if args.action == "list":
        convs = storage.list_conversations()
        if not convs:
            _out("저장된 대화가 없습니다.")
        for c in convs:
            when = dt.datetime.fromtimestamp(c["updated"]).strftime("%Y-%m-%d %H:%M")
            _out(f"{c['id']}  {when}  {c['title']}")
    elif args.action == "rm":
        if not storage.get_conversation(args.id):
            _out(f"{args.id} 대화가 없습니다.")
            return 1
        storage.delete_conversation(args.id)
        _out("삭제했습니다.")
    return 0


# ---------------------------------------------------------------- 진입점
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gptchat", description="GPT API 기반 ChatGPT 스타일 챗봇")
    p.add_argument("-V", "--version", action="version", version=f"gptchat {__version__}")
    sub = p.add_subparsers(dest="cmd", metavar="명령")

    s = sub.add_parser("serve", help="웹 서버 실행")
    s.add_argument("--host", help=f"접속 주소 (기본 {config.HOST}, 외부 허용은 0.0.0.0)")
    s.add_argument("--port", type=int, help=f"포트 (기본 {config.PORT})")
    s.add_argument("--open", action="store_true", help="실행 후 브라우저 열기")
    s.add_argument("--reload", action="store_true", help="코드 수정 시 자동 재시작 (개발용)")
    s.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"])
    s.set_defaults(func=cmd_serve)

    c = sub.add_parser("check", help="환경·API 키·패키지 점검")
    c.add_argument("--online", action="store_true", help="실제 API 에 연결해 키와 모델 확인")
    c.set_defaults(func=cmd_check)

    m = sub.add_parser("memory", help="장기 메모리 관리")
    msub = m.add_subparsers(dest="action", required=True, metavar="동작")
    msub.add_parser("list", help="목록")
    ma = msub.add_parser("add", help="추가")
    ma.add_argument("text", nargs="+", help="기억할 내용")
    mr = msub.add_parser("rm", help="삭제")
    mr.add_argument("id", type=int, help="메모리 번호")
    mc = msub.add_parser("clear", help="전체 삭제")
    mc.add_argument("-y", "--yes", action="store_true", help="확인 없이 삭제")
    m.set_defaults(func=cmd_memory)

    v = sub.add_parser("conv", help="저장된 대화 관리")
    vsub = v.add_subparsers(dest="action", required=True, metavar="동작")
    vsub.add_parser("list", help="목록")
    vr = vsub.add_parser("rm", help="삭제")
    vr.add_argument("id", help="대화 ID (conv list 로 확인)")
    v.set_defaults(func=cmd_conv)
    return p


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # 리다이렉트해도 한글이 깨지지 않게
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        sys.exit(0)
    try:
        sys.exit(args.func(args))
    except KeyboardInterrupt:
        sys.exit(130)
