"""
Scanner: Trend Volume Profile & Rolling POC [BigBeluga]  ->  إشارة BULL على فريم الساعة (أسهم أمريكا)

الإشارة = نفس منطق المؤشر الأصلي:
  basis = MA(close, 25)   |   upper/lower = basis +/- ATR(50) * 1.0
  - crossover(close, upper)                     => pending = 1   (BULL)
  - close < lower  و pending > 0                => pending = -1  (BEAR)
  - الإشارة "طازة" لما pending يتحول إلى 1 على آخر شمعة مكتملة
    (لو كان BULL أصلاً ومخلصش، مفيش إشارة جديدة - زي المؤشر بالظبط)

التشغيل:   python scanner.py        ->  بيكتب docs/data.json
"""
import io
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

# ====================== الإعدادات (نفس قيم المؤشر الافتراضية) ======================
MA_TYPE = "SMA"        # SMA / EMA / WMA / HMA / RMA / VWMA
MA_LEN = 25
ATR_LEN = 50
ATR_MULT = 1.0

INTERVAL = "1h"
PERIOD = "3mo"         # تاريخ كفاية لتسخين المؤشر وحالة pending (~450 شمعة)
MAX_BARS_AGO = 3       # الصفحة بتعرض الإشارات لحد كام شمعة ورا (الافتراضي في الصفحة: 0 = آخر شمعة)

# فلاتر سيولة بسيطة عشان نتجنب الأسهم الميتة
MIN_PRICE = 2.0
MIN_AVG_HOURLY_DOLLAR_VOL = 500_000   # متوسط (سعر x حجم) لآخر 50 شمعة ساعة

# مصادر الأسهم (خليها False لو عايز تقلل الوقت)
USE_SP500 = True
USE_SP400 = True       # متوسطة الحجم
USE_NASDAQ100 = True
EXTRA_TICKERS_FILE = "tickers.txt"   # أي أسهم/ETFs إضافية، رمز في كل سطر

CHUNK = 80
OUT_FILE = os.path.join("docs", "data.json")
UNIVERSE_CACHE = "universe_cache.json"

NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (compatible; bull-scanner/1.0)"}


# ============================== المؤشر ==============================
def _wma(s: pd.Series, n: int) -> pd.Series:
    w = np.arange(1, n + 1, dtype=float)
    return s.rolling(n).apply(lambda x: np.dot(x, w) / w.sum(), raw=True)


def moving_average(close: pd.Series, volume: pd.Series, kind: str, n: int) -> np.ndarray:
    if kind == "EMA":
        out = close.ewm(span=n, adjust=False).mean()
    elif kind == "WMA":
        out = _wma(close, n)
    elif kind == "HMA":
        half = max(int(n / 2), 1)
        sq = max(int(round(math.sqrt(n))), 1)
        out = _wma(2 * _wma(close, half) - _wma(close, n), sq)
    elif kind == "RMA":
        out = pd.Series(rma(close.to_numpy(float), n), index=close.index)
    elif kind == "VWMA":
        out = (close * volume).rolling(n).sum() / volume.rolling(n).sum()
    else:  # SMA
        out = close.rolling(n).mean()
    return out.to_numpy(float)


def rma(arr: np.ndarray, n: int) -> np.ndarray:
    """Wilder RMA زي ta.rma في Pine (بيبدأ بمتوسط أول n قيمة)."""
    out = np.full(len(arr), np.nan)
    if len(arr) < n:
        return out
    out[n - 1] = np.mean(arr[:n])
    for i in range(n, len(arr)):
        out[i] = (out[i - 1] * (n - 1) + arr[i]) / n
    return out


