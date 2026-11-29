"""
Saved Gemini write-ups for the study companies (data/narratives/<SYMBOL>.json).

Every tester then reads exactly the same, number-checked text, and the shared link does not
depend on Gemini being available. A saved write-up is tied to the snapshot it was written
from: if that company's screener data is re-fetched, the old write-up is ignored.

Build them on your Mac (needs GEMINI_API_KEY):
    python scripts/build_narratives.py            # all study companies
    python scripts/build_narratives.py INFY TCS   # only these
"""
import json, os, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NARR_DIR = os.path.join(BASE, "data", "narratives")


def _path(symbol):
    return os.path.join(NARR_DIR, f"{symbol.upper()}.json")


def _read(symbol):
    p = _path(symbol)
    if not os.path.exists(p): return {}
    with open(p) as f:
        return json.load(f)


def get(symbol, key, snapshot_date):
    """The saved result for key ('analysis' or 'bench:<Sector>'), or None if absent or written
    from a different snapshot."""
    if not snapshot_date: return None
    item = _read(symbol).get(key)
    if not item or item.get("snapshot_date") != snapshot_date: return None
    return {"text": item["text"], "grounding": item["grounding"], "error": None,
            "saved": True, "generated_at": item.get("generated_at"), "model": item.get("model")}


def save(symbol, key, result, snapshot_date, model):
    os.makedirs(NARR_DIR, exist_ok=True)
    data = _read(symbol)
    data[key] = {"text": result["text"], "grounding": result["grounding"], "snapshot_date": snapshot_date,
                 "model": model, "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
    with open(_path(symbol), "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
