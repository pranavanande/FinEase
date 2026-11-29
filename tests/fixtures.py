"""
Synthetic Screener-style page for 'TestCo' (NOT real company data).
7 annual columns + TTM, oldest first — exactly how Screener lays them out.
Round numbers so every expected value can be checked by hand.
"""
YEARS = ["Mar 2019", "Mar 2020", "Mar 2021", "Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025"]

PL = {  # label as Screener renders it (with expand button) -> 7 values + TTM
    'Sales&nbsp;<button class="button-plain">+</button>': [700, 800, 900, 1000, 1100, 1200, 1300, 1350],
    'Expenses&nbsp;<button>+</button>':                   [560, 640, 720, 800, 880, 960, 1040, 1080],
    'Operating Profit':                                    [140, 160, 180, 200, 220, 240, 260, 270],
    'OPM %':                                               [20, 20, 20, 20, 20, 20, 20, 20],
    'Other Income&nbsp;<button>+</button>':                [10, 10, 10, 10, 10, 10, 20, 20],
    'Interest':                                            [10, 10, 10, 10, 10, 10, 10, 10],
    'Depreciation':                                        [20, 20, 20, 20, 30, 30, 30, 30],
    'Profit before tax':                                   [120, 140, 160, 180, 190, 210, 240, 250],
    'Tax %':                                               [25, 25, 25, 25, 25, 25, 25, 25],
    'Net Profit&nbsp;<button>+</button>':                  [90, 105, 120, 135, 142.5, 157.5, 180, 187.5],
    'EPS in Rs':                                           [9, 10.5, 12, 13.5, 14.25, 15.75, 18, 18.75],
}
BS = {
    'Equity Capital':                       [100, 100, 100, 100, 100, 100, 100],
    'Reserves':                             [300, 350, 400, 450, 500, 550, 600],
    'Borrowings&nbsp;<button>+</button>':   [100, 100, 100, 100, 100, 100, 100],
    'Other Liabilities&nbsp;<button>+</button>': [200, 200, 200, 200, 200, 250, 200],
    'Total Liabilities':                    [700, 750, 800, 850, 900, 1000, 1000],
    'Fixed Assets&nbsp;<button>+</button>': [300, 320, 340, 360, 380, 400, 420],
    'CWIP':                                 [10, 10, 10, 10, 10, 10, 20],
    'Investments':                          [100, 100, 100, 100, 100, 100, 100],
    'Other Assets&nbsp;<button>+</button>': [290, 320, 350, 380, 410, 490, 460],
    'Total Assets':                         [700, 750, 800, 850, 900, 1000, 1000],
}
CF = {
    'Cash from Operating Activity&nbsp;<button>+</button>': [100, 110, 120, 130, 140, 150, 200],
    'Cash from Investing Activity&nbsp;<button>+</button>': [-40, -40, -40, -40, -50, -60, 30],
    'Cash from Financing Activity&nbsp;<button>+</button>': [-50, -60, -70, -80, -80, -90, -220],
    'Net Cash Flow':                                        [10, 10, 10, 10, 10, 0, 10],
}


def _table(section, rows, headers):
    th = "".join(f"<th>{h}</th>" for h in [""] + headers)
    body = ""
    for label, vals in rows.items():
        tds = "".join(f'<td>{v:,}</td>' for v in vals)
        body += f'<tr><td class="text">{label}</td>{tds}</tr>'
    return f'<section id="{section}"><table class="data-table"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></section>'


def screener_html():
    top = ('<ul id="top-ratios">'
           '<li><span class="name">Market Cap</span><span class="nowrap value">₹ <span class="number">3,600</span> Cr.</span></li>'
           '<li><span class="name">Current Price</span><span class="nowrap value">₹ <span class="number">360</span></span></li>'
           '<li><span class="name">Face Value</span><span class="nowrap value">₹ <span class="number">10.0</span></span></li>'
           '</ul>')
    return ("<html><body><h1 class='h2'>TestCo Ltd</h1>" + top +
            _table("profit-loss", PL, YEARS + ["TTM"]) + _table("balance-sheet", BS, YEARS) +
            _table("cash-flow", CF, YEARS) + "</body></html>")


# '+' breakdowns for TestCo (screener's schedules endpoint format). Values tie to the totals above.
def _series(vals):
    return dict(zip(YEARS, [str(v) for v in vals]))

SCHEDULES = {
    "profit-loss::Expenses": {
        "Material Cost %": {**_series([50] * 7), "tooltips": dict(zip(YEARS, [f"₹{v} Cr" for v in [350, 400, 450, 500, 550, 600, 650]]))},
        "Employee Cost %": {**_series([10] * 7), "tooltips": dict(zip(YEARS, [f"₹{v} Cr" for v in [70, 80, 90, 100, 110, 120, 130]]))},
    },
    "balance-sheet::Other Assets": {
        "Inventories": _series([100, 110, 120, 130, 140, 180, 150]),
        "Trade receivables": _series([90, 100, 110, 120, 130, 150, 160]),
        "Cash Equivalents": _series([50, 60, 70, 80, 90, 100, 90]),
    },
    "balance-sheet::Other Liabilities": {"Trade Payables": _series([80, 80, 90, 90, 100, 120, 100])},
    "cash-flow::Cash from Investing Activity": {"Fixed assets purchased": _series([-40, -40, -40, -40, -50, -50, -55])},
    "cash-flow::Cash from Financing Activity": {"Dividends paid": _series([-40, -50, -60, -70, -70, -80, -100])},
}


def screener_raw(with_schedules=True):
    """Same shape as compute.screener_fetch.fetch_screener_raw()."""
    return {"html": screener_html(), "view": "consolidated", "url": "test",
            "schedules": SCHEDULES if with_schedules else {}}
