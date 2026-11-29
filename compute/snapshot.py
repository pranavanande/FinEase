"""
Saved screener data ("snapshots") for the study companies.

A snapshot stores the RAW screener response (the parts of the company page that FinEase
reads, plus every '+' breakdown), not FinEase's processed numbers. The normal parser runs
on it every time, so a fix to the parser also applies to saved companies.

Files: data/snapshots/<SYMBOL>.json
Build or refresh them on a computer that can reach screener.in:
    python scripts/build_snapshots.py            # all study companies
    python scripts/build_snapshots.py INFY TCS   # just these
"""
import json, os, re, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_DIR = os.path.join(BASE, "data", "snapshots")


def _path(symbol):
    return os.path.join(SNAP_DIR, f"{symbol.upper()}.json")


def trim_html(html):
    """Keep only what the parser reads: company id, name, top ratios and the three tables."""
    parts = []
    m = re.search(r'<[^>]*data-company-id="\d+"[^>]*>', html)
    if m: parts.append(m.group(0) + "</div>")
    m = re.search(r'<h1[^>]*>.*?</h1>', html, re.DOTALL)
    if m: parts.append(m.group(0))
    m = re.search(r'<ul[^>]*id="top-ratios".*?</ul>', html, re.DOTALL)
    if m: parts.append(m.group(0))
    for sec in ("profit-loss", "balance-sheet", "cash-flow"):
        i = html.find(f'id="{sec}"')
        if i == -1: continue
        t0 = html.find("<table", i); t1 = html.find("</table>", t0)
        if t0 != -1 and t1 != -1:
            parts.append(f'<section id="{sec}">' + html[t0:t1 + 8] + "</section>")
    return "\n".join(parts)


def save(symbol, raw, sector=None):
    os.makedirs(SNAP_DIR, exist_ok=True)
    snap = {"symbol": symbol.upper(), "sector": sector,
            "fetched_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "view": raw.get("view"), "url": raw.get("url"),
            "html": trim_html(raw["html"]), "schedules": raw["schedules"]}
    with open(_path(symbol), "w") as f:
        json.dump(snap, f, ensure_ascii=False)
    return _path(symbol)


def load(symbol):
    """The saved raw data, in the same shape as screener_fetch.fetch_screener_raw(), or None."""
    p = _path(symbol)
    if not os.path.exists(p): return None
    with open(p) as f:
        snap = json.load(f)
    return {"html": snap["html"], "view": snap.get("view"), "url": snap.get("url"),
            "schedules": snap["schedules"], "fetched_at": snap.get("fetched_at")}


def available():
    if not os.path.isdir(SNAP_DIR): return []
    return sorted(f[:-5] for f in os.listdir(SNAP_DIR) if f.endswith(".json"))
