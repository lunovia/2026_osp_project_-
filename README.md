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
일반 Gmail 비밀번호가 아니라 Google에서 발급한 16자리 앱 비밀번호를 사용하세요.
앱 비밀번호를 받기 위한 Google 계정 설정은 계정 소유자가 직접 해 주세요.
SMTP 465/587 연결은 certifi 인증서 목록으로 서버 인증서와 호스트 이름을 확인해요.
설정이 없으면 **개발 모드**로 동작해서, 메일 대신 서버 터미널에 인증번호가 출력돼요.
(`[이음방 개발 모드] ...@ewha.ac.kr 인증번호: 123456`)

## 이음방: connected room pages (B)

Open the Flask app at `/rooms/home` (original home), `/rooms/` (list, filters, room map),
`/rooms/register` (multipart registration with photo previews), or
`/rooms/<room_id>` (photo gallery, room details, links to A's reviews/handovers).
Use A's `/signup` and `/login`; these pages share the server session.
The room adapter reads the original home, map, room form/detail, drafts and inquiry
HTML from `EumBang/frontend/`. Source files remain unchanged. Original relative
links work on the Flask server; opening HTML directly still opens the old static demo.
Auth, account recovery, reviews and handovers use A's current templates/controllers.
Old static auth/review links redirect to these current routes, preserving room links.
All pages reuse the same server-rendered menu and login session. The old room
backend templates/assets remain in the repository for preservation; normal room
pages use the source adapter.

Room photos, owner ratings, recommendations and draft fields connect to real server
records. The map uses actual filtered room coordinates; walking times are owner
input, not calculated routes. Unverified safety routes and room editing/closing remain outside the implemented scope.
Questions and visit requests now use the original inquiry/inbox screens with server storage. A's room/handover reviews,
review editing/deletion/helpful votes, email verification and account recovery are
preserved. No video upload is advertised.

Preview without Firebase, from the repository root:

```sh
./venv/bin/python EumBang/backend/demo_rooms.py
```

Visit `http://127.0.0.1:5052/rooms/`. Sign in as `demo_owner` or `demo_student`
with password `DemoRoom123!`. These are local preview accounts only. Six sample
rooms use existing repository images. Registration, filtering and gallery work;
all demo records and uploads disappear when the preview stops.
The preview reads the existing JavaScript map key from frontend/ieumbang/kakao-config.js
when KAKAO_MAP_JS_KEY is not set. The environment variable still takes precedence.
Use http://127.0.0.1:5052 (confirmed allowed by the team Kakao app). A different
hostname or port must first be registered as a JavaScript SDK domain in Kakao.
The default preview port is 5052; no source key or frontend design files are changed.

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

Before shared deployment, configure a real mail sender, verify Kakao for the exact
web origin, choose a persistent upload disk and keep private backups on another disk.
A test request accepted by SMTP is not proof of inbox delivery. The local preview
intentionally uses temporary data and never sends real mail.

## Questions and visit requests

The room detail buttons open the original inquiry design. `/inquiries/new?room_id=…`
lets a signed-in student select questions or a visit date/time; `/inquiries/` shows
sent/received requests and owner replies. The shared header includes `문의함`.
Original `/frontend/files/inquiry.html` and `inbox.html` links still work.

Records live in the new `inquiries` node, with server-derived sender/owner IDs,
room ID/title snapshot, request type, questions or visit slot, message, reply and UTC
timestamps. Existing A nodes and EwhaMarket nodes are unchanged. No Firebase rules
are changed by this implementation; use the existing server-side credentials.
Only the sender and room owner can read a record, and only that owner can reply.
CSRF, field limits, future visit dates (Seoul time, tomorrow through one year),
idempotent sends and conditional replies prevent invalid or duplicate writes.
An existing reply cannot be overwritten. Server errors are shown rather than
claiming a request was sent. Browser localStorage is not used for these records.

A text reply and the visit schedule have separate states. In the inbox, the owner
can confirm an exact time within the requested date/band, propose another time, or
reject a visit. The requester accepts a proposal or cancels; either participant can
cancel a confirmed visit. Scheduling uses Seoul time, half-hour start times between
09:00 and 21:00, and a duration of 30 or 60 minutes. The nested `visit.status` is
`pending`, `proposed`, `confirmed`, `rejected` or `cancelled`.

`visit_calendars/{owner_id}` stores schedules separately from original inquiries.
ETag conditional writes prevent overlapping confirmed appointments across all rooms
of one owner. Adjacent visits are allowed, and proposals reserve no time until
accepted. Accepting an outdated proposal returns a conflict instead of silently
accepting a changed time. Closed rooms cannot receive new requests or confirmations;
existing confirmed appointments remain visible and can be cancelled explicitly.
No email/SMS/push notification is sent. Reopening the inbox retrieves current
records; there is no realtime chat or reply editing. The demo uses an isolated
temporary database; the real Firebase was not changed during implementation.

## My rooms, favorites and comparison

The shared menu includes `내 방` (`/rooms/mine`) and `찜` (`/favorites/`). Owners can
edit their room information and photos, close recruitment, and reopen it. Closing
sets `status=closed` and hides the room from search without deleting it, its photos,
reviews, favorites or inquiries. A revision check rejects stale room edits. When
replacing photos, old files remain on disk for existing links and backups; no
automatic cleanup deletes them.

The heart on room details saves account-scoped entries under
`favorites/{user_id}/{room_id}` so they persist across devices with real Firebase.
Existing browser-only favorites can be copied explicitly using the import button;
the old browser data is retained. Select 2–3 saved rooms to compare photos, rent,
deposit, maintenance fee, walking time, size and facilities. The estimated monthly
cost is rent plus maintenance fee and excludes separately billed utilities.

For a ready-to-show local example with favorites and visit requests:

```sh
./venv/bin/python EumBang/backend/demo_rooms.py --port 5052 --showcase
```

Use `demo_owner` to manage rooms and received requests, or `demo_student` to accept
proposals. Both use the demo password `DemoRoom123!`. This example writes only to
temporary memory and resets when the server stops.

## Map, review summaries and completed handovers

- The room map has an account-specific `찜한 방만 보기` toggle. It combines with
  existing search conditions and updates both the list and map markers. Reload the
  map after changing favorites in another tab.
- Selected room cards show published room-review averages, per-category scores,
  review counts and author-selected tags. Missing scores are omitted from averages;
  handover reviews are excluded. Room details link to all related items with each
  item's price and current status. No review-condition filters were added.
- Authors may select up to five optional room-review tags. Existing reviews without
  tags still work. Summary scores cover all matching room reviews, across pages,
  and represent personal experiences rather than verified facility/safety guarantees.
- At Kakao zoom level 6 or farther out, nearby room markers are clustered. Zooming
  back in restores price labels; filtering rebuilds clusters from current results.
- After reservation, either handover participant can propose a 30-minute pickup
  between 09:00 and 21:00 Seoul time, within the item's deadline. The other participant
  accepts. Stale forms are rejected with a conflict. Pickup notes are visible only
  to those two participants and are excluded from other users' JSON responses.
- Either participant can cancel before delivery confirmation starts; the item
  returns to `available`, and prior reservation information stays private in its
  record. After an agreed pickup, both users independently confirm actual delivery.
  One confirmation keeps it `reserved`; both change it to `completed` (`전달 완료`).
  Once either confirms, cancellation and rescheduling are disabled. Completed items
  remain visible and cannot be claimed again. Existing handover-review eligibility
  for the current receiver is preserved.

These additions extend `reviews` with optional `tags` and `handovers` with optional
pickup/history/confirmation fields and the `completed` status. Existing records need
no migration; every server should use the updated version to recognize that status.
The private backup includes these fields. No Firebase rules, credentials, existing
production records or EwhaMarket files were modified during implementation.

`demo_rooms.py --port 5052 --showcase` seeds sample reviews, four items and a pickup
proposal in memory for UI demonstration. This is disposable demo data, not live
Firebase. The feature checks use fake databases and an external-network guard.

## Fresh setup and private backups

Use Python 3.14 (verified) and run these commands from the repository root:

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r EumBang/backend/requirements.lock.txt
./.venv/bin/python EumBang/backend/demo_rooms.py --port 5052
```

If another server uses that port, choose another one. No Firebase files or mail
credentials are needed for the preview. Accounts: `demo_owner` / `demo_student`,
password `DemoRoom123!`. The preview is local and temporary.

For persistent operation, keep the ignored Firebase/server-key files in
`authentication/`, configure the Gmail sender as described above, and use a fixed
private `FLASK_SECRET_KEY`. Create an external photo folder, **copy existing photos
first**, and set `ROOM_UPLOAD_FOLDER` to its absolute path. Restart with the same
folder every time. An empty new folder cannot recover earlier missing images.

```sh
./.venv/bin/python -m flask --app EumBang/backend/app.py run --port 5052
```

For example, after setting `ROOM_UPLOAD_FOLDER` to your external photo folder:

```sh
./.venv/bin/python EumBang/backend/backup.py \
  --uploads "$ROOM_UPLOAD_FOLDER" \
  --output "$HOME/EumBangBackups/backup-$(date +%Y%m%d-%H%M%S)"
```

The output must be a **new directory outside this repository**. It contains private
`database.json`, all upload files, and a SHA-256 manifest. File permissions are private.
The tool only reads `users`, `rooms`, `reviews`, `handovers`, `inquiries`,
`visit_calendars`, `favorites`; it never changes Firebase
or includes EwhaMarket data. Temporary verification/reset codes and service keys
are excluded. Missing photos produce an incomplete manifest and exit status 2.
Pause uploads/edits while taking a backup: separate Firebase reads are not a database
transaction. Store an additional copy on another private disk, and check hashes
before any manual restore. No automatic restore or backup schedule is installed.

Validation from the repository root:

```sh
cd EumBang/backend
PYTHONDONTWRITEBYTECODE=1 ../../.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_kakao_layout.cjs
```

The acceptance test runs two separate sessions through verified signup, login,
room/photo registration, review editing, handover reservation, restart and backup.
All test writes stay in memory; its network connection guard forbids real DB access.
EwhaMarket uses its own `requirements.txt` and can run separately on port 5000.
The Flask development server is for local verification; shared hosting needs a
production server, HTTPS and a persistent disk before it is considered deployed.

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
| `/inquiries/`, `/inquiries/new?room_id=…` | 문의·방문 요청 보내기 · 받은 문의 답변 | B |
| `/rooms/mine`, `/rooms/<방 id>/edit` | 내 방 수정·사진 관리·모집 마감·재개 | B |
| `/favorites/`, `/rooms/compare` | 계정별 찜 · 2~3개 방 비교 | B |

모든 화면은 같은 로그인 세션과 공통 메뉴를 써요. 방 화면은 원본 frontend 디자인에 서버 데이터를 연결하고, 회원·계정 찾기·후기·물려주기는 A의 최신 템플릿을 써요. 원본 frontend 파일은 바꾸지 않았어요. 파일을 직접 열면 예전 정적 데모가 나와요.

## Firebase 없이 미리보기

저장소 맨 바깥 폴더에서:

```sh
python EumBang/backend/demo_rooms.py
```

`http://127.0.0.1:5052/rooms/`에 들어가서 `demo_owner` 또는 `demo_student` / 비밀번호 `DemoRoom123!`로 로그인하세요.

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
- 새 방 관리·방문 일정·찜 기능을 실제 배포 환경에서도 최종 확인
- 실제 발신 계정 설정과 수신 확인, 실행 주소의 카카오 허용 도메인 확인
- 방·후기 사진 원본을 찾고 외부 저장 폴더와 DB를 함께 백업하기 (위 도구 참고)

### 물려주기 거래와 문의함 시연

    python EumBang/backend/demo_rooms.py --port 5053 --showcase

실제 Firebase와 분리된 메모리 DB를 실행합니다. 메일은 전송하지 않으며, 종료하면
시연 데이터가 사라집니다. 테스트 세션 쿠키는 실제 사이트와 구분됩니다.

- 받는 학생: demo_student / DemoRoom123!
- 주는 학생: demo_owner / DemoRoom123!
- 물려주기 → 내가 받는 물건: 예약한 물건의 다음 단계를 확인합니다.
- 받는 학생이 ‘받을게요’ → 두 학생 중 한 명이 시간 제안 → 상대가 수락 →
  실제 전달 후 각자 확인 → 양쪽 확인 시 ‘전달 완료’가 됩니다.
- 완료 화면에도 합의 일정과 양쪽 확인 현황이 남습니다.
- 문의함에는 답변이 있는 질문, 방문 요청, 제안된 방문 시간이 준비돼 있습니다.
  받는 학생 계정에서 제안을 수락하고 결과를 확인할 수 있습니다.
- 물건 이미지는 테스트 표시가 있는 시연용 그림입니다.

## License

Open-source License: MIT License
Copyright (c) 2026 Build-up Team (Ewha Womans University)

누구나 자유롭게 사용·수정·배포할 수 있으며, 저작권 및 라이선스 표시를 유지해야 합니다.
자세한 내용은 [LICENSE](LICENSE) 파일을 참고하세요.
