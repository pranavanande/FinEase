'''
FinEase Orchestrator — Agent 1 (rule-based router).
Deterministic: same message, same route. Word-boundary matching avoids 'it' in 'profit'.

Actions: full_analysis | excel | benchmark | parse_and_analyse | valuation_request | unknown
'''
import re

SKIP = {"ANALYSE", "ANALYZE", "ANALYSIS", "CHECK", "REVIEW", "LOOK", "SHOW", "GET", "FIND", "COMPARE",
        "VALUE", "MODEL", "BENCHMARK", "SECTOR", "PRICE", "MARKET", "THE", "FOR", "AND", "WITH", "FROM",
        "THIS", "DATA", "DOWNLOAD", "EXCEL", "RATIO", "RATIOS", "IT", "FMCG", "AUTO", "PHARMA", "CEMENT",
        "METAL", "METALS", "DCF", "VS"}

NAMES = {"tata steel": "TATASTEEL", "tata power": "TATAPOWER", "tata consumer": "TATACONSUM",
         "reliance": "RELIANCE", "infosys": "INFY", "wipro": "WIPRO", "hdfc bank": "HDFCBANK",
         "icici bank": "ICICIBANK", "sbi": "SBIN", "bajaj finance": "BAJFINANCE", "asian paints": "ASIANPAINT",
         "maruti": "MARUTI", "sun pharma": "SUNPHARMA", "hul": "HINDUNILVR", "hindustan unilever": "HINDUNILVR",
         "itc": "ITC", "kotak": "KOTAKBANK", "axis bank": "AXISBANK", "tech mahindra": "TECHM", "mahindra": "M&M",
         "britannia": "BRITANNIA", "nestle": "NESTLEIND", "ultratech": "ULTRACEMCO", "titan": "TITAN",
         "cipla": "CIPLA", "dr reddy": "DRREDDY", "coal india": "COALINDIA", "hindalco": "HINDALCO",
         "jsw steel": "JSWSTEEL", "cams": "CAMS", "ntpc": "NTPC", "ongc": "ONGC", "irctc": "IRCTC",
         "zomato": "ZOMATO", "paytm": "PAYTM", "orchid pharma": "ORCHPHARMA"}

# Sector words are read only when the message says 'sector' (so 'check it' is not 'IT').
SECTORS = {"fmcg": "FMCG", "it": "IT Services", "pharma": "Pharma", "auto": "Auto",
           "cement": "Cement", "metal": "Metals", "metals": "Metals", "steel": "Metals"}


def detect_intent(message):
    msg = message.lower().strip(); original = message.strip()
    intent = {"action": "unknown", "symbol": None, "sector": None, "has_raw_data": len(message) > 500}

    for nm, sym in NAMES.items():                       # 'tech mahindra' is listed before 'mahindra'
        if re.search(r'\b' + re.escape(nm) + r'\b', msg): intent["symbol"] = sym; break
    if not intent["symbol"]:
        for w in re.findall(r'\b([A-Z][A-Z0-9&-]{2,19})\b', original):
            if w not in SKIP: intent["symbol"] = w; break

    sm = re.search(r'\bsector\s+([a-z]+)', msg) or re.search(r'\b([a-z]+)\s+sector\b', msg)
    if sm and sm.group(1) in SECTORS: intent["sector"] = SECTORS[sm.group(1)]

    def has(words): return any(re.search(r'\b' + w + r'\b', msg) for w in words)
    if has(["analyse", "analyze", "analysis", "look at", "check", "ratios?"]): intent["action"] = "full_analysis"
    elif has(["excel", "download", "spreadsheet", "xlsx", "workbook"]): intent["action"] = "excel"
    elif has(["compare", "benchmark", "peer"]) or intent["sector"]: intent["action"] = "benchmark"
    elif has(["value", "valuation", "dcf", "intrinsic", "target price"]): intent["action"] = "valuation_request"
    elif intent["has_raw_data"]: intent["action"] = "parse_and_analyse"
    elif intent["symbol"]: intent["action"] = "full_analysis"
    return intent
