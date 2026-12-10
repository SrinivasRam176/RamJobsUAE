# UAE Job Agent — local MVP

No GitHub or paid API required. Python 3.11–3.13 recommended. Extract this ZIP first.

## Windows (PowerShell)
```
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```
## macOS / Linux
```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```
Open the local URL printed by Streamlit (usually http://localhost:8501). Stop with Ctrl+C.

## First test
1. Paste your CV and target role in the sidebar (or upload PDF/DOCX/TXT).
2. Add a real UAE vacancy manually using its original URL, title, location and description.
3. Review the keyword overlap, open the original application and submit manually if suitable.
4. Mark Applied only after receiving confirmation. Export your tracker if desired.
5. For automated discovery, locate a public company board URL such as `https://boards.greenhouse.io/COMPANY` or `https://jobs.lever.co/COMPANY` and enter COMPANY as board slug. The app uses public listing APIs; not all employers have such a board or UAE vacancies. Disable UAE filter to diagnose empty results. No live board has been verified during packaging.

## Scope and privacy
This is a working-source MVP, not a production auto-apply service. It fetches public Greenhouse/Lever listings on demand, imports manually supplied jobs, deduplicates by exact URL, ranks by simple keyword overlap, and tracks manually confirmed applications. No AI CV generation, browser autofill, submission bots, scheduled runs or LinkedIn/Bayt integration yet. It does not prove application success. Scores are heuristics, not probabilities. CV text stays in session memory; job records and notes are stored in `~/.uae-job-agent/jobs.db`. Do not put confidential data in GitHub. Local hosting is intended; do not expose the dashboard publicly without authentication. No external CV transmission is implemented.

## Tests
`python -m unittest test_engine.py` (stdlib only). Tests mock public API results, not live connectivity. Dependencies must be installed for UI launch.
