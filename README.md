# 2026_osp_project_-

The repository contains two independent projects:

- `EwhaMarket/` — the original Flask marketplace, with its own `app.py`,
  `database.py`, templates, static assets, and requirements.
- `EumBang/` — the 이음방 project. Its static frontend keeps `ieumbang/` and
  `files/` as sibling directories under `frontend/`; its room backend lives in
  `backend/` with routes, services, templates, tests, and docs.

The existing local Firebase authentication file remains outside both projects
under the ignored `authentication/` directory. It is not tracked or changed.

## Run locally

From the repository root:

```text
python EwhaMarket/app.py
python EumBang/backend/app.py
```

The EwhaMarket app keeps its original Firebase-backed routes. The EumBang
backend reads the same local Firebase configuration only when a room request
needs it; tests inject an in-memory database instead.

EumBang now prefers the ignored `authentication/eumbang_firebase_auth.json` when
present, with `authentication/firebase_auth.json` as a legacy fallback. The
EumBang config automatically uses its sibling `eumbang_service_account.json`
as server credentials when present; no private JSON needs to be edited or committed.
`FIREBASE_AUTH_FILE` overrides the config path. `FIREBASE_SERVICE_ACCOUNT_FILE`
overrides the server-key path; relative key paths resolve against the config's
directory. These settings affect EumBang only. Service-account credentials remain
server-side and must never be shipped to the frontend or committed to Git.

## 이음방: 학교 이메일 인증 (A)

회원가입 1단계에서 `@ewha.ac.kr` 주소로 6자리 인증번호를 보내고, 확인된 이메일로만 가입할 수 있어요.
번호는 3분 동안 유효하고, 5번 틀리면 다시 받아야 해요. Firebase에는 번호의 해시만 `email_codes/`에 잠깐 저장돼요.

메일을 실제로 보내려면 보내는 Gmail 계정의 **앱 비밀번호**를 Git에 올라가지 않는
`authentication/eumbang_mail.json`에 넣어 주세요.

```json
{ "user": "eumbang.ewha@gmail.com", "app_password": "앱 비밀번호 16자리" }
```

환경변수 `EUMBANG_MAIL_USER`, `EUMBANG_MAIL_APP_PASSWORD`로도 설정할 수 있어요.
설정이 없으면 **개발 모드**로 동작해서, 메일 대신 서버 터미널에 인증번호가 출력돼요.
(`[이음방 개발 모드] ...@ewha.ac.kr 인증번호: 123456`)

## 이음방: connected room pages (B)

