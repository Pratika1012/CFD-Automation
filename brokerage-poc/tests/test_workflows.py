"""Exercise the demo through its normal HTTP entry points using temporary databases."""

import csv
import io
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PROJECT = Path(__file__).resolve().parents[1]


class Workflows(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.process = None
        self.addCleanup(self.stop_server)
        self.start_server()

    def start_server(self):
        with socket.socket() as local_socket:
            local_socket.bind(("127.0.0.1", 0))
            port = local_socket.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}"
        log = self.directory / "server.log"
        with log.open("ab") as output:
            self.process = subprocess.Popen(
                [sys.executable, "-u", str(PROJECT / "run.py"), "--port", str(port),
                 "--db", str(self.directory / "demo.sqlite3")],
                cwd=PROJECT, stdout=output, stderr=subprocess.STDOUT,
            )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.process.poll() is None:
            try:
                self.state()
                return
            except URLError:
                time.sleep(0.05)
        self.fail(f"Demo server did not become ready.\n{log.read_text(errors='replace')}")

    def stop_server(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)

    def request(self, path, body=None, actor="operator", expected=None):
        headers = {"X-Demo-Actor": actor}
        if body is not None:
            headers["Content-Type"] = "application/json"
        value = json.dumps(body).encode() if body is not None else None
        request = Request(self.base_url + path, data=value, headers=headers)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            self.assertIn(response.status, expected or range(200, 300), (path, raw[:500]))
            return response.headers, raw

    def change(self, endpoint, body, actor="operator", expected=None):
        statuses = (expected,) if expected is not None else None
        _, raw = self.request(f"/api/{endpoint}", body, actor, statuses)
        return json.loads(raw)

    def state(self):
        return json.loads(self.request("/api/state")[1])

    def order(self, client, symbol, side, lots, route, actor="operator"):
        result = self.change("orders", {"client_id": client, "symbol": symbol, "side": side, "lots": lots}, actor)
        self.assertEqual(result["route"], route)
        self.assertEqual(result["status"], "Rejected" if route == "Blocked" else "Filled")
        return result

    @staticmethod
    def row(snapshot, table, identifier):
        return next(item for item in snapshot[table] if item["id"] == identifier)

    def test_routes_against_seeded_positions(self):
        initial = self.state()
        self.assertEqual({row["route"] for row in initial["orders"]}, {"A-Book", "B-Book", "LP Netting"})
        self.assertEqual(len(initial["metrics"]["chart"]), 30)
        internal = self.order("CL-1001", "EURUSD", "buy", 0.25, "B-Book")
        external = self.order("CL-1002", "NAS100", "buy", 1.0, "A-Book")
        netted = self.order("CL-1002", "EURUSD", "sell", 1.0, "LP Netting")
        self.assertEqual(netted["venue"], "Atlas Liquidity")
        self.assertIn("existing EURUSD exposure", netted["reason"])
        snapshot = self.state()
        self.assertEqual(len(snapshot["orders"]), len(initial["orders"]) + 3)
        self.assertTrue({internal["id"], external["id"], netted["id"]} <= {row["entity_id"] for row in snapshot["audit"]})
        self.change("orders", {"client_id": "CL-1001", "symbol": "EURUSD", "side": "buy", "lots": 0.001}, expected=400)

    def test_market_halt_requires_explicit_executive_resume(self):
        chart = self.state()["metrics"]["chart"]
        self.change("controls", {"action": "halt", "reason": "Operator cannot halt"}, expected=403)
        self.change("scenarios", {"scenario": "market_shock"})
        shocked = self.state()
        self.assertTrue(shocked["policy"]["halted"])
        self.assertLessEqual(shocked["metrics"]["daily_pnl"], -shocked["policy"]["drawdown_cap"])
        self.assertEqual(shocked["metrics"]["chart"][:-1], chart[:-1])
        self.assertTrue(shocked["analytics"]["weekly"]["conflicts"])
        self.assertIn("Automatic execution halt", {row["action"] for row in shocked["audit"]})
        blocked = self.order("CL-1001", "EURUSD", "buy", 0.25, "Blocked")
        self.assertIn("halted", blocked["reason"])
        resume = {"action": "resume", "reason": "Risk desks verified recovery"}
        self.change("controls", resume, "executive", expected=409)
        self.change("scenarios", {"scenario": "recover"})
        self.assertTrue(self.state()["policy"]["halted"])
        self.change("controls", resume, "reviewer", expected=403)
        self.change("controls", resume, "executive")
        self.assertFalse(self.state()["policy"]["halted"])
        self.order("CL-1001", "EURUSD", "buy", 0.25, "B-Book")
        self.change("controls", {"action": "halt", "reason": "Executive demo halt"}, "executive")
        self.assertTrue(self.state()["policy"]["halted"])
        self.change("controls", resume, "executive")

    def test_primary_venue_outage_fails_over(self):
        self.change("scenarios", {"scenario": "venue_outage"})
        venues = self.state()["venues"]
        self.assertEqual([venue["status"] for venue in venues], ["Offline", "Online"])
        routed = self.order("CL-1002", "NAS100", "buy", 1, "A-Book")
        self.assertEqual(routed["venue"], "Meridian Markets")
        self.change("scenarios", {"scenario": "recover"})
        restored = self.order("CL-1002", "NAS100", "buy", 1, "A-Book")
        self.assertEqual(restored["venue"], "Atlas Liquidity")

    def test_kyc_gates_orders_and_funding(self):
        new_client = "CL-1004"
        self.order(new_client, "EURUSD", "buy", 0.25, "Blocked")
        deposit = {"client_id": new_client, "direction": "deposit", "amount": 1000}
        self.assertEqual(self.change("payments", deposit)["status"], "Declined")

        case = self.change("kyc", {"client_id": new_client, "document_type": "Passport", "scenario": "clean"})
        endpoint = f"kyc/{case['id']}"
        self.change(endpoint, {"decision": "approve"}, expected=403)
        self.assertEqual(self.change(endpoint, {"decision": "approve"}, "reviewer")["status"], "Approved")
        self.change(endpoint, {"decision": "approve"}, "reviewer", expected=409)
        self.assertEqual(self.change("payments", deposit)["status"], "Settled")
        self.order(new_client, "EURUSD", "buy", 0.25, "B-Book")
        withdrawal = {"client_id": new_client, "direction": "withdrawal", "amount": 1001}
        self.assertEqual(self.change("payments", withdrawal)["status"], "Declined")
        self.assertEqual(self.change("payments", withdrawal | {"amount": 250})["status"], "Settled")
        self.assertEqual(self.row(self.state(), "clients", new_client)["balance"], 750)

        flagged = self.change("kyc", {"client_id": "CL-1005", "document_type": "National ID", "scenario": "watchlist"})
        endpoint = f"kyc/{flagged['id']}"
        self.change(endpoint, {"decision": "approve"}, "reviewer", expected=409)
        self.assertEqual(self.change(endpoint, {"decision": "escalate"}, "reviewer")["status"], "Escalated")
        self.change(endpoint, {"decision": "reject"}, "reviewer", expected=403)
        self.assertEqual(self.change(endpoint, {"decision": "reject"}, "executive")["status"], "Rejected")
        self.assertEqual(self.row(self.state(), "clients", "CL-1005")["kyc"], "Review Required")

    def test_multilingual_support_and_coach_consent(self):
        ticket = self.change("tickets", {"client_id": "CL-1001", "language": "ar", "category": "onboarding",
                                         "message": "مساعدة في فتح الحساب"})
        self.assertIn("مرحبًا", self.row(self.state(), "tickets", ticket["id"])["draft"])
        endpoint = f"tickets/{ticket['id']}"
        self.change(endpoint, {"decision": "approve"}, expected=403)
        self.assertEqual(self.change(endpoint, {"decision": "escalate"}, "reviewer")["status"], "Escalated")
        self.change(endpoint, {"decision": "approve"}, "reviewer", expected=403)
        reply = "شكرًا. راجع قسم الحساب التجريبي."
        self.assertEqual(self.change(endpoint, {"decision": "approve", "reply": reply}, "executive")["status"], "Approved")
        self.assertEqual(self.row(self.state(), "tickets", ticket["id"])["draft"], reply)

        count = len(self.state()["coach"])
        alert = {"client_id": "CL-1003", "signal": "loss_streak"}
        self.assertEqual(self.change("coach", alert)["status"], "Blocked")
        self.assertEqual(len(self.state()["coach"]), count)
        self.assertEqual(self.change("coach", alert | {"client_id": "CL-1001"})["status"], "Generated")
        snapshot = self.state()
        self.assertEqual(len(snapshot["coach"]), count + 1)
        self.assertIn("Consent gate blocked alert", {row["action"] for row in snapshot["audit"]})

    def test_approval_download_persistence_and_reset(self):
        initial = self.state()
        self.assertTrue(any("1 pending offer" in action for action in initial["analytics"]["weekly"]["actions"]))
        proposal = self.change("approvals", {"kind": "policy", "value": {"max_b_lots": 1.5},
                                              "reason": "Test the approved routing threshold."})
        endpoint = f"approvals/{proposal['id']}"
        self.assertEqual(self.state()["policy"]["max_b_lots"], 1.0)
        self.order("CL-1001", "NAS100", "buy", 1.2, "A-Book")
        self.change(endpoint, {"decision": "approve"}, "reviewer", expected=403)
        self.assertEqual(self.change(endpoint, {"decision": "approve"}, "executive")["status"], "Approved")
        routed = self.order("CL-1001", "NAS100", "buy", 1.2, "B-Book")
        self.change(endpoint, {"decision": "approve"}, "executive", expected=409)
        offer = next(item for item in initial["approvals"] if item["kind"] == "offer")
        self.assertEqual(self.change(f"approvals/{offer['id']}", {"decision": "reject"}, "executive")["status"], "Rejected")

        saved = self.state()
        self.assertEqual(saved["policy"]["version"], initial["policy"]["version"] + 1)
        self.assertFalse(any("1 pending offer" in action for action in saved["analytics"]["weekly"]["actions"]))
        self.stop_server()
        self.start_server()
        reopened = self.state()
        for key in ("policy", "orders", "approvals", "audit"):
            self.assertEqual(reopened[key], saved[key])

        for export, id_field, expected_id in (("orders.csv", "id", routed["id"]),
                                              ("audit.csv", "entity_id", proposal["id"])):
            headers, raw = self.request(f"/api/export/{export}")
            self.assertIn(export, headers["Content-Disposition"])
            rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
            self.assertIn(expected_id, {row[id_field] for row in rows})
        headers, brief = self.request("/api/export/brief.md")
        self.assertIn("weekly-executive-brief.md", headers["Content-Disposition"])
        self.assertIn(b"# Weekly Executive Brief", brief)
        self.assertIn(b"SQLite orders", brief)
        self.assertEqual(self.state()["audit"], saved["audit"])

        self.change("reset", {})
        reset = self.state()
        self.assertEqual(reset["policy"], initial["policy"])
        self.assertEqual(len(reset["orders"]), len(initial["orders"]))


if __name__ == "__main__":
    unittest.main()
