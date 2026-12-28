# Security

This page describes how the app protects accounts, applications and documents, what changed in
**security phase 1**, and the reviewed (not yet built) items. All data in this project is synthetic.

## 1. Run modes

| Setting | `WELFARE_APP_MODE` (environment variable, or `.streamlit/secrets.toml`; the environment wins) |
|---|---|
| `demo` | Local development and reviews. Demo logins are created in a separate demo database (`data/demo/app.db`) at start-up; their passwords are not published (secrets or a per-installation random key, `src/demo_secrets.py`), the sign-in pages show the Quick Access sample-account cards (they fill the login only; the password is looked up on the server at sign-in and never sent to the browser), and the "fill with sample data" helpers are on. |
| anything else, or missing | **Production (the default).** No demo login is created, the picker is hidden, sample helpers are off, and any login flagged `is_demo` is refused at sign-in and its existing sessions stop working. |

The default is production on purpose: a server that nobody configured must never offer the published
passwords. In production, staff logins are created on the server:

```bash
python -m src.accounts list                                   # staff users and their login state
python -m src.accounts create-staff-login --user-id 3 --login name@department.example   # asks for the password twice
python -m src.accounts disable-demo-logins --yes              # switch off every demo login and end its sessions
```

Staff passwords need 12+ characters with a letter and a number. Each command backs up the database to `data/backups/` first and writes to `audit_log`.
Nothing is deleted. Citizens still register themselves.

## 2. Accounts, passwords and sessions (existing, unchanged)

- Passwords: `hashlib.scrypt` (N=2^14, r=8, p=1), 16-byte random salt, constant-time comparison.
- Sessions: a random 256-bit token; only its SHA-256 is stored (`user_sessions`). 8-hour lifetime,
  revoked on sign-out, on account switch-off and on password reset. The role is read from the
  database on every page run, never from the browser.
- Cookie: `welfare_session`, `SameSite=Strict`, `Secure` over HTTPS. It cannot be `HttpOnly`
  because Streamlit can only set cookies from JavaScript (see section 8).

### Phase 1 additions

- **One message for every failed sign-in**: wrong password, unknown login, wrong role, switched-off
  account, locked account, demo account in production and throttled client all show the same text,
  so the screen never reveals whether an account exists or is locked. A locked or throttled attempt
  still runs a password hash so its timing matches.
- **Per-client throttle** (`src/rate_limit.py`): 10 failed sign-ins from one client (IP address, or
  browser session if there is none) within 15 minutes pause sign-in from that client for the rest of
  the window. This is on top of the existing 5-failures, 15-minute account lockout.
  Behind a reverse proxy, set `WELFARE_TRUSTED_PROXY=1` (only if the proxy sets `X-Forwarded-For`),
  otherwise all users share the proxy's address and count as one client.
- **Audit**: `SIGN_IN_FAILED` (with the reason, never the typed login or password), `ACCOUNT_LOCKED`,
  `SIGN_IN_THROTTLED`, `SIGNED_OUT`, `SIGNED_OUT_EVERYWHERE`.
- **Sign out of all devices**: a button for every role ends all open sessions of that account.

## 3. Who may see what (src/authz.py)

| | Citizen | Case Worker | Supervisor |
|---|---|---|---|
| Own profile, drafts, applications, files | yes | — | — |
| Queue / masked summary of an **unassigned** application | — | yes (masked) | yes |
| Full case file, submitted form, notes, history | — | **assigned only** | all |
| Original documents (view, download, OCR, AI) | own | **assigned only** | all submitted |
| A citizen's unsubmitted draft files | own | never | never |
| Claim a case | — | unassigned only | — |
| Assign cases, decide recommendations, system status | — | — | yes |

- The masked summary is the same set of facts as the queue: application ID, scheme, stage, open
  issue count and priority, masked applicant name, whether it is a new submission, and the number of
  files. No contact details, profile, submitted form, document names, extracted text or documents.
- Checks run in the service functions, before any data is read. Pages and menus are only a
  convenience. Every refusal raises `AccessDenied` and writes `ACCESS_DENIED` to the audit log.
- Document access is checked **before the file is opened** (`authz.require_document`, used by
  `upload_service.read_file_for_staff`, document reviews, the citizen-check view and OCR analysis).

## 4. Documents

| Control | State |
|---|---|
| Accepted types | PDF, JPG, PNG (from `data/config/schemes.json`); executables, web pages and scripts always refused |
| Size | **5 MB**, unchanged (config and `.streamlit/config.toml`) |
| Content checks | Signature must match the extension; renamed programs/archives/web pages detected; markup scan; PDFs: parse, not encrypted, ≤ 30 pages, no JavaScript/launch/embedded files/XFA/auto actions; images: decode, ≤ 40 MP. Unchanged. |
| Names | Random 32-hex-character name; the citizen's file name is only a sanitised label |
| Location | `data/uploads/<citizen id>/` or `WELFARE_UPLOAD_DIR`. Not served by Streamlit (static serving is off). |
| Path checks | Phase 1: citizen ID and stored name must match strict patterns, and the resolved path must stay inside the upload folder |
| Permissions | Phase 1: new folders 0700, new files 0600 (POSIX). Existing files keep their current mode. |
| Integrity | Phase 1: the SHA-256 recorded at upload is checked on every read. A mismatch is refused, logged as `DOCUMENT_INTEGRITY_FAILED`, and the message never names a path. |
| Access audit | Phase 1: `DOCUMENT_VIEWED`, `DOCUMENT_DOWNLOADED`, `DOCUMENT_READ_FOR_ANALYSIS` (staff), `CASE_FILE_OPENED`, `ACCESS_DENIED`. Views and refusals are recorded once per user and item per 10 minutes (Streamlit reruns pages on every click); every download is recorded. Citizens opening their own files are not logged. |

