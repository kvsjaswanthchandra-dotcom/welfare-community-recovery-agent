# Demo credentials (development only)

Everything here is fictional. These accounts exist only for demonstrations. Change or remove them before any real use.
Passwords are never stored in the database: only salted scrypt hashes are. The shared demo passwords below are published on purpose.

The app has exactly **three roles**: Citizen, Case Worker, Supervisor.

> **Demo mode only.** These accounts are created, offered as Quick Access cards and accepted at sign-in only when the
> server runs with `WELFARE_APP_MODE=demo`. With the setting missing or set to anything else (production, the
> default) no demo login is created, the Quick Access cards are hidden, and existing demo logins are refused.
> See [SECURITY.md](SECURITY.md).

| Role | Login | Password |
|---|---|---|
| Citizen | `9000000001` (also `9000000016`, `…031`, `…046`, `…061`) | `DemoCitizen#2026` |
| Case Worker | `caseworker1@welfare.demo` | `DemoStaff#2026` |
| Supervisor | `supervisor1@welfare.demo` | `DemoStaff#2026` |

## Quick Access cards

Each sign-in page shows a **Quick access** panel, labelled *Sample accounts* and *Simulated data*, with one card per
role. **Select** fills the login box (and opens that role's sign-in page if needed). It never signs you in:
press **Sign in** yourself. The citizen page also lists the other sample citizens.

- The password is **never** put into the form or sent to the browser. When you press Sign in with the chosen login
  still in the box and the password box empty, the server looks up the published password and checks it through the
  normal sign-in, so the role check, rate limit, lockout and audit entries all apply.
- It is only looked up while the account is flagged as a demo account and still uses the published password.
  If you change the login, your own typed password is used instead.
- Typing a login and password by hand works as before.
- Citizens can also register their own account (those are never offered as sample accounts).

## Notes

- `caseworker2@welfare.demo` also exists (some demo cases are assigned to that worker) but has no Quick Access card.
- The former Demo Admin role is **retired from the app**: there is no entry card, login or Quick Access card for it. Its old account row is kept in the database so history is not lost. Read-only system status (system overview, health, AI/OCR status, scheme configuration) is now in the **Supervisor** menu.
- Five wrong passwords lock an account for 15 minutes. A password for one role does not work for another role.
