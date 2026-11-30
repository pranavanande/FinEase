"""Annual-report extractor: builds a small synthetic Ind AS report PDF and checks every field."""
import pymupdf as fitz
import pytest
from compute.annual_report import extract, merge

BS = """Demo Industries Limited
Balance Sheet as at 31st March 2026
(Rs. in crores)
Notes|As at 31-03-2026|As at 31-03-2025
ASSETS
Non-current assets
Property, plant and equipment|2|1,200.50|1,100.00
Capital work-in-progress|2|50.00|40.00
Financial assets
Investments|3|300.00|250.00
|1,550.50|1,390.00
Current assets
Inventories|4|400.00|350.00
Trade receivables|5|250.00|200.00
Cash and cash equivalents|6|120.00|100.00
|770.00|650.00
Total assets|2,320.50|2,040.00
EQUITY AND LIABILITIES
Equity
Equity share capital|7|10.00|10.00
Other equity|8|1,410.50|1,230.00
|1,420.50|1,240.00
Non-current liabilities
Borrowings|9|300.00|350.00
|300.00|350.00
Current liabilities
Borrowings|10|100.00|80.00
Trade payables|11|500.00|370.00
|600.00|450.00
Total equity and liabilities|2,320.50|2,040.00
S T A N D A L O N E"""

PL = """Demo Industries Limited
Statement of Profit and Loss for the year ended 31st March 2026
(Rs. in crores)
Notes|Year ended 31-03-2026|Year ended 31-03-2025
Revenue from operations|12|3,000.00|2,600.00
Other income|13|20.00|15.00
Total income|3,020.00|2,615.00
Cost of materials consumed|1,800.00|1,560.00
Employee benefits expense|300.00|270.00
Finance costs|40.00|45.00
Depreciation and amortisation expense|100.00|90.00
Other expenses|380.00|350.00
Total expenses|2,620.00|2,315.00
Profit before tax|400.00|300.00
Tax expense|100.00|75.00
Profit / (Loss) for the year|300.00|225.00
Basic earnings per share|30.00|22.50
S T A N D A L O N E"""

CF = """Demo Industries Limited
Cash Flow Statement for the year ended 31st March 2026
Year ended 31-03-2026|Year ended 31-03-2025
A. Cash flow from operating activities
Net cash from operating activities|350.00|280.00
B. Cash flow from investing activities
Purchase of property, plant and equipment|(200.00)|(150.00)
Net cash used in investing activities|(250.00)|(170.00)
C. Cash flow from financing activities
Dividend paid|(120.00)|(100.00)
Net cash used in financing activities|(80.00)|(90.00)
Net increase / (decrease) in cash and cash equivalents|20.00|20.00
Cash and cash equivalents at the beginning of the year|100.00|80.00
Cash and cash equivalents at the end of the year|120.00|100.00
S T A N D A L O N E"""


def _pdf(path, pages):
    doc = fitz.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        y = 40
        for line in text.split("\n"):
            x = 40
            for i, cell in enumerate(line.split("|")):
                if cell: page.insert_text((x, y), cell, fontsize=8)
                x = 40 if i == -1 else (300 if i == 0 else x + 90)
            y += 13
    doc.save(path)


@pytest.fixture
def report(tmp_path):
    p = tmp_path / "ar.pdf"
    _pdf(str(p), ["Cover page", "Directors' report text", BS, PL, CF])
    return extract(str(p), prefer="consolidated")


def test_finds_statements_and_years(report):
    assert report["reporting_periods"] == ["FY2025", "FY2026"]
    assert report["scope"] == "standalone"            # no consolidated set -> falls back
    assert report["company_name"].startswith("Demo Industries")


def test_income_statement(report):
    pl = report["statements"]["income_statement"]["FY2026"]
    assert pl["revenue_from_operations"] == 3000.0 and pl["other_income"] == 20.0
    assert pl["profit_before_tax"] == 400.0 and pl["tax_expense"] == 100.0 and pl["profit_after_tax"] == 300.0
    assert pl["finance_costs"] == 40.0 and pl["depreciation_amortization"] == 100.0
    assert pl["ebitda"] == 3000.0 - (2620.0 - 40.0 - 100.0)
    assert pl["eps_basic"] == 30.0
    assert report["statements"]["income_statement"]["FY2025"]["profit_after_tax"] == 225.0


def test_balance_sheet(report):
    bs = report["statements"]["balance_sheet"]["FY2026"]
    assert bs["total_assets"] == 2320.5 and bs["total_shareholders_equity"] == 1420.5
    assert bs["long_term_borrowings"] == 300.0 and bs["short_term_borrowings"] == 100.0
    assert bs["total_borrowings"] == 400.0
    assert bs["inventories"] == 400.0 and bs["trade_receivables"] == 250.0 and bs["trade_payables"] == 500.0
    assert bs["current_assets"] == 770.0 and bs["current_liabilities"] == 600.0
    assert bs["number_of_shares"] == 10.0


def test_cash_flow_and_checks(report):
    cf = report["statements"]["cash_flow"]["FY2026"]
    assert cf["cash_from_operations"] == 350.0 and cf["capex"] == -200.0 and cf["dividends_paid"] == -120.0
    assert report["validation"]["errors"] == []
    assert all(c["ok"] for c in report["validation"]["checks"])


def test_merge_later_report_wins(report):
    older = {**report, "statements": {k: {"FY2025": dict(v["FY2025"])} for k, v in report["statements"].items()},
             "reporting_periods": ["FY2025"]}
    older["statements"]["income_statement"]["FY2025"]["revenue_from_operations"] = 1.0
    m = merge([report, older])
    assert m["reporting_periods"] == ["FY2025", "FY2026"]
    assert m["statements"]["income_statement"]["FY2025"]["revenue_from_operations"] == 2600.0


def test_standard_workbook_format(report, tmp_path):
    """An uploaded report must produce the same FinEase workbook as a screener lookup."""
    from openpyxl import load_workbook
    from compute.finease_excel import build_workbook
    p = tmp_path / "m.xlsx"
    build_workbook(report, str(p))
    wb = load_workbook(str(p))
    assert wb.sheetnames == ["Instructions", "Summary", "Income_Statement", "Balance_Sheet", "Cash_Flow",
                             "Report_Data", "Ratios", "Assumptions", "Forecast_FCFF", "Valuation"]
    assert "Report_Data!" in str(wb["Income_Statement"]["B4"].value)
    assert not any("Screener_Data" in str(c.value) for ws in wb for row in ws.iter_rows() for c in row)


def test_workbook_has_no_empty_inline_strings(report, tmp_path):
    """Empty inline-string cells make Excel say the file is corrupt and offer a repair."""
    import re, zipfile
    from compute.finease_excel import build_workbook
    p = tmp_path / "m.xlsx"
    build_workbook(report, str(p))
    z = zipfile.ZipFile(str(p))
    for n in z.namelist():
        if "worksheets/sheet" in n:
            x = z.read(n).decode()
            assert not re.search(r't="inlineStr"(?:></c>|/>)|<is></is>|<t></t>', x), n
