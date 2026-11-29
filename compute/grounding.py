"""
FinEase groundedness check — verifies that every number written by the LLM appears in
the material it was given (the computed context, plus the prompt's own fixed numbers
such as thresholds). Deterministic; no LLM involved.
"""
import re

NUM = re.compile(r'(?<![A-Za-z\d.,])-?\d[\d,]*\.?\d*')


def _numbers(text):
    out = []
    for m in NUM.findall(text):
        try: out.append(float(m.replace(",", "")))
        except ValueError: pass
    return out


def _ignorable(x):
    # small counts / list numbers, years and fiscal-year labels are not financial claims
    return (abs(x) <= 10 and float(x).is_integer()) or (1990 <= x <= 2100 and float(x).is_integer())


def check_grounding(llm_text: str, context: str, extra_allowed: str = "", rel_tol: float = 0.01):
    """
    Every number in llm_text must match a number in context (or extra_allowed) within rel_tol (1%),
    allowing for rounding (15.42 written as 15.4) and sign ('a fall of 12%').
    Returns {"checked", "matched", "unmatched": [...], "score"}.
    """
    allowed = [abs(v) for v in _numbers(context + "\n" + extra_allowed)]
    checked, unmatched = 0, []
    for x in _numbers(llm_text):
        if _ignorable(x): continue
        checked += 1
        ax = abs(x)
        if not any(abs(ax - a) <= max(rel_tol * a, 0.051) for a in allowed):
            unmatched.append(x)
    score = round((checked - len(unmatched)) / checked * 100, 1) if checked else 100.0
    return {"checked": checked, "matched": checked - len(unmatched), "unmatched": unmatched, "score": score}
