"""
FinEase study set: the companies used in Phase 1 (accuracy benchmarking) and Phase 2
(user testing). Their screener data is saved in data/snapshots/ so every tester sees
exactly the same numbers, and the shared link does not depend on screener.in being
reachable from the server.
"""
STUDY_COMPANIES = {
    # FMCG
    "HINDUNILVR": "FMCG", "DABUR": "FMCG", "BRITANNIA": "FMCG",
    # IT services
    "TCS": "IT Services", "INFY": "IT Services", "WIPRO": "IT Services",
    # Pharma
    "SUNPHARMA": "Pharma", "CIPLA": "Pharma", "DRREDDY": "Pharma",
    # Auto
    "MARUTI": "Auto", "HEROMOTOCO": "Auto", "EICHERMOT": "Auto",
    # Cement
    "ULTRACEMCO": "Cement", "SHREECEM": "Cement", "DALBHARAT": "Cement",
}


def sector_of(symbol):
    return STUDY_COMPANIES.get((symbol or "").upper())
