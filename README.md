# Tiny Second-hand Shopping Platform

FastAPI와 비동기 SQLAlchemy로 만든 소규모 중고거래 플랫폼 느린장터입니다.
회원 가입, 상품 등록·검색, 3초 폴링 채팅, 포인트 송금, 신고 기반 차단,
직원 관리 화면이 있습니다.

## 준비 사항

- Python 3.13 이상
- [uv](https://docs.astral.sh/uv/)

## 실행

저장소 루트에서 순서대로 실행합니다.

```bash
uv sync --frozen
APP_DATABASE_URL=sqlite+aiosqlite:///./app.db uv run alembic upgrade head
```

최초 직원 계정은 한 번만 만듭니다. 셸 기록에 비밀번호가 남지 않게
대화형으로 입력합니다.

```bash
read -r -p "Staff username: " STAFF_USERNAME
read -r -s -p "Staff password: " STAFF_PASSWORD; printf '\n'
export STAFF_USERNAME STAFF_PASSWORD
APP_DATABASE_URL=sqlite+aiosqlite:///./app.db uv run python -m app.bootstrap_staff
unset STAFF_USERNAME STAFF_PASSWORD
```

서버를 켜고 <http://127.0.0.1:8000/products/>에 접속합니다.

```bash
APP_DATABASE_URL=sqlite+aiosqlite:///./app.db uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 환경 변수

설정은 `APP_` 접두사를 쓰고 `.env` 파일은 자동으로 읽지 않습니다.

| 변수 | 개발 기본값 | 설명 |
| --- | --- | --- |
| `APP_ENVIRONMENT` | `development` | `development` 또는 `production` |
| `APP_SECRET_KEY` | 개발 전용 키 | 서명 키. 운영에서는 32자 이상 별도 값 필수 |
| `APP_DATABASE_URL` | `sqlite+aiosqlite:///./app.db` | SQLite 또는 PostgreSQL URL |
| `APP_SESSION_COOKIE_NAME` | `tiny_session` | 세션 쿠키 이름 |
| `APP_SESSION_HTTPS_ONLY` | `false` | 개발 HTTP용. 운영에서 생략하면 `true` |
| `APP_ALLOWED_HOSTS` | `127.0.0.1,localhost,test,testserver` | 허용 Host 목록 |
| `APP_STATIC_DIRECTORY` | `static` | 정적 파일 디렉터리 |
| `APP_MEDIA_DIRECTORY` | `media` | 상품 이미지 디렉터리 |

운영용 PostgreSQL 예시입니다. 운영에서는 Secure 쿠키가 기본값이고,
`APP_SESSION_HTTPS_ONLY=false`를 명시하면 설정 검증이 실패합니다.

```bash
export APP_ENVIRONMENT='production'
export APP_SECRET_KEY='<32자-이상의-운영-전용-비밀값>'
export APP_DATABASE_URL='postgresql+asyncpg://<user>:<password>@<host>:5432/<database>'
export APP_ALLOWED_HOSTS='["market.example"]'
```

## 테스트와 검사

```bash
uv run pytest -q
uv run ruff check .
uv run basedpyright
```

## 미디어 정리

업로드 이미지는 `media/`에 저장됩니다. 아래 명령으로 데이터베이스와
파일의 불일치를 찾고, `--apply`를 붙이면 참조되지 않는 파일을 지웁니다.
사라진 파일을 복구하지는 않으니 운영에서는 백업이 필요합니다.

```bash
APP_DATABASE_URL=sqlite+aiosqlite:///./app.db uv run python -m app.features.products.maintenance scan --json
APP_DATABASE_URL=sqlite+aiosqlite:///./app.db uv run python -m app.features.products.maintenance scan --json --apply
```

## 주요 경로

| 기능 | 경로 |
| --- | --- |
| 계정 | `/signup`, `/login`, `/logout`, `/mypage`, `/users/{username}` |
| 상품 | `/products/`, `/products/new`, `/products/mine`, `/products/{id}` |
| 채팅 | `/chat/global`, `/chat/users/{username}` |
| 포인트 | `/ledger/new`, `/ledger` |
| 신고 | `/users/{username}/report`, `/products/{id}/report` |
| 직원 | `/staff/users`, `/staff/products`, `/staff/reports`, `/staff/audits` 등 |

## 보안 설계 요약

- 비밀번호는 Argon2로 해시하고, 로그인 실패가 쌓이면 시도를 제한합니다.
- 세션 쿠키는 서명하며 로그인마다 세션 버전과 CSRF 토큰을 같이
  교체합니다. 동시 로그인은 마지막 것만 유효합니다.
- 상태를 바꾸는 폼은 전부 CSRF 토큰을 검사합니다. 출력은 Jinja
  autoescape, 쿼리는 파라미터 바인딩만 씁니다.
- 업로드는 파일을 실제로 디코딩해 검사하고 baseline JPEG만 받습니다.
- 송금과 신고 처리는 트랜잭션 하나로 묶어 동시 요청에도 안전합니다.
- 채팅은 WebSocket이 아니라 3초 HTTP 폴링입니다. SQLite와 로컬 미디어는
  개발용이고, 여러 인스턴스로 운영하려면 PostgreSQL이 필요합니다.

개발 과정과 보안 약점 정리는 [docs/report.md](docs/report.md)에 있습니다.
