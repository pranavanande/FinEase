# FinEase — Complete Setup Guide

## Architecture: 7 Agents

```
User Input
    │
    ▼
┌──────────────────────────┐
│ Agent 1: ORCHESTRATOR     │  Python — routes tasks
│ (app.py detect_intent)    │
└───────────┬──────────────┘
            │
  ┌─────────┼──────────┬───────────┐
  ▼         ▼          ▼           ▼
Agent 2   Agent 3    Agent 4    Agent 5
Yahoo     CSV        Ratio      Modelling
Finance   Parser     Engine     Engine
Fetcher              20+ ratios DCF, DuPont
(Python)  (Python)   YoY growth Altman Z
                     (Python)   (Python)
  │         │          │           │
  └─────────┴─────┬────┴───────────┘
                  │
          ┌───────┼────────┐
          ▼       ▼        ▼
       Agent 6  Agent 7
       Gemini   Excel
       LLM      Builder
       Insights Live formulas
       Benchmark .xlsx download
       (API)    (Python+openpyxl)
```

## Setup (5 minutes)

### Step 1: Create environment
conda create -n finease python=3.12 -y
conda activate finease

### Step 2: Install dependencies
pip install -r requirements.txt

### Step 3: Get Gemini API key (free)
Go to: https://aistudio.google.com/apikey
Create key, copy it.

### Step 4: Run
export GEMINI_API_KEY="your-key"
chainlit run app.py -w

### Step 5: Open http://localhost:8000

## Commands

| Command | What it does |
|---|---|
| `Analyse HINDUNILVR` | Full analysis: fetch, ratios, models, insights, Excel |
| `Analyse TCS sector IT` | + sector benchmarking |
| `Analyse Titan` | Auto-detects from Yahoo Finance |
| `Download Excel for INFY` | Just the Excel file with live formulas |
| Upload CSV + "Analyse this" | Parses CSV, computes, generates insights |
| `Compare against pharma` | Benchmarks last analysed company |
| `Value this at price 2500` | DCF with market price comparison |

## Using Claude Code

Claude Code is for BUILDING this project, not running it.
Your workflow:
1. Open Claude Code in the finease-final folder
2. Ask Claude Code to add features, fix bugs, improve prompts
3. Run `chainlit run app.py -w` to test
4. Your batchmates use the Chainlit web UI at localhost:8000

To install Claude Code:
npm install -g @anthropic-ai/claude-code
cd ~/Desktop/EMPIRICAL/finease-final
claude
