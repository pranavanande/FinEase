"""Saved screener data (snapshots) and saved write-ups."""
import json
from tests.fixtures import screener_raw
from compute import snapshot, saved_narratives
from compute.screener_fetch import structure_from_raw
from compute.study import STUDY_COMPANIES


def test_snapshot_round_trip_gives_identical_data(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "SNAP_DIR", str(tmp_path))
    raw = screener_raw()
    raw["html"] = "<nav>menu</nav>" + raw["html"] + "<footer>" + "x" * 5000 + "</footer>"
    before = structure_from_raw(raw, "TESTCO", 5)
    snapshot.save("TESTCO", raw, "Auto")
    after = structure_from_raw(snapshot.load("testco"), "TESTCO", 5)
    drop = lambda d: {k: v for k, v in d.items() if k != "source_url"}
    assert json.dumps(drop(before), sort_keys=True) == json.dumps(drop(after), sort_keys=True)
    assert snapshot.available() == ["TESTCO"]


def test_saved_narrative_ignored_when_data_refetched(tmp_path, monkeypatch):
    monkeypatch.setattr(saved_narratives, "NARR_DIR", str(tmp_path))
    res = {"text": "x", "grounding": {"checked": 1, "matched": 1, "unmatched": []}}
    saved_narratives.save("TESTCO", "analysis", res, "2026-11-29 22:57", "m")
    assert saved_narratives.get("TESTCO", "analysis", "2026-11-29 22:57")["saved"] is True
    assert saved_narratives.get("TESTCO", "analysis", "2026-12-05 10:00") is None


def test_study_set_is_15_companies_in_5_sectors():
    assert len(STUDY_COMPANIES) == 15 and len(set(STUDY_COMPANIES.values())) == 5
