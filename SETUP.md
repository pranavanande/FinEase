# FinEase — setup

FinEase computes financial ratios for Indian listed companies in Python from screener.in data,
and uses Gemini only to explain them in plain language. Every number Gemini writes is checked
against the computed data.

## Pipeline

```
symbol / CSV
   │
   ▼
Router (compute/router.py) ──► Fetcher (compute/screener_fetch.py)
                                 saved study data: data/snapshots/   live: screener.in (+ '+' breakdowns)
                                 fallback: Yahoo Finance
   │
   ▼
Ratio engine (financial_engine.py) ── profitability, DuPont, leverage, working-capital days, cash flow
Smart analysis (smart_analysis.py) ── scorecard, profit bridge, findings, contradictions
Sector benchmark (benchmark.py) ───── verdicts decided in Python
   │
   ├──► Excel model (finease_excel.py): statements linked to screener data, ratios, forecast, DCF
   └──► Narration (narration.py): Gemini writes the ratio analysis and sector commentary;
        grounding.py checks every number; a draft with unmatched numbers is rewritten once
```

## Run on your Mac

    conda create -n finease python=3.12 -y      # first time only
    conda activate finease
    cd ~/Desktop/EMPIRICAL/finease-final
    pip install -r requirements.txt
    export GEMINI_API_KEY=your_key
    uvicorn server:app --reload --port 8000     # web app: http://localhost:8000

The older chat interface still works: `chainlit run app.py -w`.

## Study companies

The 15 study companies are listed in `compute/study.py`. Their screener data is saved in
`data/snapshots/`, so every tester sees the same numbers. To refresh it:

    python scripts/build_snapshots.py

Optional: save the Gemini write-ups for them as well (`python scripts/build_narratives.py`).

## Tests

    python -m pytest tests -q

## Deploy (Render)

Push to GitHub; Render starts `uvicorn server:app` (see Procfile). Set `GEMINI_API_KEY` in
Render's Environment settings. Optional: `GEMINI_FALLBACK_MODEL`, `FINEASE_LIVE=1` (ignore saved data).
