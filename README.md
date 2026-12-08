# PEYTN PICKS — website starter

A Next.js frontend + FastAPI backend scaffold for the PEYTN PICKS Bitcoin/Kalshi paper-research app.

## Included
- Responsive dark PEYTN PICKS dashboard and navigation.
- Dedicated Bitcoin desk with live BTC price, Kalshi strike, YES/NO bid/ask quotes, countdown, chart, indicator breakdown, and an experimental WAIT / ENTRY WINDOW / SKIP paper-timing panel.
- Dedicated Results page with W/L, win rate, pending calls, and full saved prediction history.
- Entry panel adds heuristic LOW / MODERATE / HIGH confidence, a fixed paper-contract sell target (+$0.05 from the recorded ask), current sell-side bid, paper exit status, and a maximum 3-minute reassessment window. Paper plans are stored per market so the target does not drift on refresh.
- Overview highlights the live model signal and the most recent paper calls.
- Live Coinbase BTC ticker/candles and public Kalshi KXBTC15M market data.
- The existing EMA 9/21, RSI 14, momentum voting logic, UP/DOWN/HOLD paper calls, SQLite history and explicit YES/NO result grading are ported into the API.
- Results summary with W/L, pending, HOLD, and resolved-call accuracy.
- Sports, membership, sign-in and member-dashboard foundations, clearly marked as not connected.
- Original uploaded Streamlit app preserved unchanged at `legacy/streamlit_app_original.py`.

## Run locally
Requires Node.js 20+ and Python 3.11+.

Terminal 1:
```bash
cd api
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Terminal 2:
```bash
cd web
npm install
npm run dev
```
Open http://localhost:3000. Next.js proxies `/api/*` to FastAPI at port 8000.

## Existing database
Your uploaded Python source uses `peytn_picks.db` beside `app.py`, but the database itself was not included. If you have it, copy it to `api/data/peytn_picks.db` before first startup. The API uses the existing `kalshi_predictions` table and does not alter the legacy Polymarket `predictions` table. Back up the database before migrating/deploying.

## Not connected yet
Authentication, password reset, payments/subscriptions, member access rules, sports data/odds, sports picks, email alerts, referral tracking, affiliate payouts, admin controls, hosting/domain, secrets, monitoring and backups need provider choices and credentials. This scaffold does not invent sports picks, subscriber status, or performance.

## Important
Paper research only. No Kalshi account connection, order placement or automatic betting. UP/DOWN/HOLD and WAIT / ENTRY WINDOW / SKIP are experimental paper labels, not probabilities, buy/sell instructions, guarantees, or profit measures. The entry timing thresholds, confidence labels, +$0.05 contract target, and 3-minute maximum hold are unvalidated experimental paper assumptions. Confidence is not a calibrated probability; the time is a maximum reassessment window, not a forecast of when the target will be reached. Evaluate a sufficiently large paper-only sample before considering any real-world use. Accuracy is only the share of resolved directional paper calls that matched Kalshi's final result.
