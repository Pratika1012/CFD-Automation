"""Synthetic market, operations and business fixtures used by the demo."""

from __future__ import annotations

MARKETS = {
    "EURUSD": {"name": "Euro / US Dollar", "price": 1.08426, "change": 0.24, "size": 100_000, "decimals": 5, "group": "FX"},
    "XAUUSD": {"name": "Gold / US Dollar", "price": 2_648.35, "change": 0.82, "size": 100, "decimals": 2, "group": "Metals"},
    "GBPUSD": {"name": "Pound / US Dollar", "price": 1.25843, "change": -0.18, "size": 100_000, "decimals": 5, "group": "FX"},
    "NAS100": {"name": "US Tech 100", "price": 21_462.80, "change": 0.61, "size": 1, "decimals": 2, "group": "Indices"},
    "BTCUSD": {"name": "Bitcoin / US Dollar", "price": 96_280.50, "change": -0.43, "size": 1, "decimals": 2, "group": "Crypto"},
}

CLIENTS = {
    "CL-1001": {"name": "Alex Morgan", "segment": "Standard", "kyc": "Verified", "consent": True},
    "CL-1002": {"name": "Priya Shah", "segment": "Professional", "kyc": "Verified", "consent": True},
    "CL-1003": {"name": "Mateo Ruiz", "segment": "Standard", "kyc": "Verified", "consent": False},
    "CL-1004": {"name": "Noor Rahman", "segment": "Under review", "kyc": "Pending", "consent": False},
    "CL-1005": {"name": "Jordan Lee", "segment": "Standard", "kyc": "Verified", "consent": True},
}

VENUES = (
    {"id": "LP-A", "name": "Atlas Liquidity", "status": "Online", "latency": 18, "fillRate": 99.8},
    {"id": "LP-B", "name": "Meridian Markets", "status": "Online", "latency": 26, "fillRate": 99.4},
)

CHANNELS = (
    {"name": "Organic search", "accounts": 596, "retention": 76, "ltv": 680},
    {"name": "Partner referrals", "accounts": 481, "retention": 83, "ltv": 870},
    {"name": "Paid campaigns", "accounts": 207, "retention": 61, "ltv": 420},
)

COMPETITORS = (
    {"name": "Northstar CFD", "gap": "Weekend chat coverage", "evidence": "Limited weekend support hours in sample listing", "opportunity": "Evaluate an extended support pilot"},
    {"name": "Harbor Markets", "gap": "Multilingual onboarding", "evidence": "Two languages in the sample onboarding flow", "opportunity": "Evaluate a localized onboarding pilot"},
    {"name": "Cobalt Trade", "gap": "Fee transparency", "evidence": "Funding fees dispersed across the sample help center", "opportunity": "Evaluate a consolidated fee guide"},
)