### Encryption at rest: review (not built)

Options, in order of preference for this project:

1. **Encrypted volume** (cloud disk encryption, LUKS, BitLocker) for both `app.db` and the upload
   folder. No code change, covers the database too, keys managed by the platform. Recommended.
2. **Application-level file encryption** (AES-GCM / Fernet via the `cryptography` package) with a
   key from the secret store. Protects uploads even from someone who copies the folder, but not the
   database, adds key rotation work, and needs a per-file marker so existing plain files stay readable.
3. SQLCipher for the database: needs a different SQLite build; not recommended for this prototype.

Also recommended for production: set `WELFARE_UPLOAD_DIR` and `WELFARE_DB_PATH` to a private,
persistent volume **outside** the code folder, and keep encrypted off-host backups.

## 5. Safe error messages

Unexpected database errors show "Something went wrong … (reference ABC123)". The real error goes
only to the server log under that reference. Setup hints (`python -m src.seed`, `src.migrate`) are
shown in demo mode only. Messages never include SQL, table names, file paths or stored file names.

## 6. Idle timeout: review (not built)

- Today: 8-hour absolute session lifetime; no idle timeout.
- Recommendation: 30-minute idle timeout for staff, 60 minutes for citizens, keeping the 8-hour cap.
- Needs one additive migration: `user_sessions.last_seen_at` (nullable), updated at most once a
  minute per session, and a check in `auth.session_user_id`/`session_identity`. Existing sessions
  keep working (a missing value counts as "seen at creation"). Run through `python -m src.migrate
  --apply`, which backs up and fingerprints every row first.
- Not done in phase 1 so that phase 1 needs **no database migration**.

## 7. Future API and JWT design (phase 2, not built)

There is no REST API today; Streamlit pages call the service layer directly. If a mobile app or
partner system needs one, it is added as follows, reusing the same accounts and sessions:

- **FastAPI** in its own process behind the same HTTPS proxy; routers only validate input (Pydantic),
  resolve the caller, and call the existing service functions, which already enforce `src/authz.py`.
- **One authentication system**: `auth.sign_in` checks the password and creates a `user_sessions` row
  for API clients too. The JWT is bound to that row, so sign-out, sign-out-everywhere, account
  switch-off and password reset end API access immediately.
- **Access token**: JWT, **HS256** (algorithm pinned on decode), 10–15 minutes. Claims: `iss`
  (`welfare-recovery-api`), `aud` (`welfare-recovery-clients`), `sub` (user id), `sid` (public session
  id), `jti` (UUID4), `iat`, `nbf`, `exp`; header `kid`. The role is always read from the database.
- **Refresh token**: random, only its hash stored, rotated on every use. Reusing an old refresh token
  ends the whole token family and the session and is audited.
- **Secrets**: `JWT_SIGNING_KEYS` (`{kid: base64 key}`, ≥ 32 random bytes each) and
  `JWT_ACTIVE_KID` from the secret store or environment; the API refuses to start without them.
- **Protections**: HTTPS and HSTS, CORS allow-list, rate limits on `/auth/*`, a 5 MB upload limit,
  safe error bodies with a reference, documents served with `Content-Disposition: attachment`,
  `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
- **Migrations (then)**: `user_sessions` public `session_id`/`channel` columns, a `refresh_tokens`
  table. **Dependencies (then)**: PyJWT, FastAPI, uvicorn, python-multipart, httpx (tests).

## 8. Known limits and remaining risks

- The session cookie is readable by page JavaScript (Streamlit limitation). Output is HTML-escaped;
  a reverse proxy should also add a Content-Security-Policy.
- The sign-in throttle is in memory: it resets on restart and is per process.
- The account lockout can be triggered on purpose against a known login (15 minutes).
- Document images go to the configured AI provider when a case worker asks for an AI reading. Use
  Ollama (local) where documents must not leave the server.
- Supervisors can read every submitted application and document by design; their reads are logged.
- Streamlit Community Cloud has no persistent disk: SQLite data and uploads are lost on restart.

## 9. Deployment checklist

1. Leave `WELFARE_APP_MODE` unset (or `production`). Never `demo` on a shared server.
2. Existing demo database? Run `python -m src.accounts disable-demo-logins --yes`.
3. Create staff logins with `python -m src.accounts create-staff-login`.
4. HTTPS only, behind a proxy that sets HSTS and a Content-Security-Policy, `X-Forwarded-For`, and
   `WELFARE_TRUSTED_PROXY=1` on the app.
5. Database and uploads on a private, persistent, encrypted volume outside the code folder.
6. Secrets (AI keys, later JWT keys) only in the platform secret store or `.streamlit/secrets.toml`.
7. Keep encrypted, off-host backups; test a restore.
