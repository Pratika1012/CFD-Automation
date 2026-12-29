# Meridian Brokerage Console

Meridian is an offline proof of concept for a B2B hybrid CFD brokerage. It puts simulated execution, client operations, and executive oversight in one browser workspace. All accounts, market data, venues, policies, and screening results are synthetic.

## Start the demo

Requires Python 3.10 or newer and a modern web browser. The project uses the Python standard library. It runs without package installation, API keys, platform licenses, or internet access.

**Windows** — Extract the ZIP, open its `brokerage-poc` folder, and double-click `Start-Meridian.cmd`. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) while the console window is running.

**macOS or Linux** — Open a terminal in the extracted `brokerage-poc` folder and run:

```bash
python3 run.py
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000). Press Ctrl+C in the terminal to stop the server. If port 8000 is busy, start with `--port 8080` and open [http://127.0.0.1:8080](http://127.0.0.1:8080).

The application creates `data/meridian.sqlite3` on first launch and keeps changes between sessions. Open **Demo walkthrough → Reset demo → Reset demo data** to restore the starter dataset. Use `--db path/to/demo.sqlite3` to run a separate rehearsal with its own database.

## Five-minute client walkthrough

1. **Open Overview.** Show the desk KPIs, change the P&L range, and point out the three routing paths and current alerts.
2. **Route three orders.** In **Execution → Order ticket**, use EURUSD and the **Operator** role. From a fresh reset, these inputs demonstrate the three branches. Select each new order ID in the ledger to show the reason and venue.

   | Demo client | Side | Lots | Expected route |
   | --- | --- | ---: | --- |
   | Alex Morgan | Buy | 0.25 | B-Book |
   | Priya Shah | Buy | 0.50 | A-Book |
   | Priya Shah | Sell | 0.50 | LP Netting |

3. **Rehearse a risk event.** In **Risk controls**, select **Run shock**. Return to **Execution** as Operator and submit another ticket to show the block. In **Risk controls**, select **Recover**, switch to **Executive** at the top of the app, and select **Resume execution**. The audit trail records the automatic halt, blocked attempt, and executive sign-off.
4. **Onboard and support a client.** In **Client operations**, submit a clean passport case for Noor Rahman as Operator. Switch to **Reviewer** and approve it. Noor becomes eligible for simulated orders and funding. In **Support & CRM**, create a Spanish reply draft as Operator and approve or edit it as Reviewer. **Payments** records sandbox movements, and **Trading coach** demonstrates the consent check when you try Mateo Ruiz.
5. **Review executive decisions.** In **Intelligence**, open the **Weekly Executive Brief** and expand **Evidence and data sources**. In **Risk controls**, propose a small routing threshold change as Operator. Switch to Executive to decide it and check the updated policy. In **Audit trail**, search for the change and export the events as CSV.

**Optional failover demo.** Select **Simulate outage** in Risk controls, then submit a Priya Shah EURUSD buy as Operator. The execution ledger identifies the backup liquidity provider. Select **Recover** to restore the primary venue.

## How the proof of concept works

| Layer | Implementation |
| --- | --- |
| Execution | A mock MT5 / manager gateway feeds deterministic Python routing. Eligible small orders use B-Book while within policy. Professional or larger flow uses an external liquidity provider. Eligible external flow can net existing opposite exposure at the same provider. |
| Risk and governance | Python checks verification, symbol exposure and the execution gate. The drawdown scenario can trigger an automatic halt. Only the demo Executive can manually halt or resume execution and approve policy or commercial proposals. |
| Client operations | Fixture-based document extraction, multilingual reply templates, payment simulation and opt-in behavioral coaching. Reviewers handle clean cases and drafts. Escalations go to the Executive. |
| Analytics | SQLite supplies order and operations activity to a read-only snapshot. Synthetic stress, acquisition and competitor fixtures populate the executive brief with source references and decision conflicts. |
| Interface and data | A local HTTP server serves a responsive HTML, CSS and JavaScript interface. The JSON API and downloads use the same SQLite records. |

Default demonstration policy: 1 lot B-Book threshold, USD 250,000 per-symbol internal exposure cap, and USD 12,500 simulated daily drawdown cap. These values illustrate the decision paths. Quotes, historical P&L, scenario shocks, cohort metrics and competitor observations are simulated. The role selector demonstrates workflow permissions in a single local sandbox. External execution, money movement, identity screening, and outbound communications are represented by mocks.

## Source layout

| Path | Responsibility |
| --- | --- |
| `run.py` | Local launcher and command-line options |
| `brokerage/server.py` | HTTP routes, validation boundary and static file serving |
| `brokerage/execution.py` | Routing, venue availability and risk gate |
| `brokerage/operations.py` | Client workflows and executive approvals |
| `brokerage/views.py` | Dashboard read models, analysis and exports |
| `brokerage/storage.py` | SQLite schema, transactions and seeded history |
| `brokerage/fixtures.py` | Demo data |
| `static/` | Browser application |
| `tests/` | Workflow regression checks |

Run the included checks from the project directory:

```bash
python -m unittest discover -s tests -v
```

On macOS or Linux, use `python3` if that is the command you used to launch the app.
