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

## 이음방: connected room pages (B)

Open the Flask app at `/rooms/` (list, filters, pagination, real room map),
`/rooms/register` (multipart registration with photo previews), or
`/rooms/<room_id>` (photo gallery, room details, links to A's reviews/handovers).
Use A's `/signup` and `/login`; these pages share the server session.
The original `EumBang/frontend/` files are preserved as design references.
Opening those HTML files directly still opens the old static demo, not the connected app.
The room UI reuses `frontend/ieumbang/common.css` and `frontend/files/style.css`.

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
are separate follow-ups if included in the agreed scope. A's login/review/handover
design integration remains with A.
