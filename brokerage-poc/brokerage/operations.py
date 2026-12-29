"""Mock onboarding, payments, support and consent-based behavioral alerts."""

from __future__ import annotations

import json

from .execution import enforce_cap, verification
from .fixtures import CLIENTS
from .storage import audit, get_policy, identifier, insert, timestamp, write_policy
from .validation import ACTORS, RequestError, choice, clean_text, client_id, number, permit, record

STARTING_BALANCES = {"CL-1001": 8_300, "CL-1002": 18_250, "CL-1003": 5_450, "CL-1004": 0, "CL-1005": 7_960}

KYC_SCENARIOS = {
    "clean": (98, [], "Name and validity match the synthetic profile."),
    "expired": (94, ["Document expired"], "The sample document is past its validity date."),
    "name_mismatch": (91, ["Profile name differs"], "The sample name differs from the account profile."),
    "watchlist": (87, ["Synthetic screening match"], "A match in the fixture dataset requires manual review."),
}
KYC_ALIASES = {"clear": "clean", "standard": "clean", "expired_document": "expired", "mismatch": "name_mismatch",
               "watchlist_match": "watchlist", "screening_match": "watchlist", "risk_match": "watchlist"}

LANGUAGES = {"en": "English", "es": "Spanish", "ar": "Arabic", "hi": "Hindi", "fr": "French"}
DRAFTS = {
    "en": ("Hello, {name}. Thank you for contacting us about {category}. Please check the relevant section in your demo account. We can review the reference together if you share it through the secure support channel."),
    "es": ("Hola, {name}. Gracias por contactarnos. Consulta la sección correspondiente en tu cuenta de demostración. Podemos revisar la referencia contigo por el canal seguro de atención."),
    "ar": ("مرحبًا {name}. شكرًا لتواصلك معنا. يرجى مراجعة القسم المعني في حسابك التجريبي. يمكننا مراجعة المرجع معك عبر قناة الدعم الآمنة."),
    "hi": ("नमस्ते {name}। संपर्क करने के लिए धन्यवाद। कृपया अपने डेमो खाते में संबंधित अनुभाग देखें। हम सुरक्षित सहायता चैनल पर आपके साथ संदर्भ की समीक्षा कर सकते हैं।"),
    "fr": ("Bonjour {name}. Merci de nous avoir contactés. Consultez la section correspondante de votre compte de démonstration. Nous pouvons examiner la référence avec vous via le canal d’assistance sécurisé."),
}

SIGNALS = {
    "rapid_trading": "Several orders arrived in a short window. Consider a pause to review your activity and your personal limits.",
    "loss_streak": "Recent activity shows several consecutive simulated losses. Take time to review your activity and your personal limits.",
    "spend_limit": "Your simulated activity is approaching the personal limit set on this demo account. Check the limits in your account before continuing.",
}
SIGNAL_ALIASES = {"rapid_orders": "rapid_trading", "overtrading": "rapid_trading", "rapid_activity": "rapid_trading",
                  "consecutive_losses": "loss_streak", "frequency_spike": "rapid_trading",
                  "limit_near": "spend_limit", "approaching_limit": "spend_limit"}

POLICY_RANGES = {"max_b_lots": (0.01, 25), "default_exposure_cap": (1_000, 5_000_000),
                 "drawdown_cap": (500, 1_000_000)}
POLICY_LABELS = {"max_b_lots": "B-Book lot threshold", "default_exposure_cap": "Per-symbol exposure cap",
                 "drawdown_cap": "Daily drawdown cap"}


def balance(database, client: str) -> float:
    net = database.execute(
        """SELECT COALESCE(SUM(CASE direction WHEN 'Deposit' THEN amount ELSE -amount END), 0)
             FROM payments WHERE client_id = ? AND status = 'Settled'""", (client,),
    ).fetchone()[0]
    return round(STARTING_BALANCES[client] + net, 2)


