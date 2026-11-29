"""
Save screener data for the study companies into data/snapshots/.
Run from the project folder on a computer that can reach screener.in (your Mac):

    python scripts/build_snapshots.py            # all 15 study companies
    python scripts/build_snapshots.py INFY TCS   # only these

Each company is fetched live, saved, then re-read through the normal parser and checked.
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from compute.screener_fetch import fetch_screener_raw, structure_from_raw
from compute.study import STUDY_COMPANIES
from compute import snapshot


def main(symbols):
    ok, failed = [], []
    for i, sym in enumerate(symbols, 1):
        print(f"\n[{i}/{len(symbols)}] {sym}")
        try:
            raw = fetch_screener_raw(sym)
            snapshot.save(sym, raw, STUDY_COMPANIES.get(sym))
            d = structure_from_raw(snapshot.load(sym), sym, 5)       # re-read exactly as the app will
            v = d["validation"]
            problems = v.get("errors", []) + v.get("balancing_items", [])
            print(f"  saved: {d['company_name']} | {', '.join(d['reporting_periods'])}"
                  + (f" | {len(problems)} data note(s)" if problems else " | ties to screener"))
            for p in problems: print(f"    ! {p}")
            ok.append(sym)
        except Exception as e:
            print(f"  FAILED: {e}")
            failed.append(sym)
        time.sleep(2)                                                 # be polite to screener
    print(f"\nSaved {len(ok)} of {len(symbols)}." + (f" Failed: {', '.join(failed)}" if failed else ""))
    print(f"Files are in {snapshot.SNAP_DIR}")


if __name__ == "__main__":
    args = [a.upper() for a in sys.argv[1:]]
    main(args or list(STUDY_COMPANIES))