def true_range(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    pc = np.concatenate([[np.nan], c[:-1]])
    return np.fmax(h - l, np.fmax(np.abs(h - pc), np.abs(l - pc)))


def analyze(df: pd.DataFrame, max_bars_ago: int = MAX_BARS_AGO):
    """
    df: أعمدة Open/High/Low/Close/Volume لشموع مكتملة بس.
    بيرجع dict لو في إشارة BULL لسه شغالة (حصلت من <= max_bars_ago شمعة)، غير كده None.
    """
    n = len(df)
    if n < ATR_LEN + MA_LEN + 5:
        return None

    c = df["Close"].to_numpy(float)
    h = df["High"].to_numpy(float)
    l = df["Low"].to_numpy(float)

    basis = moving_average(df["Close"], df["Volume"], MA_TYPE, MA_LEN)
    atr = rma(true_range(h, l, c), ATR_LEN)
    upper = basis + atr * ATR_MULT
    lower = basis - atr * ATR_MULT

    pending = 0
    last_bull = -1
    for i in range(1, n):
        if np.isnan(upper[i]) or np.isnan(upper[i - 1]):
            continue
        prev = pending
        if c[i] > upper[i] and c[i - 1] <= upper[i - 1]:      # ta.crossover(close, upperBand)
            pending = 1
        elif c[i] < lower[i] and pending > 0:
            pending = -1
        if pending == 1 and prev != 1:
            last_bull = i

    if pending != 1 or last_bull < 0:
        return None
    ago = n - 1 - last_bull
    if ago > max_bars_ago:
        return None

    price = float(c[-1])
    prev_close = float(c[-2])
    vol = df["Volume"].to_numpy(float)
    base_vol = np.mean(vol[-21:-1]) if n > 21 else np.nan
    rel_vol = float(vol[-1] / base_vol) if base_vol and base_vol > 0 else None

    return {
        "bars_ago": int(ago),
        "signal_time": df.index[last_bull].isoformat(),
        "price": round(price, 4),
        "signal_price": round(float(c[last_bull]), 4),
        "change_1h": round((price / prev_close - 1) * 100, 2),
        "upper": round(float(upper[-1]), 4),
        "basis": round(float(basis[-1]), 4),
        "lower": round(float(lower[-1]), 4),                  # خط إبطال الاتجاه (BEAR لو الإغلاق تحته)
        "risk_pct": round((price - float(lower[-1])) / price * 100, 2),
        "rel_vol": round(rel_vol, 2) if rel_vol is not None else None,
    }


# ============================== الأسهم ==============================
def _wiki_symbols(url: str, candidates=("Symbol", "Ticker")):
    import requests
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    for t in pd.read_html(io.StringIO(r.text)):
        for col in candidates:
            if col in t.columns:
                return [str(x) for x in t[col].dropna()]
    return []


def get_universe():
    syms = set()
    sources = []
    if USE_SP500:
        sources.append("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
    if USE_SP400:
        sources.append("https://en.wikipedia.org/wiki/List_of_S%26P_400_companies")
    if USE_NASDAQ100:
        sources.append("https://en.wikipedia.org/wiki/Nasdaq-100")

    ok = False
    for url in sources:
        try:
            got = _wiki_symbols(url)
            syms.update(got)
            ok = ok or bool(got)
        except Exception as e:
            print(f"[warn] فشل جلب {url}: {e}", file=sys.stderr)

    if ok:
        try:
            with open(UNIVERSE_CACHE, "w") as f:
                json.dump(sorted(syms), f)
        except OSError:
            pass
    elif os.path.exists(UNIVERSE_CACHE):
        with open(UNIVERSE_CACHE) as f:
            syms.update(json.load(f))
        print("[warn] استخدمت القائمة المحفوظة", file=sys.stderr)

    if os.path.exists(EXTRA_TICKERS_FILE):
        with open(EXTRA_TICKERS_FILE) as f:
            for line in f:
                s = line.split("#")[0].strip()
                if s:
                    syms.add(s)

    return sorted({s.upper().replace(".", "-") for s in syms if s})


# ============================== البيانات ==============================
def download_all(tickers):
    import yfinance as yf
    out = {}
    for i in range(0, len(tickers), CHUNK):
        chunk = tickers[i:i + CHUNK]
        data = None
        for attempt in range(3):
            try:
                data = yf.download(chunk, period=PERIOD, interval=INTERVAL, group_by="ticker",
                                   auto_adjust=False, prepost=False, threads=True, progress=False)
                break
            except Exception as e:
                print(f"[warn] محاولة {attempt + 1} فشلت: {e}", file=sys.stderr)
                time.sleep(3)
        if data is None or data.empty:
            continue
        for t in chunk:
            try:
                d = data[t] if isinstance(data.columns, pd.MultiIndex) else data
                d = d[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close", "High", "Low"])
                if not d.empty:
                    out[t] = d
            except KeyError:
                continue
        print(f"  تحميل {min(i + CHUNK, len(tickers))}/{len(tickers)}", flush=True)
    return out


def drop_incomplete_bar(df: pd.DataFrame, now_utc: datetime) -> pd.DataFrame:
    """بيشيل آخر شمعة لو لسه مقفلتش (الشمعة الأخيرة في اليوم 15:30 بتقفل 16:00 نيويورك)."""
    if df.empty:
        return df
    last = df.index[-1]
    last_ny = last.tz_convert(NY) if last.tzinfo else last.tz_localize(NY)
    session_close = last_ny.replace(hour=16, minute=0, second=0, microsecond=0)
    end = min(last_ny + pd.Timedelta(hours=1), session_close)
    if now_utc < end.astimezone(timezone.utc):
        return df.iloc[:-1]
    return df


# ============================== التشغيل ==============================
def main():
    now = datetime.now(timezone.utc)
    universe = get_universe()
    print(f"عدد الأسهم في القائمة: {len(universe)}")
    raw = download_all(universe)

    frames = {t: drop_incomplete_bar(d, now) for t, d in raw.items()}
    frames = {t: d for t, d in frames.items() if len(d) > 0}
    if not frames:
        print("مفيش بيانات اتحملت - مش هغيّر الملف القديم.", file=sys.stderr)
        sys.exit(1)

    # آخر شمعة مكتملة في السوق (الأسهم اللي واقفة على شمعة أقدم = متوقفة/قديمة، بنتجاهلها)
    market_last = max(d.index[-1] for d in frames.values())

    signals, scanned = [], 0
    for t, d in frames.items():
        if d.index[-1] != market_last:
            continue
        price = float(d["Close"].iloc[-1])
        if price < MIN_PRICE:
            continue
        tail = d.tail(50)
        if float((tail["Close"] * tail["Volume"]).mean()) < MIN_AVG_HOURLY_DOLLAR_VOL:
            continue
        scanned += 1
        res = analyze(d)
        if res:
            res["symbol"] = t
            signals.append(res)

    signals.sort(key=lambda s: (s["bars_ago"], -(s["rel_vol"] or 0)))

    payload = {
        "generated_at": now.isoformat(),
        "last_bar_time": market_last.isoformat(),
        "timeframe": INTERVAL,
        "settings": {"ma_type": MA_TYPE, "ma_len": MA_LEN, "atr_len": ATR_LEN, "atr_mult": ATR_MULT},
        "universe": len(universe),
        "scanned": scanned,
        "signals": signals,
    }
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    with open(OUT_FILE, "w") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    fresh = sum(1 for s in signals if s["bars_ago"] == 0)
    print(f"تم. اتفحص {scanned} سهم | إشارات على آخر شمعة: {fresh} | لحد {MAX_BARS_AGO} شموع: {len(signals)}")


if __name__ == "__main__":
    main()
