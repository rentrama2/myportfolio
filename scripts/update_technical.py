#!/usr/bin/env python3
"""
Fetches real 2-year daily OHLCV bars from Yahoo Finance using concurrent threads and computes:
  1. data/technical.json  - Full 1Y daily + 1W weekly candles, real EMA/SMA/RSI/MACD/Bollinger/ATR/Volume,
                            S/R, SL/TP, Beta/Volatility/MaxDD/Sharpe, Weinstein Stage (30W MA),
                            and real 1Y pairwise Pearson Correlation Matrix for all portfolio & tracked tickers.
  2. data/stage_heatmap.json - Real Weinstein 4-Stage Cycle Heatmap across ~85 top US stocks (9 GICS sectors)
                               + portfolio ETFs.
Zero synthetic or fabricated data. Standard library only (Python 3.11+).
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import math
import os
import sys
import urllib.parse
import urllib.request

# Portfolio & Core Watchlist Tickers (Full OHLCV + Correlations in technical.json)
PORTFOLIO_CORE_TICKERS = [
    "GOOGL", "MSFT", "JEPI", "JEPQ", "VTI",
    "VOO", "QQQ", "QQQM", "SCHD", "AAPL",
    "NVDA", "VXUS", "SPY", "AMZN", "META",
    "TSLA", "AMD", "NFLX", "COIN", "PLTR",
    "SOXX", "SMH", "INTC", "BRK-B", "GRID",
    "SPMO", "XLV", "SPYD", "VRT", "CIEN",
    "CRWD", "LLY", "MU"
]

# Top US Market Universe across 9 GICS Sectors for Weinstein Stage Heatmap
# Format: (ticker, name, sector, approx_mcap_billions)
STAGE_MARKET_UNIVERSE = [
    # Technology
    ("AAPL", "Apple Inc.", "Technology", 3550),
    ("NVDA", "NVIDIA Corp.", "Technology", 3350),
    ("MSFT", "Microsoft Corp.", "Technology", 3200),
    ("AVGO", "Broadcom Inc.", "Technology", 1050),
    ("TSM", "Taiwan Semiconductor", "Technology", 950),
    ("ORCL", "Oracle Corp.", "Technology", 480),
    ("AMD", "Advanced Micro Devices", "Technology", 240),
    ("CRM", "Salesforce Inc.", "Technology", 310),
    ("ASML", "ASML Holding", "Technology", 300),
    ("CSCO", "Cisco Systems", "Technology", 240),
    ("PLTR", "Palantir Technologies", "Technology", 220),
    ("IBM", "IBM Corp.", "Technology", 215),
    ("ADBE", "Adobe Inc.", "Technology", 210),
    ("NOW", "ServiceNow Inc.", "Technology", 205),
    ("QCOM", "Qualcomm Inc.", "Technology", 190),
    ("TXN", "Texas Instruments", "Technology", 175),
    ("INTU", "Intuit Inc.", "Technology", 175),
    ("AMAT", "Applied Materials", "Technology", 155),
    ("ANET", "Arista Networks", "Technology", 145),
    ("MU", "Micron Technology", "Technology", 135),
    ("PANW", "Palo Alto Networks", "Technology", 130),
    ("ARM", "Arm Holdings", "Technology", 135),
    ("LRCX", "Lam Research", "Technology", 110),
    ("KLAC", "KLA Corp.", "Technology", 105),
    ("INTC", "Intel Corp.", "Technology", 105),
    ("CRWD", "CrowdStrike", "Technology", 95),
    ("DELL", "Dell Technologies", "Technology", 85),
    ("SHOP", "Shopify Inc.", "Technology", 140),
    ("FTNT", "Fortinet Inc.", "Technology", 75),
    ("APH", "Amphenol Corp.", "Technology", 85),

    # Communication Services
    ("GOOGL", "Alphabet Inc. Cl A", "Communication Services", 2300),
    ("META", "Meta Platforms", "Communication Services", 1580),
    ("NFLX", "Netflix Inc.", "Communication Services", 390),
    ("TMUS", "T-Mobile US", "Communication Services", 260),
    ("DIS", "Walt Disney Co.", "Communication Services", 205),
    ("VZ", "Verizon Comm.", "Communication Services", 175),
    ("T", "AT&T Inc.", "Communication Services", 165),
    ("SPOT", "Spotify Tech.", "Communication Services", 110),

    # Consumer Cyclical
    ("AMZN", "Amazon.com Inc.", "Consumer Cyclical", 2350),
    ("TSLA", "Tesla Inc.", "Consumer Cyclical", 1150),
    ("HD", "Home Depot", "Consumer Cyclical", 405),
    ("MCD", "McDonald's Corp.", "Consumer Cyclical", 215),
    ("BABA", "Alibaba Group", "Consumer Cyclical", 210),
    ("LOW", "Lowe's Companies", "Consumer Cyclical", 145),
    ("BKNG", "Booking Holdings", "Consumer Cyclical", 165),
    ("PDD", "PDD Holdings", "Consumer Cyclical", 155),
    ("TJX", "TJX Companies", "Consumer Cyclical", 140),
    ("NKE", "Nike Inc.", "Consumer Cyclical", 115),
    ("SBUX", "Starbucks Corp.", "Consumer Cyclical", 105),
    ("MAR", "Marriott Intl.", "Consumer Cyclical", 75),

    # Financial Services
    ("BRK-B", "Berkshire Hathaway", "Financial Services", 1020),
    ("JPM", "JPMorgan Chase", "Financial Services", 690),
    ("V", "Visa Inc.", "Financial Services", 620),
    ("MA", "Mastercard Inc.", "Financial Services", 490),
    ("BAC", "Bank of America", "Financial Services", 355),
    ("WFC", "Wells Fargo", "Financial Services", 245),
    ("GS", "Goldman Sachs", "Financial Services", 190),
    ("MS", "Morgan Stanley", "Financial Services", 205),
    ("AXP", "American Express", "Financial Services", 210),
    ("BLK", "BlackRock Inc.", "Financial Services", 160),
    ("BX", "Blackstone Inc.", "Financial Services", 185),
    ("SCHW", "Charles Schwab", "Financial Services", 145),
    ("C", "Citigroup Inc.", "Financial Services", 135),
    ("COIN", "Coinbase Global", "Financial Services", 70),

    # Healthcare
    ("LLY", "Eli Lilly & Co.", "Healthcare", 780),
    ("UNH", "UnitedHealth Group", "Healthcare", 510),
    ("JNJ", "Johnson & Johnson", "Healthcare", 370),
    ("ABBV", "AbbVie Inc.", "Healthcare", 325),
    ("MRK", "Merck & Co.", "Healthcare", 265),
    ("TMO", "Thermo Fisher", "Healthcare", 215),
    ("ABT", "Abbott Labs", "Healthcare", 205),
    ("ISRG", "Intuitive Surgical", "Healthcare", 190),
    ("AMGN", "Amgen Inc.", "Healthcare", 155),
    ("PFE", "Pfizer Inc.", "Healthcare", 150),
    ("GILD", "Gilead Sciences", "Healthcare", 115),

    # Industrials
    ("GE", "GE Aerospace", "Industrials", 205),
    ("CAT", "Caterpillar Inc.", "Industrials", 185),
    ("RTX", "RTX Corporation", "Industrials", 165),
    ("UNP", "Union Pacific", "Industrials", 145),
    ("HON", "Honeywell Intl.", "Industrials", 145),
    ("UBER", "Uber Technologies", "Industrials", 150),
    ("LMT", "Lockheed Martin", "Industrials", 125),
    ("DE", "Deere & Co.", "Industrials", 120),
    ("BA", "Boeing Co.", "Industrials", 115),
    ("ETN", "Eaton Corp.", "Industrials", 135),
    ("VRT", "Vertiv Holdings", "Industrials", 50),

    # Consumer Defensive
    ("WMT", "Walmart Inc.", "Consumer Defensive", 740),
    ("COST", "Costco Wholesale", "Consumer Defensive", 425),
    ("PG", "Procter & Gamble", "Consumer Defensive", 395),
    ("KO", "Coca-Cola Co.", "Consumer Defensive", 275),
    ("PEP", "PepsiCo Inc.", "Consumer Defensive", 215),
    ("PM", "Philip Morris Intl.", "Consumer Defensive", 195),

    # Energy
    ("XOM", "Exxon Mobil", "Energy", 510),
    ("CVX", "Chevron Corp.", "Energy", 280),
    ("COP", "ConocoPhillips", "Energy", 135),

    # Utilities
    ("NEE", "NextEra Energy", "Utilities", 155),
    ("CEG", "Constellation Energy", "Utilities", 85),
    ("SO", "Southern Company", "Utilities", 95),
    ("DUK", "Duke Energy", "Utilities", 88),
]

SECTOR_LOOKUP = {t.replace("-", "."): (name, sec, mcap) for (t, name, sec, mcap) in STAGE_MARKET_UNIVERSE}
for t, name, sec, mcap in STAGE_MARKET_UNIVERSE:
    SECTOR_LOOKUP[t] = (name, sec, mcap)


def fetch_json(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_daily_ohlcv(ticker, range_str="2y"):
    sym = urllib.parse.quote(ticker.replace(".", "-"))
    endpoints = [
        f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={range_str}&interval=1d",
        f"https://query2.finance.yahoo.com/v8/finance/chart/{sym}?range={range_str}&interval=1d",
    ]
    for url in endpoints:
        try:
            data = fetch_json(url)
            res = data.get("chart", {}).get("result")
            if not res:
                continue
            r0 = res[0]
            timestamps = r0.get("timestamp") or []
            q_list = (r0.get("indicators") or {}).get("quote") or []
            if not timestamps or not q_list:
                continue
            q = q_list[0]
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            volumes = q.get("volume") or []

            bars = []
            seen_dates = set()
            for i in range(len(timestamps)):
                c = closes[i] if i < len(closes) else None
                o = opens[i] if i < len(opens) else None
                h = highs[i] if i < len(highs) else None
                l = lows[i] if i < len(lows) else None
                v = volumes[i] if i < len(volumes) else 0
                if c is None or c <= 0:
                    continue
                o = o if (o is not None and o > 0) else c
                h = h if (h is not None and h > 0) else max(o, c)
                l = l if (l is not None and l > 0) else min(o, c)
                v = int(v) if (v is not None and v >= 0) else 0
                dt_str = datetime.datetime.fromtimestamp(int(timestamps[i]), datetime.timezone.utc).strftime("%Y-%m-%d")
                if dt_str in seen_dates:
                    bars[-1] = (dt_str, float(o), float(h), float(l), float(c), v)
                else:
                    seen_dates.add(dt_str)
                    bars.append((dt_str, float(o), float(h), float(l), float(c), v))
            if len(bars) >= 20:
                return bars
        except Exception:
            continue
    return None


def calc_ema_series(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    out = []
    if len(values) >= period:
        seed = sum(values[:period]) / period
        for i in range(period - 1):
            out.append(sum(values[: i + 1]) / (i + 1))
        ema = seed
        out.append(ema)
        for v in values[period:]:
            ema = (v * k) + (ema * (1.0 - k))
            out.append(ema)
    else:
        ema = values[0]
        for v in values:
            ema = (v * k) + (ema * (1.0 - k))
            out.append(ema)
    return out


def calc_rsi14(closes):
    if len(closes) < 15:
        return 50.0
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(0.0, diff))
        losses.append(max(0.0, -diff))
    avg_gain = sum(gains[:14]) / 14.0
    avg_loss = sum(losses[:14]) / 14.0
    for i in range(14, len(gains)):
        avg_gain = ((avg_gain * 13.0) + gains[i]) / 14.0
        avg_loss = ((avg_loss * 13.0) + losses[i]) / 14.0
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def calc_macd(closes):
    if len(closes) < 26:
        return {"line": 0.0, "signal": 0.0, "hist": 0.0}
    ema12 = calc_ema_series(closes, 12)
    ema26 = calc_ema_series(closes, 26)
    macd_series = [a - b for a, b in zip(ema12, ema26)]
    sig_series = calc_ema_series(macd_series, 9)
    line = round(macd_series[-1], 3)
    sig = round(sig_series[-1], 3)
    hist = round(line - sig, 3)
    return {"line": line, "signal": sig, "hist": hist}


def calc_bollinger(closes, period=20):
    window = closes[-period:] if len(closes) >= period else closes
    mid = sum(window) / len(window)
    variance = sum((x - mid) ** 2 for x in window) / len(window)
    std = math.sqrt(variance)
    return {
        "mid": round(mid, 2),
        "upper": round(mid + 2.0 * std, 2),
        "lower": round(mid - 2.0 * std, 2)
    }


def calc_atr14(bars):
    if len(bars) < 2:
        return 0.0
    trs = []
    for i in range(len(bars)):
        _, _, h, l, _, _ = bars[i]
        if i == 0:
            trs.append(h - l)
        else:
            prev_c = bars[i - 1][4]
            trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    if len(trs) < 14:
        return round(sum(trs) / len(trs), 2)
    atr = sum(trs[:14]) / 14.0
    for tr in trs[14:]:
        atr = ((atr * 13.0) + tr) / 14.0
    return round(atr, 2)


def resample_weekly_bars(bars):
    """Resample real daily OHLCV bars into ISO-week (1W) candles."""
    weekly = []
    cur_key = None
    w_date, w_o, w_h, w_l, w_c, w_v = None, 0.0, 0.0, 0.0, 0.0, 0
    for dt_str, o, h, l, c, v in bars:
        dt_obj = datetime.date.fromisoformat(dt_str)
        iso = dt_obj.isocalendar()
        key = (iso[0], iso[1])
        if key != cur_key:
            if cur_key is not None:
                weekly.append((w_date, w_o, w_h, w_l, w_c, w_v))
            cur_key = key
            w_date, w_o, w_h, w_l, w_c, w_v = dt_str, o, h, l, c, v
        else:
            w_date = dt_str
            w_h = max(w_h, h)
            w_l = min(w_l, l)
            w_c = c
            w_v += v
    if cur_key is not None:
        weekly.append((w_date, w_o, w_h, w_l, w_c, w_v))
    return weekly


def calc_weinstein_stage(bars):
    """
    Real Stan Weinstein 4-Stage Cycle Classification based on Weekly 30-Week SMA (150 trading days):
      S2 (ขาขึ้น)     : Price > 30W MA and 30W MA rising (4-week slope > +0.25%)
      S4 (ขาลง)      : Price < 30W MA and 30W MA falling (4-week slope < -0.25%)
      S1 (สร้างฐาน)   : 30W MA flat (|slope| <= 0.60%), price near 30W MA (|dist| <= 7.0%) after prior decline
      S3 (พักตัว)     : 30W MA flat (|slope| <= 0.60%), price near 30W MA (|dist| <= 7.0%) after prior advance
      NONE (ไม่ชัดเจน) : Transition phase or insufficient history
    """
    weekly = resample_weekly_bars(bars)
    w_closes = [w[4] for w in weekly]
    if len(w_closes) < 35:
        return {
            "code": "NONE",
            "labelTh": "ไม่ชัดเจน",
            "ma30w": None,
            "ma30wSlopePct": 0.0,
            "distMa30wPct": 0.0,
            "weeklyBars": weekly
        }

    cur_price = w_closes[-1]
    ma30_now = sum(w_closes[-30:]) / 30.0
    ma30_4w = sum(w_closes[-34:-4]) / 30.0
    slope_4w = ((ma30_now - ma30_4w) / ma30_4w) * 100.0 if ma30_4w > 0 else 0.0
    dist_pct = ((cur_price - ma30_now) / ma30_now) * 100.0 if ma30_now > 0 else 0.0

    if len(w_closes) >= 46:
        ma30_16w = sum(w_closes[-46:-16]) / 30.0
        prior_slope = ((ma30_4w - ma30_16w) / ma30_16w) * 100.0 if ma30_16w > 0 else 0.0
    else:
        prior_slope = ((w_closes[-5] - w_closes[0]) / w_closes[0]) * 100.0 if w_closes[0] > 0 else 0.0

    if cur_price > ma30_now and slope_4w > 0.25:
        code, label = "S2", "ขาขึ้น"
    elif cur_price < ma30_now and slope_4w < -0.25:
        code, label = "S4", "ขาลง"
    elif abs(slope_4w) <= 0.60 and abs(dist_pct) <= 7.0:
        if prior_slope <= 0:
            code, label = "S1", "สร้างฐาน"
        else:
            code, label = "S3", "พักตัว"
    else:
        code, label = "NONE", "ไม่ชัดเจน"

    return {
        "code": code,
        "labelTh": label,
        "ma30w": round(ma30_now, 2),
        "ma30wSlopePct": round(slope_4w, 2),
        "distMa30wPct": round(dist_pct, 2),
        "weeklyBars": weekly
    }


def calc_beta(stock_ret_map, bench_ret_map):
    common = [d for d in stock_ret_map if d in bench_ret_map]
    if len(common) < 30:
        return None
    s_vals = [stock_ret_map[d] for d in common]
    b_vals = [bench_ret_map[d] for d in common]
    mean_s = sum(s_vals) / len(s_vals)
    mean_b = sum(b_vals) / len(b_vals)
    cov = sum((sv - mean_s) * (bv - mean_b) for sv, bv in zip(s_vals, b_vals))
    var_b = sum((bv - mean_b) ** 2 for bv in b_vals)
    if var_b <= 0:
        return None
    return round(cov / var_b, 2)


def calc_pearson_corr(map_a, map_b):
    common = [d for d in map_a if d in map_b]
    if len(common) < 60:
        return None
    a_vals = [map_a[d] for d in common]
    b_vals = [map_b[d] for d in common]
    ma = sum(a_vals) / len(a_vals)
    mb = sum(b_vals) / len(b_vals)
    num = sum((x - ma) * (y - mb) for x, y in zip(a_vals, b_vals))
    den_a = math.sqrt(sum((x - ma) ** 2 for x in a_vals))
    den_b = math.sqrt(sum((y - mb) ** 2 for y in b_vals))
    if den_a <= 0 or den_b <= 0:
        return None
    return round(num / (den_a * den_b), 2)


def clamp_score(val):
    return int(max(5, min(95, round(val))))


def analyze_ticker_full(bars_2y, bench_ret_map):
    """Full 1Y technical + risk + 2Y Weinstein Stage analysis from real Yahoo Finance OHLCV."""
    # Weinstein Stage uses full 2Y bars for true 30W MA + prior trend
    stage_info = calc_weinstein_stage(bars_2y)
    weekly_bars = stage_info.pop("weeklyBars", [])

    # Slice recent ~1Y (252 trading days) for 1Y technical & risk metrics (while computing EMAs on full 2Y for true EMA200)
    all_closes = [b[4] for b in bars_2y]
    ema20_full = calc_ema_series(all_closes, 20)
    ema50_full = calc_ema_series(all_closes, 50)
    ema200_full = calc_ema_series(all_closes, 200)

    n_1y = min(252, len(bars_2y))
    bars = bars_2y[-n_1y:]
    ema20_1y = ema20_full[-n_1y:]
    ema50_1y = ema50_full[-n_1y:]
    ema200_1y = ema200_full[-n_1y:]

    closes = [b[4] for b in bars]
    highs = [b[2] for b in bars]
    lows = [b[3] for b in bars]
    volumes = [b[5] for b in bars]
    cur_price = closes[-1]
    prev_close = closes[-2] if len(closes) >= 2 else cur_price
    change_pct = round(((cur_price - prev_close) / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    sma50 = round(sum(closes[-50:]) / min(50, len(closes)), 2)
    sma200 = round(sum(closes[-200:]) / min(200, len(closes)), 2)

    rsi14 = calc_rsi14(closes)
    macd = calc_macd(closes)
    boll = calc_bollinger(closes, 20)
    atr14 = calc_atr14(bars)
    if atr14 <= 0:
        atr14 = round(cur_price * 0.02, 2)

    valid_vols = [v for v in volumes if v > 0]
    cur_vol = valid_vols[-1] if valid_vols else 0
    avg20_vol = int(round(sum(valid_vols[-20:]) / min(20, len(valid_vols)))) if valid_vols else 0
    avg50_vol = int(round(sum(valid_vols[-50:]) / min(50, len(valid_vols)))) if valid_vols else 0
    vol_ratio = round(cur_vol / avg20_vol, 2) if avg20_vol > 0 else 1.0

    low20 = min(lows[-20:])
    high20 = max(highs[-20:])
    low60 = min(lows[-60:])
    high60 = max(highs[-60:])
    high52w = max(highs)
    low52w = min(lows)

    s1 = round(low20 if low20 < cur_price * 0.998 else (cur_price - 1.1 * atr14), 2)
    s2 = round(low60 if low60 < s1 * 0.995 else (s1 - 1.4 * atr14), 2)
    r1 = round(high20 if high20 > cur_price * 1.002 else (cur_price + 1.1 * atr14), 2)
    r2 = round(high60 if high60 > r1 * 1.005 else (r1 + 1.4 * atr14), 2)

    stop_loss = round(s1 - (0.90 * atr14), 2)
    if stop_loss >= cur_price or stop_loss <= 0:
        stop_loss = round(max(0.01, cur_price - (1.5 * atr14)), 2)

    risk = max(cur_price - stop_loss, cur_price * 0.015)
    min_reward = risk * 1.5
    target_tp = r2 if (r2 - cur_price) >= min_reward else round(cur_price + min_reward, 2)
    rr_ratio = round((target_tp - cur_price) / risk, 1) if risk > 0 else 1.5

    def ret_n(days_back):
        base = closes[0] if len(closes) <= days_back else closes[-1 - days_back]
        return round(((cur_price - base) / base) * 100.0, 2) if base > 0 else 0.0

    returns = {
        "1D": ret_n(1),
        "1W": ret_n(5),
        "1M": ret_n(21),
        "3M": ret_n(63),
        "6M": ret_n(126),
        "1Y": ret_n(len(closes) - 1)
    }

    daily_rets = []
    stock_ret_map = {}
    for i in range(1, len(bars)):
        prev_c = bars[i - 1][4]
        curr_c = bars[i][4]
        if prev_c > 0:
            r = (curr_c - prev_c) / prev_c
            daily_rets.append(r)
            stock_ret_map[bars[i][0]] = r

    if len(daily_rets) >= 10:
        mean_r = sum(daily_rets) / len(daily_rets)
        var_r = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        vol_ann = round(math.sqrt(var_r) * math.sqrt(252.0) * 100.0, 2)
    else:
        vol_ann = 0.0

    peak = closes[0]
    max_dd = 0.0
    for c in closes:
        if c > peak:
            peak = c
        if peak > 0:
            dd = ((c - peak) / peak) * 100.0
            if dd < max_dd:
                max_dd = dd
    max_dd = round(max_dd, 2)

    beta = calc_beta(stock_ret_map, bench_ret_map)
    sharpe = round((returns["1Y"] - 4.2) / vol_ann, 2) if vol_ann > 0 else 0.0
    dist_52w_high = round(((cur_price - high52w) / high52w) * 100.0, 2) if high52w > 0 else 0.0
    pos_52w = round(((cur_price - low52w) / (high52w - low52w)) * 100.0, 1) if (high52w - low52w) > 0 else 50.0

    is_trend_bull = (cur_price > sma50 and sma50 > sma200)
    is_rsi_good = (45.0 <= rsi14 <= 70.0)
    is_macd_bull = (macd["line"] > macd["signal"])
    is_boll_healthy = (cur_price >= boll["mid"] and cur_price <= boll["upper"])
    is_vol_good = (vol_ratio >= 0.95)
    pass_count = sum([is_trend_bull, is_rsi_good, is_macd_bull, is_boll_healthy, is_vol_good])

    if pass_count >= 4:
        signal = "BUY"
    elif pass_count <= 1:
        signal = "SELL"
    else:
        signal = "WATCH"

    trend_bonus = 12 if is_trend_bull else (-10 if cur_price < sma200 else 0)
    macd_bonus = 8 if is_macd_bull else -8
    scores = {
        "1D": clamp_score(50 + returns["1D"] * 5.0 + (rsi14 - 50) * 0.35 + macd_bonus * 0.5),
        "1W": clamp_score(50 + returns["1W"] * 3.0 + (rsi14 - 50) * 0.4 + macd_bonus),
        "1M": clamp_score(50 + returns["1M"] * 1.8 + trend_bonus * 0.7 + macd_bonus * 0.6),
        "3M": clamp_score(50 + returns["3M"] * 1.1 + trend_bonus),
        "6M": clamp_score(50 + returns["6M"] * 0.8 + trend_bonus),
        "1Y": clamp_score(50 + returns["1Y"] * 0.55 + trend_bonus)
    }

    # Store full 1Y daily candles (~252 bars) for 1M/3M/6M/1Y chart timeframes:
    # [date, o, h, l, c, v, ema20, ema50, ema200]
    compact_candles = []
    for idx in range(len(bars)):
        dt, o, h, l, c, v = bars[idx]
        compact_candles.append([
            dt, round(o, 2), round(h, 2), round(l, 2), round(c, 2), int(v),
            round(ema20_1y[idx], 2), round(ema50_1y[idx], 2), round(ema200_1y[idx], 2)
        ])

    # Store ~60 Weekly (1W) bars with true 30-Week SMA for 1W Weinstein Chart view:
    # [date, o, h, l, c, v, ma10w, ma30w]
    w_closes = [w[4] for w in weekly_bars]
    compact_weekly = []
    w_start = max(0, len(weekly_bars) - 65)
    for idx in range(w_start, len(weekly_bars)):
        dt, o, h, l, c, v = weekly_bars[idx]
        ma10w = sum(w_closes[max(0, idx - 9): idx + 1]) / min(10, idx + 1)
        ma30w = sum(w_closes[max(0, idx - 29): idx + 1]) / min(30, idx + 1)
        compact_weekly.append([
            dt, round(o, 2), round(h, 2), round(l, 2), round(c, 2), int(v),
            round(ma10w, 2), round(ma30w, 2)
        ])

    return {
        "price": round(cur_price, 2),
        "changePct": change_pct,
        "signal": signal,
        "passCount": pass_count,
        "stage": stage_info,
        "ema20": round(ema20_1y[-1], 2),
        "ema50": round(ema50_1y[-1], 2),
        "ema200": round(ema200_1y[-1], 2),
        "sma50": sma50,
        "sma200": sma200,
        "rsi14": rsi14,
        "macd": macd,
        "bollinger": boll,
        "atr14": atr14,
        "volume": {
            "current": cur_vol,
            "avg20": avg20_vol,
            "avg50": avg50_vol,
            "ratio": vol_ratio
        },
        "s1": s1,
        "s2": s2,
        "r1": r1,
        "r2": r2,
        "stopLoss": stop_loss,
        "targetTP": target_tp,
        "riskReward": f"1:{rr_ratio:.1f}",
        "high52w": round(high52w, 2),
        "low52w": round(low52w, 2),
        "pos52wPct": pos_52w,
        "distFrom52wHighPct": dist_52w_high,
        "returns": returns,
        "scores": scores,
        "risk": {
            "volatilityAnnualPct": vol_ann,
            "maxDrawdown1Y": max_dd,
            "beta": beta,
            "sharpe1Y": sharpe
        },
        "candles": compact_candles,
        "weeklyCandles": compact_weekly
    }, stock_ret_map


def analyze_stage_light(ticker, name, sector, mcap, bars_2y):
    """Lightweight real Weinstein Stage entry for stage_heatmap.json."""
    stage_info = calc_weinstein_stage(bars_2y)
    stage_info.pop("weeklyBars", None)
    closes = [b[4] for b in bars_2y]
    cur_price = closes[-1]
    prev_c = closes[-2] if len(closes) >= 2 else cur_price
    chg_1d = round(((cur_price - prev_c) / prev_c) * 100.0, 2) if prev_c > 0 else 0.0
    c_1w = closes[-6] if len(closes) >= 6 else closes[0]
    c_1m = closes[-22] if len(closes) >= 22 else closes[0]
    c_1y = closes[-252] if len(closes) >= 252 else closes[0]
    rsi14 = calc_rsi14(closes[-252:])

    return {
        "ticker": ticker.replace("-", ".") if ticker == "BRK-B" else ticker,
        "name": name,
        "sector": sector,
        "mcap": mcap,
        "price": round(cur_price, 2),
        "changePct": chg_1d,
        "ret1w": round(((cur_price - c_1w) / c_1w) * 100.0, 2) if c_1w > 0 else 0.0,
        "ret1m": round(((cur_price - c_1m) / c_1m) * 100.0, 2) if c_1m > 0 else 0.0,
        "ret1y": round(((cur_price - c_1y) / c_1y) * 100.0, 2) if c_1y > 0 else 0.0,
        "rsi14": rsi14,
        "stage": stage_info["code"],
        "stageLabelTh": stage_info["labelTh"],
        "ma30w": stage_info["ma30w"],
        "ma30wSlopePct": stage_info["ma30wSlopePct"],
        "distMa30wPct": stage_info["distMa30wPct"]
    }


def main():
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    prices_file = os.path.join(root_dir, "data", "prices.json")
    tech_file = os.path.join(root_dir, "data", "technical.json")
    stage_file = os.path.join(root_dir, "data", "stage_heatmap.json")
    force = ("--force" in sys.argv)

    existing_tech = {}
    if os.path.exists(tech_file):
        try:
            with open(tech_file, "r", encoding="utf-8") as f:
                existing_tech = json.load(f)
        except Exception:
            existing_tech = {}

    # Core portfolio tickers (full OHLCV + correlations)
    core_tickers = set(PORTFOLIO_CORE_TICKERS)
    if os.path.exists(prices_file):
        try:
            with open(prices_file, "r", encoding="utf-8") as f:
                p_data = json.load(f)
            for k in (p_data.get("prices") or {}).keys():
                if k and k != "CASH":
                    core_tickers.add(k.upper().strip().replace(".", "-"))
        except Exception:
            pass

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    has_stage_file = os.path.exists(stage_file)
    has_correlations = isinstance(existing_tech.get("correlations"), dict) and len(existing_tech.get("correlations", {})) > 0
    existing_tickers = set((existing_tech.get("tickers") or {}).keys())
    missing_core = [t for t in sorted(core_tickers) if t not in existing_tickers and t.replace("-", ".") not in existing_tickers]

    # Throttle full refresh to every 45 minutes if both files exist and have all required sections
    if not force and existing_tech.get("updated_at") and has_stage_file and has_correlations and not missing_core:
        try:
            last_dt = datetime.datetime.strptime(existing_tech["updated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            if (now_utc - last_dt).total_seconds() < 45 * 60:
                print("Technical & Stage data is fresh (< 45 min old). Skipping refresh.")
                return
        except Exception:
            pass

    # Build combined unique fetch list (core tickers + ~95 stage heatmap universe tickers)
    all_to_fetch = set(core_tickers)
    for tk, _, _, _ in STAGE_MARKET_UNIVERSE:
        all_to_fetch.add(tk.upper().strip().replace(".", "-"))

    print("Fetching S&P 500 (^GSPC) 2Y daily history for Beta benchmark...")
    bench_bars = fetch_daily_ohlcv("^GSPC", "2y")
    bench_ret_map = {}
    if bench_bars:
        recent_bench = bench_bars[-min(252, len(bench_bars)):]
        for i in range(1, len(recent_bench)):
            prev_c = recent_bench[i - 1][4]
            if prev_c > 0:
                bench_ret_map[recent_bench[i][0]] = (recent_bench[i][4] - prev_c) / prev_c
        print(f"  [OK] ^GSPC benchmark: {len(recent_bench)} 1Y trading days")

    print(f"Fetching real 2Y daily OHLCV concurrently for {len(all_to_fetch)} tickers...")
    bars_cache = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        fut_map = {ex.submit(fetch_daily_ohlcv, tk, "2y"): tk for tk in sorted(all_to_fetch)}
        for fut in as_completed(fut_map):
            tk = fut_map[fut]
            try:
                res_bars = fut.result()
                if res_bars:
                    bars_cache[tk] = res_bars
            except Exception:
                pass
    print(f"  Fetched real OHLCV for {len(bars_cache)}/{len(all_to_fetch)} tickers.")

    # 1. Build data/technical.json (Full OHLCV + Indicators + Risk + Correlations for core/portfolio tickers)
    tech_results = existing_tech.get("tickers", {}) if isinstance(existing_tech.get("tickers"), dict) else {}
    ret_maps = {}
    ok_core = 0
    for tk in sorted(core_tickers):
        bars_2y = bars_cache.get(tk)
        if bars_2y:
            analysis, ret_map = analyze_ticker_full(bars_2y, bench_ret_map)
            canonical = tk.replace("-", ".") if tk == "BRK-B" else tk
            tech_results[canonical] = analysis
            if "-" in tk:
                tech_results[tk] = analysis
            ret_maps[canonical] = ret_map
            ok_core += 1

    # Compute exact 1Y pairwise Pearson Correlation Matrix across core/portfolio tickers
    corr_tickers = sorted(ret_maps.keys())
    correlations = {}
    for t1 in corr_tickers:
        row = {}
        for t2 in corr_tickers:
            if t1 == t2:
                row[t2] = 1.0
            else:
                c_val = calc_pearson_corr(ret_maps[t1], ret_maps[t2])
                if c_val is not None:
                    row[t2] = c_val
        correlations[t1] = row

    # 2. Build data/stage_heatmap.json (Real Weinstein Stage Analysis for Market Universe)
    stage_stocks = []
    seen_stage = set()
    for tk, name, sector, mcap in STAGE_MARKET_UNIVERSE:
        fetch_key = tk.upper().strip().replace(".", "-")
        bars_2y = bars_cache.get(fetch_key)
        if not bars_2y:
            continue
        entry = analyze_stage_light(tk, name, sector, mcap, bars_2y)
        if entry["ticker"] not in seen_stage:
            seen_stage.add(entry["ticker"])
            stage_stocks.append(entry)

    thai_tz = datetime.timezone(datetime.timedelta(hours=7))
    now_thai = now_utc.astimezone(thai_tz)
    thai_months = ["", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
    thai_str = f"{now_thai.day} {thai_months[now_thai.month]} {now_thai.year + 543} {now_thai.strftime('%H:%M')} น."

    tech_output = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_thai": thai_str,
        "source": "Yahoo Finance 2Y Daily OHLCV (Real Indicators & 30W Weinstein Stage)",
        "tickers": tech_results,
        "correlations": correlations
    }

    stage_output = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_thai": thai_str,
        "method": "Stan Weinstein 4-Stage Analysis (Real Weekly 30-Week Moving Average)",
        "count": len(stage_stocks),
        "stocks": stage_stocks
    }

    os.makedirs(os.path.dirname(tech_file), exist_ok=True)
    with open(tech_file, "w", encoding="utf-8") as f:
        json.dump(tech_output, f, separators=(",", ":"), ensure_ascii=False)
    with open(stage_file, "w", encoding="utf-8") as f:
        json.dump(stage_output, f, separators=(",", ":"), ensure_ascii=False)

    print(f"Updated {tech_file} ({ok_core} core tickers, {len(correlations)} corr rows) & {stage_file} ({len(stage_stocks)} stage stocks) at {thai_str}")


if __name__ == "__main__":
    main()
