from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def candles_to_dataframe(candles: List[Dict[str, Any]], closed_only: bool = True) -> pd.DataFrame:
    """Convert raw Binance kline dicts into a DataFrame. Optionally drops the last incomplete candle."""
    if not candles:
        return pd.DataFrame()
    df = pd.DataFrame(candles)
    if closed_only and len(df) > 1:
        # Drop the most recent candle if it's still forming (prevents look-ahead / incomplete candle bias)
        df = df.iloc[:-1].copy()
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)
    return df.reset_index(drop=True)


def compute_indicators(df: pd.DataFrame, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute EMA 9/21/50, RSI 14, MACD(12,26,9), ATR 14, Volume MA 20, S/R, price action & volatility."""
    if df.empty or len(df) < 55:
        raise ValueError("Insufficient closed candles (need at least 55) to compute indicators.")

    cfg = config or {}
    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    ema_fast = close.ewm(span=int(cfg.get("ema_fast", 9)), adjust=False).mean()
    ema_mid = close.ewm(span=int(cfg.get("ema_mid", 21)), adjust=False).mean()
    ema_slow = close.ewm(span=int(cfg.get("ema_slow", 50)), adjust=False).mean()

    # RSI 14 (Wilder's smoothing)
    rsi_period = int(cfg.get("rsi_period", 14))
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / rsi_period, min_periods=rsi_period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / rsi_period, min_periods=rsi_period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.fillna(50.0)

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=int(cfg.get("macd_fast", 12)), adjust=False).mean()
    ema26 = close.ewm(span=int(cfg.get("macd_slow", 26)), adjust=False).mean()
    macd_line = ema12 - ema26
    macd_signal = macd_line.ewm(span=int(cfg.get("macd_signal", 9)), adjust=False).mean()
    macd_hist = macd_line - macd_signal

    # ATR 14
    atr_period = int(cfg.get("atr_period", 14))
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1.0 / atr_period, min_periods=atr_period, adjust=False).mean()

    # Volume MA 20
    vol_period = int(cfg.get("volume_ma_period", 20))
    vol_ma20 = volume.rolling(window=vol_period).mean()

    # Support & Resistance (last 30 closed candles swing low/high)
    recent = df.tail(30)
    support = float(recent["low"].min())
    resistance = float(recent["high"].max())

    last_close = float(close.iloc[-1])
    last_open = float(df["open"].iloc[-1])
    last_atr = float(atr.iloc[-1])
    atr_pct = (last_atr / last_close * 100.0) if last_close > 0 else 0.0
    last_vol = float(volume.iloc[-1])
    last_vol_ma = float(vol_ma20.iloc[-1]) if not np.isnan(vol_ma20.iloc[-1]) else last_vol
    volume_ratio = (last_vol / last_vol_ma) if last_vol_ma > 0 else 1.0

    # Price action candle body
    candle_range = float(high.iloc[-1] - low.iloc[-1])
    body = abs(last_close - last_open)
    candle_direction = "BULLISH" if last_close > last_open else ("BEARISH" if last_close < last_open else "DOJI")

    return {
        "open": last_open,
        "high": float(high.iloc[-1]),
        "low": float(low.iloc[-1]),
        "close": last_close,
        "volume": last_vol,
        "open_time": int(df["open_time"].iloc[-1]),
        "close_time": int(df["close_time"].iloc[-1]),
        "ema_9": round(float(ema_fast.iloc[-1]), 6),
        "ema_21": round(float(ema_mid.iloc[-1]), 6),
        "ema_50": round(float(ema_slow.iloc[-1]), 6),
        "rsi_14": round(float(rsi.iloc[-1]), 2),
        "macd_line": round(float(macd_line.iloc[-1]), 6),
        "macd_signal": round(float(macd_signal.iloc[-1]), 6),
        "macd_hist": round(float(macd_hist.iloc[-1]), 6),
        "macd_hist_prev": round(float(macd_hist.iloc[-2]), 6),
        "atr_14": round(last_atr, 6),
        "atr_pct": round(atr_pct, 4),
        "volume_ma_20": round(last_vol_ma, 4),
        "volume_ratio": round(volume_ratio, 3),
        "support": round(support, 6),
        "resistance": round(resistance, 6),
        "candle_direction": candle_direction,
        "body_to_range": round((body / candle_range) if candle_range > 0 else 0.0, 3),
    }
