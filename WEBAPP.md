# FinEase web app

The web app replaces the Chainlit chat. It uses the same engine in `compute/`.

## Run on your Mac

    conda activate finease
    cd ~/Desktop/EMPIRICAL/finease-final
    pip install -r requirements.txt
    export GEMINI_API_KEY=your_key
    uvicorn server:app --reload --port 8000

Open http://localhost:8000 (landing page) or http://localhost:8000/app (the app).

## Pages

- `/` landing page
- `/app#/dashboard` recent analyses (stored in your browser)
- `/app#/analyse` analyse a symbol or upload a CSV
- `/app#/report/INFY?sector=IT Services` full report for one company
- `/app#/peers?symbols=TCS,INFY,WIPRO` side-by-side ratios

## API (used by the pages; docs at /api/docs)

- `GET /api/report/{symbol}?sector=` ratios, scorecard, bridge, findings, benchmark
- `GET /api/narrative/{symbol}` Gemini ratio analysis with number check (cached)
- `GET /api/benchmark-narrative/{symbol}?sector=` Gemini sector commentary
- `GET /api/excel/{symbol}` the Excel model
- `GET /api/peers?symbols=A,B,C` latest-year ratios for 2-4 companies
- `POST /api/upload` CSV upload

## Render

The Procfile now starts the web app:

    web: uvicorn server:app --host 0.0.0.0 --port $PORT

Set GEMINI_API_KEY in Render's Environment settings.

## The old chat UI

Still available: `chainlit run app.py -w`. A full copy of the Chainlit version is in
`../finease-chainlit-backup-29nov`.
