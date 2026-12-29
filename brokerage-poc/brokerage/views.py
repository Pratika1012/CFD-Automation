"""Read models for the UI, strategy snapshot, and local exports."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta

from .execution import SHOCK_MOVES, external_lots, mark, pnl, signed_b_lots, venue_rows, verification
from .fixtures import CHANNELS, CLIENTS, COMPETITORS, MARKETS
from .operations import balance
from .storage import get_policy, identifier

ROUTES = ("A-Book", "B-Book", "LP Netting", "Blocked")
PENDING = {"Pending", "Escalated"}


def rows(database, table: str) -> list[dict]:
    raw_rows = database.execute(f"SELECT * FROM {table} ORDER BY id DESC").fetchall()
    results = []
    for raw in raw_rows:
        entry = dict(raw)
        entry["id"] = identifier(table, entry["id"])
        if "client_id" in entry:
            entry["client_name"] = CLIENTS[entry["client_id"]]["name"]
        for field in {"flags", "value"} & entry.keys():
            entry[field] = json.loads(entry[field])
        results.append(entry)
    return results


def snapshot(database) -> dict:
    policy = get_policy(database)
    market = [
        dict(item, symbol=symbol, price=mark(policy, symbol),
             change=round(SHOCK_MOVES[symbol] * 100, 2) if policy["shock_pnl"] is not None else item["change"],
             spread_bps=5.8 if policy["shock_pnl"] is not None else 1.2)
        for symbol, item in MARKETS.items()
    ]
    clients = [dict(client, id=client_id, kyc=verification(database, client_id), balance=balance(database, client_id))
               for client_id, client in CLIENTS.items()]
    tables = {table: rows(database, table) for table in ("orders", "payments", "kyc", "tickets", "coach", "audit", "approvals")}
    exposures = exposure_rows(database, policy)
    alerts = alert_rows(tables, policy, exposures)
    metrics = summarize(tables["orders"], clients, policy, exposures, alerts)
    analytics = {
        "exposures": exposures,
        "stress": stress_rows(metrics["daily_pnl"], policy["drawdown_cap"], exposures),
        "channels": CHANNELS,
        "competitors": COMPETITORS,
    }
    analytics["weekly"] = weekly(metrics, policy, tables, analytics)
    return {"policy": {key: value for key, value in policy.items() if key != "shock_pnl"}, "market": market,
            "clients": clients, "venues": venue_rows(policy), "metrics": metrics, "analytics": analytics,
            "alerts": alerts, **tables}


def exposure_rows(database, policy: dict) -> list[dict]:
    limit = policy["default_exposure_cap"]
    results = []
    for symbol, instrument in MARKETS.items():
        unit_value = mark(policy, symbol) * instrument["size"]
        internal = round(signed_b_lots(database, symbol) * unit_value, 2)
        external = round(external_lots(database, symbol) * unit_value, 2)
        results.append({"symbol": symbol, "net_notional": internal, "external_notional": external, "limit": limit,
                        "utilization": round(abs(internal) / limit * 100, 1)})
    return results


def alert_rows(tables: dict, policy: dict, exposures: list[dict]) -> list[dict]:
    alerts = []
    if policy["halted"]:
        alerts.append({"severity": "Critical", "title": "Execution halted", "detail": policy["halt_reason"], "category": "Risk"})
    if policy["venue_status"] == "Degraded":
        alerts.append({"severity": "High", "title": "Primary liquidity venue offline",
                       "detail": "New eligible external flow can be directed to Meridian Markets.", "category": "Routing"})
    for exposure in exposures:
        if exposure["utilization"] >= 75:
            alerts.append({"severity": "High" if exposure["utilization"] >= 100 else "Medium",
                           "title": f"{exposure['symbol']} exposure at {exposure['utilization']:g}% of cap",
                           "detail": "Risk-increasing flow above the internal exposure limit routes externally.", "category": "Risk"})
    for case in tables["kyc"]:
        if case["status"] in PENDING and case["flags"]:
            alerts.append({"severity": "High" if case["scenario"] == "watchlist" else "Medium",
                           "title": f"{case['id']} needs verification review",
                           "detail": f"{case['client_name']} · {', '.join(case['flags'])}", "category": "KYC"})
    for approval in tables["approvals"]:
        if approval["status"] == "Pending":
            alerts.append({"severity": "Info", "title": f"{approval['kind'].title()} waiting for sign-off",
                           "detail": f"{approval['id']} · {approval['reason']}", "category": "Governance"})
    for ticket in tables["tickets"]:
        if ticket["status"] == "Escalated":
            alerts.append({"severity": "Medium", "title": f"{ticket['id']} needs executive review",
                           "detail": f"{ticket['client_name']} · {ticket['language']} {ticket['category'].lower()} request.",
                           "category": "Support"})
    return alerts


def summarize(orders: list[dict], clients: list[dict], policy: dict, exposures: list[dict], alerts: list[dict]) -> dict:
    fills = [order for order in orders if order["status"] == "Filled"]
    volume = round(sum(order["notional"] for order in fills), 2)
    routes = [{"route": route, "count": sum(order["route"] == route for order in orders),
               "volume": round(sum(order["notional"] for order in fills if order["route"] == route), 2)}
              for route in ROUTES]
    net = round(sum(exposure["net_notional"] for exposure in exposures), 2)
    return {"net_exposure": net, "gross_exposure": round(sum(abs(item["net_notional"]) for item in exposures), 2),
            "daily_pnl": pnl(policy), "volume": volume, "open_alerts": len(alerts),
            "a_book_share": round(routes[0]["volume"] / volume * 100, 1) if volume else 0,
            "orders_count": len(orders), "active_clients": sum(client["kyc"] == "Verified" for client in clients),
            "rejected_orders": len(orders) - len(fills), "chart": chart(pnl(policy), net, volume), "routes": routes}


def chart(current_pnl: float, exposure: float, volume: float) -> list[dict]:
    history = (1_820, 1_510, 1_970, 1_730, 2_090, 2_490, 2_250, 2_810, 2_520, 2_290, 2_680, 2_910, 2_720,
               3_080, 2_810, 3_310, 3_510, 3_100, 3_290, 3_640, 4_050, 3_790, 4_180, 3_950, 4_360, 4_120, 4_490, 4_370, 4_710)
    points = []
    end = date.today()
    for index, point in enumerate((*history, current_pnl)):
        day = end - timedelta(days=len(history) - index)
        if index == len(history):
            exposure_point, volume_point = exposure, volume
        else:
            exposure_point = 61_500 + index * 1_850 + (index % 5) * 2_200
            volume_point = 640_000 + index * 13_200 + (index % 6) * 29_500
        points.append({"date": day.isoformat(), "pnl": point, "equity": round(250_000 + point, 2),
                       "exposure": exposure_point, "volume": volume_point})
    return points


def stress_rows(daily_pnl: float, cap: float, exposures: list[dict]) -> list[dict]:
    shocks = (
        ("FX gap", "60-day scenario · currency spread and overnight gap stress.", {"EURUSD": 0.085, "GBPUSD": 0.075}),
        ("Metals reversal", "60-day scenario · reversal across the physical metals proxy.", {"XAUUSD": 0.12}),
        ("Cross-asset shock", "60-day scenario · synchronous market repricing and slippage.",
         {"EURUSD": 0.085, "GBPUSD": 0.075, "XAUUSD": 0.12, "NAS100": 0.12, "BTCUSD": 0.18}),
    )
    results = []
    for name, description, moves in shocks:
        stress_loss = sum(abs(exposure["net_notional"]) * moves.get(exposure["symbol"], 0) for exposure in exposures)
        projected = round(daily_pnl - stress_loss, 2)
        remaining = round(max(0, cap - max(0, -projected)), 2)
        severity = "Critical" if projected <= -cap else "High" if projected <= -cap * 0.6 else "Monitor"
        results.append({"name": name, "description": description, "projected_pnl": projected,
                        "remaining_cap": remaining, "severity": severity})
    return results


def weekly(metrics: dict, policy: dict, tables: dict, analytics: dict) -> dict:
    end = date.today()
    start = end - timedelta(days=6)
    pending = sum(row["status"] in PENDING for table in ("kyc", "tickets", "approvals") for row in tables[table])
    strongest = max(CHANNELS, key=lambda channel: channel["retention"])
    most_severe = min(analytics["stress"], key=lambda item: item["projected_pnl"])
    execution = "halted" if policy["halted"] else "active"
    pending_offers = sum(row["kind"] == "offer" and row["status"] == "Pending" for row in tables["approvals"])
    conflicts = []
    if most_severe["projected_pnl"] <= -policy["drawdown_cap"]:
        conflicts.append("The downside stress case exceeds the drawdown cap. Reassess growth proposals alongside the risk review.")
    if policy["venue_status"] == "Degraded":
        conflicts.append("Primary venue telemetry is offline while backup routing is available. Review coverage before expanding execution capacity.")
    return {
        "title": "Weekly Executive Brief", "period": f"{start:%d %b} – {end:%d %b %Y}",
        "summary": f"Simulated execution is {execution}. Session volume is ${metrics['volume']:,.0f} with a simulated daily P&L of ${metrics['daily_pnl']:,.0f}.",
        "highlights": [
            f"Risk Radar: {most_severe['name']} projects P&L of ${most_severe['projected_pnl']:,.0f} against a ${policy['drawdown_cap']:,.0f} drawdown cap.",
            f"Strength Amplifier: {strongest['name']} leads the sample cohorts with {strongest['retention']}% retention and ${strongest['ltv']:,.0f} modeled LTV.",
            f"Market intelligence: {COMPETITORS[0]['opportunity'].lower()} based on a simulated competitor listing gap.",
        ],
        "actions": [
            "Review the active halt and acknowledge the risk event before approving a restart." if policy["halted"] else "Review the 60-day stress estimates and monitor the per-symbol cap.",
            f"Review {pending} open workflow {'item' if pending == 1 else 'items'} across operations and governance.",
            f"Record executive decisions on {pending_offers} pending {'offer' if pending_offers == 1 else 'offers'}." if pending_offers else "Review the decisions recorded in the approvals log before planning another pilot.",
        ],
        "evidence": [
            {"label": "Executed notional and routing", "source": "SQLite orders · status = 'Filled'"},
            {"label": "Exposure and drawdown guardrail", "source": "SQLite orders and settings · approved policy snapshot"},
            {"label": "Channel cohorts and competitor gaps", "source": "Synthetic channel and competitor fixtures"},
            {"label": "Operations review queue", "source": "SQLite kyc, tickets, approvals · pending or escalated states"},
        ],
        "conflicts": conflicts,
    }


def export_csv(database, table: str) -> str:
    fields = {
        "audit": ("id", "created_at", "category", "action", "actor", "entity_id", "detail"),
        "orders": ("id", "created_at", "client_id", "client_name", "symbol", "side", "lots", "price", "notional",
                   "route", "venue", "status", "reason"),
    }[table]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for entry in rows(database, table):
        writer.writerow({field: spreadsheet_safe(entry[field]) for field in fields})
    return output.getvalue()


def spreadsheet_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_brief(database) -> str:
    brief = snapshot(database)["analytics"]["weekly"]
    lines = [f"# {brief['title']}", "", f"{brief['period']} · Simulated brokerage data", "", brief["summary"]]
    for key, label in (("highlights", "Highlights"), ("actions", "Human review"), ("conflicts", "Conflict flags")):
        lines += ["", f"## {label}", ""]
        lines += [f"- {item}" for item in brief[key]] or ["No active flags in the current snapshot."]
    lines += ["", "## Snapshot evidence", ""]
    lines += [f"- {item['label']} ({item['source']})" for item in brief["evidence"]]
    return "\n".join(lines) + "\n"
