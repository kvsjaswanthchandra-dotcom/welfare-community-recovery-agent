# Project Starter Guide

Welfare and Community Support Recovery Agent
(working name: Stalled Application Recovery Assistant)

## 1. Overview

A citizen applies for a welfare scheme and the application moves through several
stages. Sometimes it stops moving. This project is a prototype that looks at the
recorded facts and answers three questions:

1. Why is the application stuck?
2. Who needs to act next?
3. What should happen next?

If the reason or the owner is not recorded, the answer is "unknown" and the next step
is to investigate. The system never makes up an explanation.

## 2. Problem and solution

Applications get stuck because of wrong information, expired or mismatched documents,
duplicates, pending verification, bank delays, or delays nobody has explained. A case
worker has to open each file to find out which one it is.

| Part | Job |
|---|---|
| Python rules | Check the data, find issues, set priority, choose the next step |
| LLM | Turn those results into a readable summary or a draft message |
| Case worker | Review, edit, approve or reject the draft |

**Core rule: Python decides, the LLM explains, humans approve.**

## 3. Features

| Feature | Status |
|---|---|
| Application data model | Done |
| Field checks | Done |
| Scheme rules and issue catalogue | First version done |
| Document checks | Done |
| Duplicate check | Planned |
| Database tables | Done |
| Synthetic data (75 applications) | Done |
| Overdue and unexplained delay detection | Done |
| Control of allowed stage changes | Planned |
| Issue records and next actions | Done |
| Dashboard: overview, queue, case details, actions (read only) | Done |
| Role-based screens and login | Planned |
| LLM summaries and drafts | Planned |
| Approval workflow and audit log | Planned |

## 4. Boundaries

- AP-CLSS is fictional. All people and applications are synthetic.
- All stage limits (including the 8-day bank limit) and document validity periods are
  prototype assumptions that can be changed. They are not official government rules.
- No connection to real government, bank, treasury or messaging systems.
- The LLM API will be the only live external service.
- No OCR. The project stores details about documents, not scanned files.
- No payments, eligibility decisions, approvals or rejections of applications.
- It does not search for or recommend schemes.

## 5. Architecture

| Layer | Responsibility |
|---|---|
| Presentation | Streamlit pages for the citizen, case worker, supervisor and demo admin |
| Application logic | Validation, stages, stall monitoring, issues, actions, approval |
| AI service | Build the facts for one case, call the LLM, check its answer, use a template if it fails |
| Data | SQLite records and JSON rules |
| Governance | Role checks, audit log, LLM call log |

How one case will flow through the finished system:

```
Application -> Python checks -> Issues -> Next action
            -> LLM draft -> Output check -> Case worker approves -> Audit log
```

## 6. Technology

| Technology | Why it is used |
|---|---|
| Python | Rules are easy to read and test |
| Pydantic | Checks data types, for example that a date is really a date |
| Streamlit | Builds web pages using only Python |
| SQLite | A database in one file, with no server to set up |
| JSON | Rules can be changed without changing code |
| Gemini or OpenAI API | Writes summaries and drafts (to be chosen later) |
| Pytest | Proves that the rules work |
| Git and GitHub | Keep the history and let the team work together |

## 7. Folder structure

What exists now:

```
welfare-community-recovery-agent/
├── app.py                        Dashboard: sidebar and page switching
├── .streamlit/config.toml        Light theme, runs on this computer only
├── src/
│   ├── dashboard_data.py         Read-only queries for the dashboard
│   ├── dashboard_pages.py        The four dashboard pages
│   ├── models.py                 What an application looks like
│   ├── validation.py             Field checks
│   ├── document_checks.py        Document checks
│   ├── monitor.py                Delay checks
│   ├── issue_service.py          Saves issues and recovery actions
│   ├── database.py               Creates the 9 database tables
│   ├── generate_data.py          Writes the synthetic dataset
│   └── seed.py                   Loads the dataset and verifies it
├── data/
│   ├── processed/
│   │   └── scheme_rules.json     Stages, demo limits, required documents
│   ├── config/
│   │   ├── issue_catalog.json    Meaning, priority, owner and next action of each issue
│   │   ├── delay_reasons.json    Allowed delay reason codes
│   │   └── demo_settings.json    The demo date
│   └── synthetic/                75 made-up applications as JSON
├── tests/
│   ├── test_validation.py        Tests for the field checks
│   ├── test_database.py          Tests for the tables
│   ├── test_seed.py              Tests for the dataset, documents and delays
│   └── test_dashboard.py         Tests for the dashboard data and pages
├── docs/
│   ├── PROJECT_STARTER_GUIDE.md  This guide
│   ├── SYNTHETIC_DATASET.md      The 75 applications and how checks report them
│   ├── ER_DIAGRAM.md             Database design explained
│   └── er_diagram.mmd/.png/.svg  The diagram
├── .env.example                  Names of future LLM settings, no real keys
├── .gitignore                    Files Git must not save, including .env
├── pytest.ini                    Lets tests import from src
├── requirements.txt              Packages to install
└── README.md                     Short setup instructions
```

