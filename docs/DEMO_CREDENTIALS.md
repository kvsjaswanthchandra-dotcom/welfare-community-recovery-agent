# Demo credentials (development only)

Everything here is fictional. These accounts exist only for demonstrations. Change or remove them before any real use.
Passwords are never stored in the database: only salted scrypt hashes are. The shared demo passwords below are published on purpose.

The app has exactly **three roles**: Citizen, Case Worker, Supervisor.

> **Demo mode only.** These accounts are created, listed in the picker and accepted at sign-in only when the
> server runs with `WELFARE_APP_MODE=demo`. With the setting missing or set to anything else (production, the
> default) no demo login is created, the picker is hidden, and existing demo logins are refused.
> See [SECURITY.md](SECURITY.md).

| Role | Login | Password |
|---|---|---|
| Citizen | `9000000001` (also `9000000016`, `…031`, `…046`, `…061`) | `DemoCitizen#2026` |
| Case Worker | `caseworker1@welfare.demo` | `DemoStaff#2026` |
| Supervisor | `supervisor1@welfare.demo` | `DemoStaff#2026` |

## Use the picker

Each sign-in page has a **Demo account (development only)** dropdown. Choose an account and the login and password are filled in; press **Sign in**.
The password is only filled while the account is flagged as a demo account and still uses the published password.
Citizens can also register their own account (those are never listed in the picker).

## Notes

- `caseworker2@welfare.demo` also exists (some demo cases are assigned to that worker) but is not in the picker.
- The former Demo Admin role is **retired from the app**: there is no entry card, login or picker option for it. Its old account row is kept in the database so history is not lost. Read-only system status (system overview, health, AI/OCR status, scheme configuration) is now in the **Supervisor** menu.
- Five wrong passwords lock an account for 15 minutes. A password for one role does not work for another role.
