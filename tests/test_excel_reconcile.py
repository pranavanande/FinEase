"""Fallback workbook (CSV / non-screener data): recalculated in LibreOffice, must match the Python DCF."""
import shutil, subprocess, os, pytest, openpyxl
from tests.fixtures import screener_raw
from compute.screener_fetch import structure_from_raw
from compute.financial_modelling import compute_dcf
from compute.excel_builder import build_excel

soffice = shutil.which("soffice")


@pytest.mark.skipif(not soffice, reason="LibreOffice not installed")
def test_excel_dcf_matches_python(tmp_path):
    data = structure_from_raw(screener_raw(with_schedules=False), "TESTCO", 5)
    py = compute_dcf(data, {})
    src = tmp_path / "model.xlsx"; build_excel(data, str(src))
    out = tmp_path / "out"; out.mkdir()
    subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(out), str(src)],
                   check=True, capture_output=True, timeout=120)
    ws = openpyxl.load_workbook(out / "model.xlsx", data_only=True)["DCF Model"]
    assert ws["B32"].value == pytest.approx(py["wacc"]["wacc_pct"], abs=0.01)
    assert ws["B35"].value == pytest.approx(py["base_fcff"], abs=0.01)
    assert ws["B47"].value == pytest.approx(py["valuation"]["enterprise_value"], rel=1e-4)
    assert ws["B52"].value == pytest.approx(py["valuation"]["intrinsic_value_per_share"], abs=0.05)


def test_full_workbook_builds_with_all_sheets(tmp_path):
    from compute.finease_excel import build_workbook
    data = structure_from_raw(screener_raw(), "TESTCO", 5)
    p = tmp_path / "full.xlsx"; build_workbook(data, str(p))
    names = openpyxl.load_workbook(p).sheetnames
    assert names[:5] == ["Instructions", "Summary", "Income_Statement", "Balance_Sheet", "Cash_Flow"]
    assert "Screener_Data" in names and "Valuation" in names
