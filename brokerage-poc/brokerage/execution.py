"""Deterministic routing and simulated risk controls."""

from __future__ import annotations

from .fixtures import CLIENTS, MARKETS, VENUES
from .storage import BASE_PNL, audit, get_policy, identifier, insert, timestamp, write_policy
from .validation import ACTORS, RequestError, choice, clean_text, client_id, number, permit

SHOCK_MOVES = {"EURUSD": -0.035, "XAUUSD": 0.051, "GBPUSD": -0.043, "NAS100": -0.076, "BTCUSD": -0.112}


def verification(database, client: str) -> str:
    decision = database.execute(
        "SELECT status FROM kyc WHERE client_id = ? AND status IN ('Approved', 'Rejected') ORDER BY id DESC LIMIT 1",
        (client,),
    ).fetchone()
    if decision:
        return "Verified" if decision[0] == "Approved" else "Review Required"
    return CLIENTS[client]["kyc"]


def mark(policy: dict, symbol: str) -> float:
    market = MARKETS[symbol]
    move = SHOCK_MOVES[symbol] if policy["shock_pnl"] is not None else 0
    return round(market["price"] * (1 + move), market["decimals"])


def pnl(policy: dict) -> float:
    return BASE_PNL if policy["shock_pnl"] is None else policy["shock_pnl"]


def venue_rows(policy: dict) -> list[dict]:
    rows = [dict(venue) for venue in VENUES]
    for venue in rows:
        venue["fill_rate"] = venue.pop("fillRate")
    if policy["venue_status"] == "Degraded":
        rows[0].update(status="Offline", latency=None, fill_rate=None)
    return rows


def signed_b_lots(database, symbol: str) -> float:
    return database.execute(
        """SELECT COALESCE(SUM(CASE side WHEN 'Buy' THEN lots ELSE -lots END), 0)
             FROM orders WHERE symbol = ? AND status = 'Filled' AND route = 'B-Book'""", (symbol,),
    ).fetchone()[0]


def external_lots(database, symbol: str, venue: str | None = None) -> float:
    query = """SELECT COALESCE(SUM(CASE side WHEN 'Buy' THEN lots ELSE -lots END), 0)
               FROM orders WHERE symbol = ? AND status = 'Filled' AND route IN ('A-Book', 'LP Netting')"""
    if venue is None:
        return database.execute(query, (symbol,)).fetchone()[0]
    return database.execute(f"{query} AND venue = ?", (symbol, venue)).fetchone()[0]


