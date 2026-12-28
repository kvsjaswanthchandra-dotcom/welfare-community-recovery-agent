# welfare-community-recovery-agent
Proof-of-Concept AI recovery agent for welfare application lifecycle management.

The working name is **Stalled Application Recovery Assistant** (TechBharat AI CoE
Cohort 2, Problem C2-14). It is being built to show why a submitted application is
stuck, who needs to act next, and what the next step should be.

AP-CLSS is a fictional scheme and all data is synthetic.

**Status:** one Streamlit app with three roles (Citizen, Case Worker, Supervisor) and a blue glass interface.
Citizens register, build a profile, explore schemes, check eligibility, apply with documents,
track progress and reply to corrections. Case workers claim cases, run OCR and rule checks on
documents, compare with earlier cases, send verified correction messages and recommend outcomes.
Supervisors decide (and can see read-only system status), and every step is audit-logged. AI (Claude) is optional and only suggests.
No AI output approves or rejects anything.

All time limits and validity periods are prototype assumptions, not official rules.

## Set up (Windows PowerShell)

You need Python 3.10 or newer. Run these from the project folder.

Create the virtual environment (skip this if a `venv` folder already exists):

```powershell
python -m venv venv
```

Install the packages:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Create the database

```powershell
.\venv\Scripts\python.exe -m src.database
```

This creates `data/app.db`. Running it again does not remove data.

## Load the synthetic applications

```powershell
.\venv\Scripts\python.exe -m src.seed
```

This creates the database if needed, adds the 75 applications and runs the checks.
See [docs/SYNTHETIC_DATASET.md](docs/SYNTHETIC_DATASET.md).

## Run the app

The app starts in **production mode** unless told otherwise: no demo accounts, no Quick Access sample-account cards.
For local development and reviews, switch on demo mode first (in the same PowerShell window):

```powershell
$env:WELFARE_APP_MODE = "demo"
.\venv\Scripts\python.exe -m streamlit run app.py
```

Set `WELFARE_APP_MODE` **before** creating the database with `src.database`/`src.seed` too, or the demo
logins are not created. In production, create staff logins with `python -m src.accounts` (see
[docs/SECURITY.md](docs/SECURITY.md)). Never use demo mode on a shared or public server.

It opens at http://localhost:8501. If Streamlit asks for an email the first time,
press Enter to skip. Press Ctrl+C in the terminal to stop the app.

The dashboard reads `data/app.db`, so run `python -m src.seed` first. If the file is
missing the page says so. Names are shortened and mobile numbers are masked on screen.

## Demo accounts (development only, demo mode)

The app has **three roles**: Citizen, Case Worker and Supervisor. On each sign-in page, pick an account
in the **Quick access** panel, press **Select** (the login is filled in, the password stays on the server), then
press **Sign in**. Full details and rules: [docs/DEMO_CREDENTIALS.md](docs/DEMO_CREDENTIALS.md).

| Role | Login |
|---|---|
| Citizen | `9000000001` (also `…016`, `…031`, `…046`, `…061`) |
| Case Worker | `caseworker1@welfare.demo` |
| Supervisor | `supervisor1@welfare.demo` |

Demo passwords are not published. Each installation gets its own random demo passwords (or the values of the
`DEMO_CITIZEN_PASSWORD` / `DEMO_STAFF_PASSWORD` secrets, if set). Use **Quick Access**: the password is looked
up on the server and checked through the normal sign-in, so nobody needs to know it.
Demo mode keeps its own database and uploads in `data/demo/` and never opens a production database.

Seeding (safe to repeat; it only adds what is missing and never deletes or duplicates data):

```powershell
.\venv\Scripts\python.exe -m src.seed
```

If the database already holds data and new tables are pending, run
`.\venv\Scripts\python.exe -m src.migrate --apply` first (it backs up and compares every row).

## AI (optional: Gemini, Anthropic or local Ollama)

Without a key the app works fully and AI buttons say "AI not connected". To switch AI on (details in
[docs/AI_SETUP.md](docs/AI_SETUP.md)):

1. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` (git-ignored) and set `AI_PROVIDER = "gemini"` and
   `GEMINI_API_KEY`, **or** set the same names as environment variables. Anthropic (`ANTHROPIC_API_KEY`) and a local
   Ollama model are also supported. An environment variable overrides the secrets file.
2. Check the connection with one small real call: `.\venv\Scripts\python.exe -m src.ai_check` (the key is never printed).
3. Restart the app and open **Supervisor → AI and OCR Status**. It shows Connected/Not connected, the provider, the model and every recorded AI call.

What AI does (it only suggests; a person decides, and Python rules, OCR and AI results are always shown separately):
Citizen: explains eligibility, document problems and the next step. Case Worker: reads a document, reviews OCR text for
inconsistencies, summarises the case and investigation, compares resolved cases, drafts corrections, recommendations and
escalations. Supervisor: briefs on a recommendation and reviews supporting/conflicting evidence, risks and checks still needed.
AI never approves, rejects, or changes an application.

## Run the tests



```powershell
.\venv\Scripts\python.exe -m pytest
```

## Citizen portal

See [docs/CITIZEN_PORTAL.md](docs/CITIZEN_PORTAL.md) (pages, rules, connecting Claude with `ANTHROPIC_API_KEY`, limitations) and [docs/CITIZEN_AUTH.md](docs/CITIZEN_AUTH.md) (sign-in and demo accounts).

## Security

[docs/SECURITY.md](docs/SECURITY.md) describes the run modes, who can see what, document storage, audit
logging, the staff account command and the planned API/JWT design.

## Learn more

[docs/PROJECT_STARTER_GUIDE.md](docs/PROJECT_STARTER_GUIDE.md) explains the problem,
the architecture, each file and the development phases.