def payment(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    client = client_id(data)
    direction = choice(data, "direction", {"deposit", "withdrawal", "withdraw"})
    direction = "Deposit" if direction == "deposit" else "Withdrawal"
    amount = number(data.get("amount"), "Amount", 1, 100_000)
    status = "Settled"
    reason = "The sandbox rail recorded the movement."
    if verification(database, client) != "Verified":
        status, reason = "Declined", "Client verification is required for simulated funding."
    elif direction == "Withdrawal" and amount > balance(database, client):
        status, reason = "Declined", "The demo balance is lower than the requested withdrawal."
    payment_id = insert(database, "payments", client_id=client, direction=direction, amount=amount,
                        status=status, rail="Sandbox Banking Rail", created_at=timestamp())
    audit(database, "Payments", f"{direction} {status.lower()}", "Demo Payment Gateway", payment_id,
          f"{client} · USD {amount:,.2f}. {reason}")
    return {"message": f"{payment_id} {status.lower()}. {reason}", "id": payment_id, "status": status}


def create_kyc(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    client = client_id(data)
    document = clean_text(data.get("document_type"), "Document type", limit=80).replace("_", " ")
    scenario = choice(data, "scenario", {*KYC_SCENARIOS, *KYC_ALIASES})
    scenario = KYC_ALIASES.get(scenario, scenario)
    confidence, flags, summary = KYC_SCENARIOS[scenario]
    case_id = insert(database, "kyc", client_id=client, document_type=document, scenario=scenario,
                     confidence=confidence, flags=json.dumps(flags), status="Pending", summary=summary,
                     created_at=timestamp())
    audit(database, "Operations", "KYC review queued", "Document Extractor", case_id, summary)
    return {"message": f"{case_id} queued for human review. {summary}", "id": case_id}


def review_kyc(database, reference: str, data: dict, actor: str) -> dict:
    permit(actor, "reviewer", "executive")
    case = record(database, "kyc", reference)
    decision = choice(data, "decision", {"approve", "reject", "escalate"})
    if case["status"] not in {"Pending", "Escalated"}:
        raise RequestError("This KYC case has already been decided.", 409)
    if decision == "escalate" and case["status"] == "Escalated":
        raise RequestError("This KYC case has already been escalated.", 409)
    if case["status"] == "Escalated":
        permit(actor, "executive")
    if decision == "approve" and json.loads(case["flags"]):
        raise RequestError("A flagged sample requires a fresh clean verification case. You can reject or escalate this case.", 409)
    if decision != "escalate":
        newer_case = database.execute(
            "SELECT 1 FROM kyc WHERE client_id = ? AND id > ? AND status IN ('Approved', 'Rejected')",
            (case["client_id"], case["id"]),
        ).fetchone()
        if newer_case:
            raise RequestError("A newer verification case has already been decided for this account.", 409)
    status = {"approve": "Approved", "reject": "Rejected", "escalate": "Escalated"}[decision]
    database.execute("UPDATE kyc SET status = ?, reviewer = ? WHERE id = ?", (status, ACTORS[actor], case["id"]))
    case_id = identifier("kyc", case["id"])
    audit(database, "Operations", f"KYC {status.lower()}", ACTORS[actor], case_id,
          f"{case['client_id']} · {case['document_type']}")
    return {"message": f"{case_id} {status.lower()}.", "id": case_id, "status": status}


def create_ticket(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    client = client_id(data)
    category = clean_text(data.get("category"), "Category", limit=40).replace("_", " ").title()
    message = clean_text(data.get("message"), "Client message", limit=1_200)
    language_aliases = {value.lower(): key for key, value in LANGUAGES.items()}
    language = choice(data, "language", {*LANGUAGES, *language_aliases})
    language = language_aliases.get(language, language)
    first_name = CLIENTS[client]["name"].split()[0]
    draft = DRAFTS[language].format(name=first_name, category=category.lower())
    ticket_id = insert(database, "tickets", client_id=client, language=LANGUAGES[language], category=category,
                       message=message, draft=draft, status="Pending", created_at=timestamp())
    audit(database, "Operations", "Support draft queued", "Support Draft Assistant", ticket_id,
          f"{LANGUAGES[language]} {category.lower()} draft prepared for review.")
    return {"message": f"{ticket_id} queued for human review.", "id": ticket_id}


def review_ticket(database, reference: str, data: dict, actor: str) -> dict:
    permit(actor, "reviewer", "executive")
    ticket = record(database, "tickets", reference)
    decision = choice(data, "decision", {"approve", "escalate"})
    if ticket["status"] == "Approved":
        raise RequestError("This support draft has already been approved.", 409)
    if ticket["status"] == "Escalated":
        if decision == "escalate":
            raise RequestError("This support draft has already been escalated.", 409)
        permit(actor, "executive")
    reply = clean_text(data.get("reply"), "Reply", limit=1_800, required=False) or ticket["draft"]
    status = "Approved" if decision == "approve" else "Escalated"
    database.execute("UPDATE tickets SET status = ?, reviewer = ?, draft = ? WHERE id = ?",
                     (status, ACTORS[actor], reply, ticket["id"]))
    ticket_id = identifier("tickets", ticket["id"])
    detail = f"{ticket['language']} support reply approved in the simulator." if decision == "approve" else "Assigned to the demo executive."
    audit(database, "Operations", f"Support draft {status.lower()}", ACTORS[actor], ticket_id, detail)
    return {"message": f"{ticket_id} {status.lower()}. {detail}", "id": ticket_id, "status": status}


def coach(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    client = client_id(data)
    signal = choice(data, "signal", {*SIGNALS, *SIGNAL_ALIASES})
    signal = SIGNAL_ALIASES.get(signal, signal)
    if not CLIENTS[client]["consent"]:
        audit(database, "Coaching", "Consent gate blocked alert", "Behavior Monitor", client,
              "A synthetic event was skipped because the client has no coaching consent.")
        return {"message": "Coaching alert skipped. This demo client has no opt-in consent.", "status": "Blocked"}
    coach_id = insert(database, "coach", client_id=client, signal=signal, message=SIGNALS[signal], created_at=timestamp())
    audit(database, "Coaching", "Behavioral alert generated", "Behavior Monitor", coach_id,
          f"Opted-in {signal.replace('_', ' ')} alert prepared for {client}.")
    return {"message": f"{coach_id} generated an in-app behavioral alert.", "id": coach_id, "status": "Generated"}


def create_approval(database, data: dict, actor: str) -> dict:
    permit(actor, "operator")
    kind = choice(data, "kind", {"policy", "offer"})
    reason = clean_text(data.get("reason"), "Reason", limit=420)
    value = data.get("value")
    if kind == "policy":
        if not isinstance(value, dict) or not value or value.keys() - POLICY_RANGES.keys():
            raise RequestError("Select at least one recognized routing policy limit.")
        value = {key: number(amount, POLICY_LABELS[key], *POLICY_RANGES[key]) for key, amount in value.items()}
    else:
        value = clean_text(value, "Offer proposal", limit=250)
    approval_id = insert(database, "approvals", kind=kind, value=json.dumps(value), reason=reason,
                         status="Pending", created_at=timestamp())
    audit(database, "Governance", f"{kind.title()} approval requested", ACTORS[actor], approval_id, reason)
    return {"message": f"{approval_id} queued for executive sign-off.", "id": approval_id}


def decide_approval(database, reference: str, data: dict, actor: str) -> dict:
    permit(actor, "executive")
    approval = record(database, "approvals", reference)
    decision = choice(data, "decision", {"approve", "reject"})
    if approval["status"] != "Pending":
        raise RequestError("This approval has already been decided.", 409)
    approval_id = identifier("approvals", approval["id"])
    status = "Approved" if decision == "approve" else "Rejected"
    database.execute("UPDATE approvals SET status = ?, reviewer = ? WHERE id = ?", (status, ACTORS[actor], approval["id"]))
    detail = approval["reason"]
    if approval["kind"] == "policy" and decision == "approve":
        policy = get_policy(database)
        changes = json.loads(approval["value"])
        policy.update(changes)
        policy["version"] += 1
        enforce_cap(database, policy)
        write_policy(database, policy)
        detail = f"Policy v{policy['version']} applied. " + ", ".join(f"{POLICY_LABELS[key]} = {value:g}" for key, value in changes.items()) + "."
    audit(database, "Governance", f"{approval['kind'].title()} {status.lower()}", ACTORS[actor], approval_id, detail)
    return {"message": f"{approval_id} {status.lower()}. {detail}", "id": approval_id, "status": status}