def order(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    client = client_id(data)
    symbol = clean_text(data.get("symbol"), "Instrument", limit=15).upper().replace("/", "")
    if symbol not in MARKETS:
        raise RequestError("Select a supported demo instrument.")
    side = choice(data, "side", {"buy", "sell"}).title()
    lots = number(data.get("lots"), "Lots", 0.01, 100)
    policy = get_policy(database)
    price = mark(policy, symbol)
    route, venue, reason = route_order(database, policy, client, symbol, side, lots, price)
    status = "Rejected" if route == "Blocked" else "Filled"
    order_id = insert(database, "orders", client_id=client, symbol=symbol, side=side, lots=lots,
                      price=price, notional=round(price * MARKETS[symbol]["size"] * lots, 2),
                      route=route, venue=venue, status=status, reason=reason, created_at=timestamp())
    audit(database, "Execution", f"Order {status.lower()}", "Routing Engine", order_id,
          f"{ACTORS[actor]} submitted {side.lower()} {lots:g} {symbol}. {reason}")
    return {"message": f"{order_id} {status.lower()} {('via ' + route + '. ') if status == 'Filled' else ''}{reason}",
            "id": order_id, "route": route, "status": status, "reason": reason, "venue": venue}


def route_order(database, policy: dict, client: str, symbol: str, side: str, lots: float, price: float):
    if policy["halted"]:
        return "Blocked", "—", "Execution is halted by the risk gate."
    if verification(database, client) != "Verified":
        return "Blocked", "—", "Client verification is required before simulation."

    direction = lots if side == "Buy" else -lots
    internal = signed_b_lots(database, symbol)
    unit_value = price * MARKETS[symbol]["size"]
    projected = round(abs(internal + direction) * unit_value, 2)
    professional = CLIENTS[client]["segment"] == "Professional"
    trading_inside_cap = projected <= policy["default_exposure_cap"]
    reduces_internal = abs(internal + direction) < abs(internal)
    if not professional and lots <= policy["max_b_lots"] and (trading_inside_cap or reduces_internal):
        return "B-Book", "Internal book", f"Projected {symbol} internal exposure is ${projected:,.0f}."

    online_venues = [venue for venue in venue_rows(policy) if venue["status"] == "Online"]
    for venue in online_venues:
        external = external_lots(database, symbol, venue["name"])
        if external * direction < 0 and abs(external) + 1e-8 >= lots:
            return "LP Netting", venue["name"], f"Offset {lots:g} lots against existing {symbol} exposure at this LP."
    if not online_venues:
        return "Blocked", "—", "No simulated liquidity venue is available."
    venue = online_venues[0]["name"]
    if professional:
        reason = "Professional account policy sends flow to an external LP."
    elif lots > policy["max_b_lots"]:
        reason = f"Order size exceeds the {policy['max_b_lots']:g}-lot B-Book threshold."
    else:
        reason = f"Projected exposure exceeds the ${policy['default_exposure_cap']:,.0f} {symbol} limit."
    if policy["venue_status"] == "Degraded":
        reason += " Primary venue offline. Backup LP selected."
    return "A-Book", venue, reason


def enforce_cap(database, policy: dict) -> bool:
    if pnl(policy) > -policy["drawdown_cap"]:
        return False
    if policy["halted"]:
        return False
    policy["halted"] = True
    policy["halt_reason"] = f"Daily simulated loss crossed the ${policy['drawdown_cap']:,.0f} drawdown cap."
    audit(database, "Risk", "Automatic execution halt", "Risk Engine", "Execution Gate", policy["halt_reason"])
    return True


def scenario(database, data: dict, actor: str) -> dict:
    selected = choice(data, "scenario", {"market_shock", "venue_outage", "recover"})
    policy = get_policy(database)
    if selected == "market_shock":
        if policy["shock_pnl"] is not None:
            return {"message": "The simulated market shock is already active."}
        policy["scenario"] = selected
        policy["shock_pnl"] = -round(policy["drawdown_cap"] + 1_420, 2)
        halted = enforce_cap(database, policy)
        message = "Market shock applied. The drawdown cap triggered an automatic execution halt." if halted else "Market shock applied while the execution halt was active."
    elif selected == "venue_outage":
        if policy["venue_status"] == "Degraded":
            return {"message": "The primary liquidity outage is already active."}
        policy["scenario"] = selected
        policy["venue_status"] = "Degraded"
        message = "Primary liquidity venue is offline. Eligible external orders use the backup LP."
    else:
        policy.update(scenario="normal", shock_pnl=None, venue_status="Online")
        message = "Quotes, venue health, and simulated P&L have recovered."
        if policy["halted"]:
            message += " Executive sign-off is required to resume execution."
    write_policy(database, policy)
    audit(database, "Risk", "Scenario updated", ACTORS[actor], selected, message)
    return {"message": message}


def control(database, data: dict, actor: str) -> dict:
    permit(actor, "executive")
    action = choice(data, "action", {"halt", "resume"})
    reason = clean_text(data.get("reason"), "Reason", limit=240)
    policy = get_policy(database)
    if action == "halt":
        if policy["halted"]:
            raise RequestError("Execution is already halted.", 409)
        policy.update(halted=True, halt_reason=reason)
        message = "Executive halted simulated execution."
    else:
        if not policy["halted"]:
            raise RequestError("Execution is already active.", 409)
        if policy["shock_pnl"] is not None or pnl(policy) <= -policy["drawdown_cap"]:
            raise RequestError("Recover the market shock before resuming execution.", 409)
        policy.update(halted=False, halt_reason="")
        message = "Executive resumed simulated execution."
    write_policy(database, policy)
    audit(database, "Governance", f"Execution {'halted' if action == 'halt' else 'resumed'}",
          ACTORS[actor], "Execution Gate", reason)
    return {"message": message}
