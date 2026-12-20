# QuorumTrade AI — Multi-AI Unanimous Automated Crypto Spot Trading Platform

> **Disclaimer:** Automated cryptocurrency trading carries substantial financial risk. This platform never promises or guarantees profits. Live auto-trading is disabled by default; Paper Trading is the default mode. India-based users must independently verify applicable legal, regulatory, VDA tax (30% + 1% TDS), and reporting requirements before live trading.

## Core Architecture
- **4/4 Unanimous AI Consensus Engine**: Independently queries Google Gemini, DeepSeek, OpenAI GPT, and Anthropic Claude on the exact same closed-candle market snapshot. **Only 4/4 agreement (BUY or SELL) is passed to Strategy & Risk.** Any disagreement, timeout, invalid JSON, or `NO_TRADE` results in `NO_TRADE`.
- **Technical Strategy Engine**: 1m primary + 5m/15m higher-timeframe confirmation using EMA (9, 21, 50), RSI (14), MACD (12, 26, 9), ATR (14), Volume MA (20), Support/Resistance, and net R:R >= 1.5 after estimated fees and slippage.
- **Independent Risk Management Engine**: Operates independently of AI providers. Enforces INR-denominated capital limits, position sizing from actual stop-loss distance, daily/weekly/monthly loss limits, max concurrent positions, max daily trades, and exchange filter validation.
- **Binance Spot Only**: Supports Spot REST & WebSocket (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, and configurable pairs). No futures, no margin, no leverage, no shorting, and withdrawal permissions are strictly rejected.
- **Continuous Worker (`backend/app/worker/engine.py`)**: Executes the 20-step trade workflow outside Vercel serverless functions.

---

## 1. Installation & Local Development

### Backend (FastAPI + Worker)
```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

Start the API server:
```bash
uvicorn app.main:app --reload --port 8000
```

Start the continuous trading worker (in a separate terminal):
```bash
python -m app.worker.engine
```

### Frontend (Next.js + TypeScript + Tailwind CSS)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

---

## 2. Environment Variables
Copy `.env.example` to `backend/.env` and `frontend/.env.local`:
- `APP_NAME` / `NEXT_PUBLIC_APP_NAME`: Configurable project branding (default: `QuorumTrade AI`).
- `SECRET_KEY`: Random 64+ character JWT signing secret.
- `ENCRYPTION_KEY`: Fernet key for encrypting stored AI & Binance API keys:
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- `DATABASE_URL`: Neon PostgreSQL connection string (`postgresql://...`). Defaults to local SQLite (`sqlite:///./quorumtrade_dev.db`) for quick local testing.
- `NEXT_PUBLIC_API_URL`: Backend API URL (`http://localhost:8000` locally).

---

## 3. Database Setup (Neon PostgreSQL + Alembic)
1. Create a PostgreSQL database on [Neon](https://neon.tech) and set `DATABASE_URL` in `backend/.env`.
2. Run Alembic migrations from `backend/`:
   ```bash
   alembic upgrade head
   ```

---

## 4. AI Provider & Binance Spot Setup
1. Register/Log in at `http://localhost:3000/register`.
2. Go to **AI Config (`/ai-config`)** and enter encrypted API keys for **Gemini**, **DeepSeek**, **OpenAI**, and **Anthropic**, then click **Test Connection** on each.
3. Go to **Binance API (`/binance`)**:
   - Start with **Binance Spot Testnet** (`testnet.binance.vision`).
   - For Live Spot API keys, **disable Withdrawals, Futures, and Margin**, enable **Spot Trading only**, and enable **IP Access Restrictions**.
4. Configure capital (INR), USDT/INR rate, and risk limits in **Trading Settings** and **Risk Management**.

---

## 5. Deployment
- **Frontend (Vercel)**: Deploy `frontend/` to Vercel with `NEXT_PUBLIC_API_URL` pointing to your Render/Railway backend URL and `NEXT_PUBLIC_APP_NAME` set to your desired brand name.
- **Backend + Continuous Worker (Render / Railway / VPS)**: Use `render.yaml` to deploy both the FastAPI web service and the continuously running `python -m app.worker.engine` background worker.

---

## 6. Running Tests
```bash
cd backend
pytest -v
```

---

## 7. Security & Troubleshooting
- API keys are encrypted at rest using Fernet (`ENCRYPTION_KEY`) and never returned to the frontend or logged.
- If `live` activation is blocked, verify that all 4 AIs are configured, a Binance Live Spot key with withdrawals disabled is connected, and all safety checkboxes are confirmed.
- If the worker reports stale market data, verify outbound HTTPS/WSS access to `api.binance.com` / `stream.binance.com`.