### How the files connect

| File | What goes in | What comes out | Used by |
|---|---|---|---|
| `src/models.py` | Details of one application | An `Application` with checked types | `validation.py` |
| `data/processed/scheme_rules.json` | Values chosen by the team | Rules for stages and documents | All checks |
| `src/validation.py` | An `Application` and the rules | A list of findings: code, field, evidence | `issue_service.py` |
| `src/document_checks.py` | Applicant name, documents, rules, date | Document findings | `issue_service.py` |
| `src/monitor.py` | Stage events, rules, date | Delay findings | `issue_service.py` |
| `data/config/issue_catalog.json` | Values chosen by the team | Priority, owner and next action for a code | `issue_service.py` |
| `src/issue_service.py` | One saved application and a date | Issue and recovery action rows | `seed.py` now, the dashboard later |
| `src/database.py` | The path of the database file | The 9 tables in `data/app.db` | `seed.py`, the tests |
| `src/seed.py` | The JSON files in `data/synthetic/` | A filled, verified database | You |
| `src/dashboard_data.py` | The database and the user's filters | Lists and counts, read from SQLite. It never runs a check. | `dashboard_pages.py` |
| `src/dashboard_pages.py` | Those lists | The Overview, Queue, Case Details and Actions pages | `app.py` |
| `app.py` | Nothing | The sidebar and the page you choose | You, in the browser |

For example, an application at `BANK_PROCESSING` with no bank reference gives:

```
code:     FLD_BANK_DETAILS_MISSING
field:    bank_reference
evidence: bank_reference is empty at stage BANK_PROCESSING.
```

The catalogue then says this is P2, the applicant must act, and what to ask for.

### Notes on the JSON files

- `max_days: null` means no limit applies to that stage. The limits and `valid_for_days`
  values are listed in [SYNTHETIC_DATASET.md](SYNTHETIC_DATASET.md). All are demo values.
- Owner `FROM_RECORD` means: use the owner recorded on the case, or `UNKNOWN` if
  there is none.
- No code reports `DUP_POSSIBLE` yet.

### Files to add later

Each file is created in the phase that needs it, so there are no empty files.

| File in `src/` | Job | Phase |
|---|---|---|
| `state_machine.py` | Allow only valid stage changes | 3 |
| `action_service.py` | Next actions and draft approval | 4 |
| `security.py` | Check what each role may do | 4 |
| `audit.py` | Record who did what and when | 4 |
| `context_builder.py` | Collect the facts for one case, without personal data | 5 |
| `llm_service.py` | Call the LLM, or use a template if it fails | 5 |
| `output_validator.py` | Check the LLM's answer against the facts | 5 |

## 8. Database and synthetic data

The tables exist in `src/database.py`. [ER_DIAGRAM.md](ER_DIAGRAM.md) explains them.

| Table | Contents |
|---|---|
| `applicants`, `users`, `applications` | Synthetic people, logins and applications |
| `documents` | Type, issue date, name on the document, status |
| `stage_events` | Every stage change with its time, owner and reason |
| `issues`, `recovery_actions` | Problems found, next steps and drafts |
| `audit_log`, `llm_calls` | What users did and what the LLM returned |

There are 75 synthetic applications, 15 for each of five use cases: expired documents,
wrong type or name mismatch, bank delays, unexplained delays and multiple issues.
[SYNTHETIC_DATASET.md](SYNTHETIC_DATASET.md) explains them.

## 9. Development phases

| Phase | Work | Finished when |
|---|---|---|
| 1. Foundation | Structure, rules files, field checks, then document checks | Tests pass for each check |
| 2. Data | SQLite tables and a few synthetic cases | Cases can be saved and read back |
| 3. Detection | Stages, overdue monitor, issue records | All the synthetic cases give the right issues |
| 4. Screens and approval | Dashboards, role checks, approval, audit log | A case worker can handle a case without AI |
| 5. AI | Facts for one case, LLM call, output check, template | A wrong LLM answer is caught |
| 6. Demo | Full run of the demo cases, fixes, presentation | The demo works from start to end |

The AI comes after the rules because it can only explain results that already exist.

## 10. Install, run and test

Run these in PowerShell from the project folder. You need Python 3.10 or newer.

1. Create the virtual environment, only if there is no `venv` folder:

   ```powershell
   python -m venv venv
   ```

2. Install the packages:

   ```powershell
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Load the demo data, then start the dashboard and open http://localhost:8501:

   ```powershell
   .\venv\Scripts\python.exe -m src.seed
   ```

   ```powershell
   .\venv\Scripts\python.exe -m streamlit run app.py
   ```

4. Run the tests:

   ```powershell
   .\venv\Scripts\python.exe -m pytest
   ```

No API key is needed yet. When the LLM is added, copy `.env.example` to `.env` and put
the key there. Never put a key in the code or in `.env.example`.
