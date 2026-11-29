"""
FinEase data contract — Pydantic validation for structured financial data.
Used to check anything an LLM extracts before it reaches the compute engines.
Validation checks FORMAT and basic accounting sanity; it cannot prove numbers are true.
"""
from typing import Dict, List, Optional
from pydantic import BaseModel, Field, ValidationError, field_validator

Statement = Dict[str, Dict[str, Optional[float]]]   # period -> field -> number or null


class Statements(BaseModel):
    income_statement: Statement
    balance_sheet: Statement
    cash_flow: Statement = Field(default_factory=dict)


class StructuredData(BaseModel):
    company_name: str = Field(min_length=1)
    reporting_periods: List[str] = Field(min_length=1)
    currency_unit: str = "Crores"
    statements: Statements

    @field_validator("reporting_periods")
    @classmethod
    def unique_periods(cls, v):
        if len(set(v)) != len(v): raise ValueError("duplicate reporting periods")
        return v


def accounting_checks(d: dict) -> List[str]:
    """Semantic checks beyond format. Returns a list of problems (empty = passed)."""
    problems = []
    st = d.get("statements", {})
    for p in d.get("reporting_periods", []):
        pl = st.get("income_statement", {}).get(p, {}); bs = st.get("balance_sheet", {}).get(p, {})
        if not pl.get("revenue_from_operations") and not bs.get("total_assets"):
            problems.append(f"{p}: neither revenue nor total assets present")
        pat, pbt = pl.get("profit_after_tax"), pl.get("profit_before_tax")
        if pat is not None and pbt is not None and pbt > 0 and pat > pbt * 1.05:
            problems.append(f"{p}: PAT ({pat}) exceeds PBT ({pbt})")
        ta, tl, eq = bs.get("total_assets"), bs.get("total_liabilities"), bs.get("total_shareholders_equity")
        if None not in (ta, tl, eq) and ta and abs(ta - (tl + eq)) > 0.02 * ta:
            problems.append(f"{p}: assets ({ta}) ≠ liabilities + equity ({tl + eq})")
        rev = pl.get("revenue_from_operations")
        if rev is not None and rev < 0:
            problems.append(f"{p}: negative revenue")
    return problems


def validate_structured(d: dict):
    """Returns (data, errors). data is None if the format is invalid."""
    try:
        StructuredData.model_validate(d)
    except ValidationError as e:
        return None, [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:8]]
    missing = [p for p in d["reporting_periods"] if p not in d["statements"]["income_statement"]]
    if missing:
        return None, [f"periods listed but absent from income statement: {missing}"]
    return d, accounting_checks(d)