Open the Flask app at `/rooms/home` (original home), `/rooms/` (list, filters, room map),
`/rooms/register` (multipart registration with photo previews), or
`/rooms/<room_id>` (photo gallery, room details, links to A's reviews/handovers).
Use A's `/signup` and `/login`; these pages share the server session.
The Flask app now reads the actual HTML from `EumBang/frontend/`, including the
original login/signup, home, map, room form/detail and Mary's review pages.
`/frontend/files/index.html` and the original relative links work on the Flask server.
Opening HTML directly from disk still opens the unconnected static demo.
All source frontend files remain unchanged. CSS and `ieumbang/common.js` are served
byte-for-byte: original menu (including 문의함), typography, grids, filters, stars,
gallery and scaling. There is no replacement room stylesheet or copied room layout.
The backend adds a base URL, escaped data/CSRF bootstrap, and transport adapters for
demo scripts at response time. `routes/original_frontend.py` and `static/original-*.js`
contain this connection; passwords/session authentication use the existing UserService.
The source designs use a scaled desktop canvas; mobile styling is unchanged.

The original rating sliders, recommendations and residence period now persist with
the room; they are the owner's self-assessment, distinct from A's resident reviews.
Details show real linked handovers and reviews. The source's scroll list receives
all rooms, and its existing chips/dropdowns/sort work on those real records.
The JSON list API retains its filters, pagination and all-result map points.
Map-area search filters the entire current result set; nearby facilities use Kakao Places.
The 5/10 minute controls indicate approximate 400/800m circles, not calculated routes.
Drafts and favorites are stored only in the current browser, separately per account;
draft photos must be selected again. Inquiry/visit controls clearly report that
requests are not connected, and verified safety-route data is still pending.

The source room form had hardcoded summary text rather than listing inputs. Those
same elements are now editable: title, public address (optionally `· 정문 도보 N분`),
`월세 50 / 보증금 500 / 관리비 5` (만원; management fee optional), residence period,
`6.5평 · 3층`, and the existing tag for `YYYY-MM-DD` availability. No extra form rows
or checkbox groups are inserted. The original five-photo UI submits actual selected
files; sample thumbnails are not uploaded. Address geocoding is optional when Kakao
is configured, with no fabricated coordinates on failure. Facilities/manual coordinates
remain supported by the JSON/form API; the source form has no dedicated controls.
Mary's review form keeps its layout; native prompts collect the residence period and
four category scores missing from that source form. Video/edit/delete/helpful requests
are explicitly marked pending. Signup uses A's real send-code/verify-code endpoints and the same signup handler.
The server requires a verified matching email and consent on both legacy and JSON
signup URLs; phone values use A's normalized phone field. The static demo bypass is
never executed. SMTP and development mode follow A's existing configuration.

Preview without Firebase, from the repository root:

```sh
./venv/bin/python EumBang/backend/demo_rooms.py
```

Visit `http://127.0.0.1:5051/rooms/`. Sign in as `demo_owner` or `demo_student`
with password `DemoRoom123!`. These are local preview accounts only. Six sample
rooms use existing repository images. Registration, filtering and gallery work;
all demo records and uploads disappear when the preview stops.

For a real run, install `EumBang/backend/requirements.txt` in your environment,
configure the existing ignored Firebase auth file, and set `FLASK_SECRET_KEY`
to a stable private value. Launch EumBang on a different port from EwhaMarket:

```sh
./venv/bin/python -m flask --app EumBang/backend/app.py run --port 5051
```

Optional environment variables:

- `KAKAO_MAP_JS_KEY`: Kakao **JavaScript** key for the map. This is a browser-visible
  key; register your local/deployed web origin in Kakao. Markers use actual room
  coordinates for all filtered results, and registration supports picking an
  approximate public location. Without a working key, listing/registration and
  manual coordinate entry remain available. Walking time is entered by the owner,
  not calculated by Kakao. SDK reference: https://apis.map.kakao.com/web/documentation/
- `ROOM_UPLOAD_FOLDER`: absolute path to a persistent writable upload directory.
  The default is `EumBang/backend/static/room_uploads`. Room, review and handover
  photos share this folder. Existing `/static/room_uploads/<filename>` URLs keep
  working with an external directory. When changing folders, first **copy** existing
  uploads to the new location; setting a variable does not move images. Back up
  this directory alongside the database. GitHub does not back up user uploads.

Tests (in-memory database, no Firebase access):

```sh
cd EumBang/backend
PYTHONDONTWRITEBYTECODE=1 ../../venv/bin/python -m unittest discover -s tests -v
```

Still pending: real Firebase/browser acceptance, configured Kakao verification,
deployment and an actual backup schedule. Inquiry/visit requests and room edit/close
are separate follow-ups if included in the agreed scope. Standalone handover pages
retain A's existing templates because this frontend has no corresponding standalone
handover designs; room handover cards link to them.

---

# 한국어 안내

이 저장소에는 서로 독립된 프로젝트 두 개가 들어 있어요.

- `EwhaMarket/` — 원래 실습에서 만든 Flask 마켓. `app.py`, `database.py`, 템플릿, 정적 파일, requirements를 따로 가지고 있어요.
- `EumBang/` — 이음방 프로젝트.
  - `frontend/`: 정적 디자인 파일 (`ieumbang/`, `files/`, `ieumbang-Mary'sPart/`)
  - `backend/`: Flask 서버 (routes, services, templates, tests, docs)

Firebase 인증 파일은 두 프로젝트 바깥의 `authentication/` 폴더에 있고, 이 폴더는 Git에 올라가지 않아요.

## 실행하기

저장소 맨 바깥 폴더에서:

```text
python EwhaMarket/app.py
python EumBang/backend/app.py
```

- EwhaMarket은 원래대로 Firebase를 사용해요.
- 이음방은 실제로 데이터가 필요할 때만 Firebase에 연결하고, 테스트는 메모리 속 가짜 DB를 써요.

### 이음방 Firebase 설정

- `authentication/eumbang_firebase_auth.json`이 있으면 그 파일을 쓰고, 없으면 `authentication/firebase_auth.json`을 써요.
- 같은 폴더에 `eumbang_service_account.json`이 있으면 서버용 인증 키로 자동 사용해요.
- 환경변수 `FIREBASE_AUTH_FILE`로 설정 파일 경로를, `FIREBASE_SERVICE_ACCOUNT_FILE`로 서버 키 경로를 바꿀 수 있어요.
- 서버 키(service account)는 절대 프론트엔드에 넣거나 Git에 커밋하면 안 돼요.

## 이음방 화면 주소

| 주소 | 화면 | 담당 |
|---|---|---|
| `/signup`, `/login`, `/logout` | 회원가입(학교 이메일 인증) · 로그인 · 로그아웃 | A |
| `/rooms/` | 방 찾기 (조건 검색, 페이지, 지도) | B |
| `/rooms/register` | 방 내놓기 (사진 여러 장 업로드) | B |
| `/rooms/<방 id>` | 방 상세 (사진, 정보, 후기·물려주기 링크) | B |
| `/reviews/` | 거주 후기 목록 · 상세 · 쓰기 | A |
| `/handover/` | 물려주기 목록 · 상세 · 등록 · 받을게요 신청 | A |

모든 화면은 같은 로그인 세션을 써요. Flask는 `EumBang/frontend/`의 원본 HTML과 CSS를 그대로 읽고 서버 데이터와 연결해요. 파일을 직접 열면 서버와 연결되지 않은 예전 데모 화면이 나와요.

## Firebase 없이 미리보기

저장소 맨 바깥 폴더에서:

```sh
python EumBang/backend/demo_rooms.py
```

`http://127.0.0.1:5051/rooms/`에 들어가서 `demo_owner` 또는 `demo_student` / 비밀번호 `DemoRoom123!`로 로그인하세요.

- 샘플 방 6개가 저장소 안의 이미지로 만들어져 있어요.
- 방 등록, 검색, 사진 보기가 모두 동작해요.
- 미리보기를 끄면 데이터와 업로드한 사진이 모두 사라져요.
- 회원가입 인증번호는 메일 대신 터미널에 출력돼요.

## 실제로 실행하기

1. `EumBang/backend/requirements.txt`를 설치해요. (`pip install -r EumBang/backend/requirements.txt`)
2. `authentication/` 폴더에 Firebase 설정 파일을 넣어요.
3. 환경변수 `FLASK_SECRET_KEY`에 고정된 비밀 값을 넣어요. (없으면 서버를 켤 때마다 로그인이 풀려요)
4. EwhaMarket과 다른 포트로 실행해요.

```sh
python -m flask --app EumBang/backend/app.py run --port 5051
```

### 선택 환경변수

- `KAKAO_MAP_JS_KEY`: 지도용 카카오 **JavaScript** 키.
  - 브라우저에 보이는 키라서, 카카오 개발자 사이트에 실행할 주소(예: `http://localhost:5000`)를 등록해야 해요.
  - 검색 결과의 모든 방이 실제 좌표로 지도에 표시되고, 방을 등록할 때 지도에서 대략적인 위치를 고를 수 있어요.
  - 키가 없어도 방 목록·등록과 좌표 직접 입력은 그대로 쓸 수 있어요.
  - 도보 시간은 카카오가 계산하지 않고 방을 올리는 사람이 직접 입력해요.
- `ROOM_UPLOAD_FOLDER`: 사진을 저장할 폴더의 절대 경로.
  - 기본값은 `EumBang/backend/static/room_uploads`이고, 방·후기·물려주기 사진이 모두 여기에 저장돼요.
  - 폴더를 바꿔도 기존 `/static/room_uploads/<파일명>` 주소는 그대로 동작해요.
  - 폴더를 바꿀 때는 기존 사진을 새 폴더로 **먼저 복사**해야 해요. 환경변수만 바꾼다고 사진이 옮겨지지 않아요.
  - 사용자가 올린 사진은 GitHub에 백업되지 않으니 DB와 함께 따로 백업해야 해요.
- `EUMBANG_MAIL_USER`, `EUMBANG_MAIL_APP_PASSWORD`: 인증 메일을 보낼 Gmail 계정과 앱 비밀번호. 자세한 내용은 위의 "학교 이메일 인증" 섹션을 보세요.

## 테스트

Firebase에 접속하지 않고 메모리 속 가짜 DB로 실행돼요.

```sh
cd EumBang/backend
python -m unittest discover -s tests -v
```

## 남은 일

- 실제 Firebase·브라우저에서 최종 확인, 카카오 지도 키 설정 확인
- 배포와 사진 백업 일정
- 문의·방문 신청, 방 수정·마감 기능 (합의한 범위에 들어가면 따로 진행)
- 독립 물려주기 화면 디자인 연결 (현재 원본 frontend에는 해당 화면이 없어 A의 템플릿 사용)
