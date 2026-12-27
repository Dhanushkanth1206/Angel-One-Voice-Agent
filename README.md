# Angel One Voice Agent 🎙️📈

Talk to your market. Ask things like:

| Say… | What happens |
|---|---|
| "What's the Nifty at?" / "Infosys price?" | Live price over the Angel One websocket (REST fallback when market is closed) |
| "TCS VWAP?" | Exchange VWAP (average traded price) from the live feed, or computed from 5-min candles |
| "10, 50 and 200 EMA of Infosys" | EMAs from daily candles (say "on the 15 minute chart" for other timeframes) |
| "Yesterday's close for TCS?" | Close of the last completed session |
| "Buy one Infosys" | Reads the order back, waits for your spoken **yes**, then places it |

Built with **LiveKit Agents** (voice) + **LangChain + Groq** (brain) + **Angel One SmartAPI** (data/orders).
Same architecture as the Lauki sample — minus the RAG/Qdrant parts, so it installs much faster.

---

## ⚠️ Read before using real money

* Orders are **simulated by default** (`DRY_RUN=true`). Nothing is sent to Angel One until you set `DRY_RUN=false`.
* Since **1 April 2026**, Angel One only accepts API *order* requests from a **registered static IPv4**. Prices, websocket and history work from any network; **orders do not**. Register the IP of the machine running the agent in your SmartAPI app (smartapi.angelone.in → your app → Primary Static IP). Check Angel One's SmartAPI forum for current rules.
* Safety rails (edit in `.env`): `MAX_ORDER_QTY`, `MAX_ORDER_VALUE_INR`.
* Two-step orders: `prepare_order` → you say "yes" → `confirm_order`. Code refuses to confirm unless you spoke *after* the order was prepared.
* Speech recognition can mishear ("buy one" vs "buy nine"). Always listen to the read-back before saying yes.
* Educational software, not financial advice. You are responsible for every order.

---



## 🎬 Project Demo Videos

### 1. Live Stock Price & Market Analysis

Watch the voice agent retrieve live stock prices, VWAP, EMA and previous closing prices using voice commands.

[https://github.com/user-attachments/assets/75af4941-b060-4685-9b62-73c8c5cc719f]

### 2. Voice-Based Stock Order Execution

Watch the voice agent prepare a stock order, read back the order details, wait for spoken confirmation, and execute the order.

[https://github.com/user-attachments/assets/fa5665ba-d591-4ce1-87b8-cd0dd9638ded]

---

## Step-by-step setup

### 1. Prerequisites
* Python **3.12+** and [`uv`](https://docs.astral.sh/uv/) (`pip install uv`) — or plain `pip`
* A microphone + speakers (for `console` mode)

### 2. Get your keys
1. **LiveKit Cloud** — https://cloud.livekit.io → create a project → copy *URL, API Key, API Secret*.
2. **Groq** — https://console.groq.com/keys → create a key.
3. **Angel One SmartAPI** — https://smartapi.angelone.in → *Sign up / My Profile → Create an App* ("Trading APIs") → copy the **API Key**.
   * For order placement, create the app with your **static IP** (see warning above).

### 3. Enable TOTP and copy its secret
The agent logs in automatically, so it needs the TOTP *secret* (the long text), not the 6-digit code.
1. Open https://smartapi.angelone.in/enable-totp and log in.
2. Click the **text/secret key** shown next to the QR code (something like `ABCD EFGH IJKL …`).
3. Also scan the QR with Google Authenticator as a backup.
4. Put the secret in `ANGEL_TOTP_SECRET`.

### 4. Install
```bash
cd angel-voice-agent
uv sync                 # or: python -m venv .venv && source .venv/bin/activate && pip install -e .
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 5. Configure
```bash
cp .env.example .env     # Windows: copy .env.example .env
```
Fill in every value. Leave `DRY_RUN=true`.

### 6. Test Angel One without voice (do this first!)
```bash
python check_setup.py infosys
```
You should see login OK, websocket connected, prices, VWAP, EMAs, previous close, and a *practice* order.
If login fails: check client code, **PIN** (your 4-digit login PIN, not your password), and TOTP secret.

### 7. Run the voice agent
```bash
python -m voice_agent.main download-files   # first time only (voice activity / turn detector models)
python -m voice_agent.main console          # talk through your laptop mic
```
Try: *"What's Nifty at?"*, *"Infosys VWAP and 50 EMA"*, *"TCS yesterday's close"*, *"Buy one Infosys"* → *"Yes."*

Other modes: `python -m voice_agent.main dev` and open the LiveKit Agents Playground to talk from a browser.

### 8. Going live (only after testing)
1. Make sure your machine's public IPv4 is registered as the static IP on your SmartAPI app.
2. Set `DRY_RUN=false` in `.env`, restart, and test with **one** share of a cheap stock.
3. Orders use `DEFAULT_PRODUCT_TYPE=DELIVERY` (CNC). Use `INTRADAY` for MIS.

---

## Project layout
```
config.py                  settings from .env
voice_agent/main.py        LiveKit voice pipeline (STT → LangChain agent → TTS)
trading_agent/
  tools.py                 LangChain tools, system prompt, agent graph
  market.py                prices, candles, EMA/VWAP, order placement
  angel.py                 TOTP login, symbol lookup ("infosys" → INFY-EQ)
  stream.py                SmartWebSocketV2 live feed (background thread)
  indicators.py            pure EMA / VWAP / previous-close maths
  state.py                 user-turn counter for the order-confirmation guard
check_setup.py             voice-free end-to-end test
tests/                     offline unit tests (pytest)
```

## Notes & customising
* **Add stocks you say often:** edit `ALIASES` in `trading_agent/angel.py` (any NSE ticker also works by name).
* **EMA accuracy:** computed with the standard recursive EMA on Angel One candles, including today's in-progress candle. Tiny differences versus TradingView/Chartink are normal (different seeding/data).
* **VWAP:** live uses the exchange's average traded price; after hours it's computed from the last session's 5-minute candles. Indices have no volume, so no VWAP.
* **Daily logout:** Angel One logs sessions out around midnight; the agent re-logs in automatically.
* **Market closed:** you'll get the last available price; the agent says so.
* **Costs:** LiveKit inference (STT/TTS) and Groq usage count against your plans.
* Run tests: `pytest -q tests`

Built from the structure of the Lauki voice-agent sample (LiveKit + LangChain + Groq).
