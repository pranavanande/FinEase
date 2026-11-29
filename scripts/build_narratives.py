"""
Write and save the Gemini ratio analysis and sector commentary for the study companies.
Run from the project folder after build_snapshots.py, with GEMINI_API_KEY set:

    python scripts/build_narratives.py              # all study companies (skips ones already saved)
    python scripts/build_narratives.py INFY TCS     # only these
    python scripts/build_narratives.py --force      # rewrite even if saved

A write-up is saved only if every number in it matches the computed data.
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import logging; logging.basicConfig(level=logging.WARNING)

from compute.screener_fetch import fetch_and_structure
from compute.financial_engine import run_full_computation
from compute.smart_analysis import run_smart_analysis
from compute.benchmark import run_benchmark
from compute.study import STUDY_COMPANIES
from compute import narration, saved_narratives


PAUSE = 12          # seconds between Gemini calls, to stay under per-minute limits
QUOTA_WAIT = 65     # after a 429, wait this long (per-minute limits reset within a minute)


class QuotaExhausted(Exception):
    pass


def one(sym, sector, force):
    d = fetch_and_structure(sym, 5)
    snap = d.get("snapshot_date")
    if not snap:
        print(f"  no saved screener data for {sym}: run build_snapshots.py first"); return False
    c = run_full_computation(d); s = run_smart_analysis(d, c)
    jobs = [("analysis", narration.ANALYSIS_PROMPT, narration.build_context(d, c, s))]
    if sector:
        b = run_benchmark(c, sector)
        ctx = narration.benchmark_context(d, c, b)
        if ctx: jobs.append((f"bench:{sector}", narration.BENCHMARK_PROMPT, ctx))
    ok = True
    for key, prompt, ctx in jobs:
        if not force and saved_narratives.get(sym, key, snap):
            print(f"  {key}: already saved"); continue
        res = narration.narrate(prompt, ctx)
        if not res["text"] and "429" in (res["error"] or ""):
            print(f"  {key}: Gemini quota hit, waiting {QUOTA_WAIT}s and trying once more...")
            time.sleep(QUOTA_WAIT)
            res = narration.narrate(prompt, ctx)
            if not res["text"] and "429" in (res["error"] or ""):
                raise QuotaExhausted()
        if not res["text"]:
            print(f"  {key}: FAILED ({(res['error'] or '')[:120]})"); ok = False; continue
        g = res["grounding"]
        if g["unmatched"]:
            print(f"  {key}: NOT saved, numbers not in the data: {g['unmatched']} (run again for this company)")
            ok = False; continue
        saved_narratives.save(sym, key, res, snap, narration.MODEL)
        print(f"  {key}: saved ({g['matched']} of {g['checked']} numbers checked)")
        time.sleep(PAUSE)
    return ok


def main(argv):
    force = "--force" in argv
    syms = [a.upper() for a in argv if not a.startswith("--")] or list(STUDY_COMPANIES)
    if not os.getenv("GEMINI_API_KEY"):
        print("Set GEMINI_API_KEY first."); return
    bad = []
    for i, sym in enumerate(syms, 1):
        print(f"\n[{i}/{len(syms)}] {sym}")
        try:
            if not one(sym, STUDY_COMPANIES.get(sym), force): bad.append(sym)
        except QuotaExhausted:
            left = syms[i - 1:]
            print("\nStopped: your Gemini key's quota is used up (429 even after waiting a minute), so it is "
                  "most likely the daily limit. Check https://ai.dev/rate-limit. Saved write-ups are kept.\n"
                  f"Run again later (finished companies are skipped): python scripts/build_narratives.py {' '.join(left)}")
            return
        except Exception as e:
            print(f"  FAILED: {e}"); bad.append(sym)
    print(f"\nDone. {len(syms) - len(bad)} of {len(syms)} complete."
          + (f" Run again for: {' '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
