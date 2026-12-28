# Citizen accounts and sign-in (Stage 2)

All people and data are fictional. This is a student demonstration, not a production login system.

## Development-only demo credentials

The five demo citizens that already existed can sign in with their **mobile number** and one shared development password.

| Citizen ID | Name | Mobile (login) |
|---|---|---|
| CIT001 | Aaravi Demoraju | 9000000001 |
| CIT016 | Aaravi Samplekar | 9000000016 |
| CIT031 | Aaravi Testappa | 9000000031 |
| CIT046 | Aaravi Mockreddy | 9000000046 |
| CIT061 | Aaravi Fictala | 9000000061 |

Their password is not published: it comes from `src/demo_secrets.py` (a secret or a per-installation random key)
and is used only through Quick Access. It is stored only as a salted scrypt hash and is never shown in the app. Change or remove these accounts before any real use.

Created by `python -m src.migrate --apply` and by `python -m src.seed`. Both only add missing accounts. A real registration is never overwritten.

## How it works

- Sign up: full name, email or 10-digit mobile, password (8+ characters, a letter and a number). A citizen ID (CIT076, CIT077, ...) is generated.
- Passwords: scrypt with a random salt per password. Never stored or logged in plaintext.
- Five wrong passwords lock an account for 15 minutes. Wrong and unknown logins give the same message.
- Sessions: a random token is kept in the browser session and in a `welfare_session` cookie. The database stores only its hash. Sessions expire after 8 hours, and Sign out revokes them and expires the cookie. Refreshing the page restores the same server-side session. Every page asks the database who the citizen is on each run; the cookie never carries a role.

## Session persistence

The cookie holds only the random token, written by `src/session_cookie.py`. On load, `app.py` validates that token against `user_sessions` and reads the role from the `users` table before opening a portal. An expired, revoked, or forged token is rejected and the cookie is removed.

The cookie is not `HttpOnly` because Streamlit can only read cookies, not set them, so a small component writes it in JavaScript. It is `SameSite=Lax` and scoped to `path=/`; add `Secure` before serving over HTTPS.

## Database safety

`python -m src.migrate --backup | --dry-run | --apply` backs up, migrates a copy, compares every original row (counts and SHA-256), and only then migrates the real file. Migrations only add tables. `python -m src.seed --reset` is refused while real citizen registrations exist.
