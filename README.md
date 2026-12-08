# welfare-community-recovery-agent
Proof-of-Concept AI recovery agent for welfare application lifecycle management.

The working name is **Stalled Application Recovery Assistant** (TechBharat AI CoE
Cohort 2, Problem C2-14). It is being built to show why a submitted application is
stuck, who needs to act next, and what the next step should be.

AP-CLSS is a fictional scheme and all data is synthetic.

**Status:** the starter page, the first field checks and the empty database tables
work. The synthetic data, dashboards and AI are not built yet.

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

## Run the app

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py
```

It opens at http://localhost:8501. If Streamlit asks for an email the first time,
press Enter to skip. Press Ctrl+C in the terminal to stop the app.

## Run the tests

```powershell
.\venv\Scripts\python.exe -m pytest
```

## Learn more

[docs/PROJECT_STARTER_GUIDE.md](docs/PROJECT_STARTER_GUIDE.md) explains the problem,
the architecture, each file and the development phases.
