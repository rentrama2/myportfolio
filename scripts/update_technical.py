#!/usr/bin/env python3
"""
Fetches real 1-year daily OHLCV bars from Yahoo Finance for all portfolio & tracked tickers
and computes institutional-grade technical indicators & risk metrics into data/technical.json.
Standard library only (Python 3.11+).
"""
import datetime
import json
import math
import os
import sys
import urllib.parse
import urllib.request

DEFAULT_TICKERS = [
    "GOOGL", "MSFT", "JEPI", "JEPQ", "VTI",
    "VOO", "QQQ", "QQQM", "SCHD", "AAPL",
    "NVDA", "VXUS", "SPY", "AMZN", "META",
    "TSLA", "AMD", "NFLX", "COIN", "PLTR",
    "SOXX", "SMH", "INTC", "BRK-B", "GRID",
    "SPMO", "XLV", "SPYD", "VRT", "CIEN",
    "CRWD", "LLY", "MU"
]


def fetch_json(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_daily_ohlcv(ticker, range_str="1y"):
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


def clamp_score(val):
    return int(max(5, min(95, round(val))))


def analyze_ticker(bars, bench_ret_map):
    closes = [b[4] for b in bars]
    highs = [b[2] for b in bars]
    lows = [b[3] for b in bars]
    volumes = [b[5] for b in bars]
    cur_price = closes[-1]
    prev_close = closes[-2] if len(closes) >= 2 else cur_price
    change_pct = round(((cur_price - prev_close) / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    ema20_arr = calc_ema_series(closes, 20)
    ema50_arr = calc_ema_series(closes, 50)
    ema200_arr = calc_ema_series(closes, 200)

    sma50 = round(sum(closes[-50:]) / min(50, len(closes)), 2)
    sma200 = round(sum(closes[-200:]) / min(200, len(closes)), 2)

    rsi14 = calc_rsi14(closes)
    macd = calc_macd(closes)
    boll = calc_bollinger(closes, 20)
    atr14 = calc_atr14(bars)
    if atr14 <= 0:
        atr14 = round(cur_price * 0.02, 2)

    # Volume stats (skip final 0-volume intraday bar if market just opened/closed)
    valid_vols = [v for v in volumes if v > 0]
    cur_vol = valid_vols[-1] if valid_vols else 0
    avg20_vol = int(round(sum(valid_vols[-20:]) / min(20, len(valid_vols)))) if valid_vols else 0
    avg50_vol = int(round(sum(valid_vols[-50:]) / min(50, len(valid_vols)))) if valid_vols else 0
    vol_ratio = round(cur_vol / avg20_vol, 2) if avg20_vol > 0 else 1.0

    # Real Swing Support & Resistance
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

    # Real Multi-timeframe returns
    def ret_n(days_back):
        if len(closes) <= days_back:
            base = closes[0]
        else:
            base = closes[-1 - days_back]
        return round(((cur_price - base) / base) * 100.0, 2) if base > 0 else 0.0

    returns = {
        "1D": ret_n(1),
        "1W": ret_n(5),
        "1M": ret_n(21),
        "3M": ret_n(63),
        "6M": ret_n(126),
        "1Y": ret_n(len(closes) - 1)
    }

    # Risk metrics from daily returns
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
    risk_free_pct = 4.2
    sharpe = round((returns["1Y"] - risk_free_pct) / vol_ann, 2) if vol_ann > 0 else 0.0
    dist_52w_high = round(((cur_price - high52w) / high52w) * 100.0, 2) if high52w > 0 else 0.0
    pos_52w = round(((cur_price - low52w) / (high52w - low52w)) * 100.0, 1) if (high52w - low52w) > 0 else 50.0

    # Real 5-dimension thesis check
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

    # Real Multi-Timeframe Strength Scores (0 - 100)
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

    # Keep last 90 trading days of compact candles: [date, o, h, l, c, v, ema20, ema50, ema200]
    slice_n = min(90, len(bars))
    start_idx = len(bars) - slice_n
    compact_candles = []
    for idx in range(start_idx, len(bars)):
        dt, o, h, l, c, v = bars[idx]
        compact_candles.append([
            dt,
            round(o, 2),
            round(h, 2),
            round(l, 2),
            round(c, 2),
            int(v),
            round(ema20_arr[idx], 2),
            round(ema50_arr[idx], 2),
            round(ema200_arr[idx], 2)
        ])

    return {
        "price": round(cur_price, 2),
        "changePct": change_pct,
        "signal": signal,
        "passCount": pass_count,
        "ema20": round(ema20_arr[-1], 2),
        "ema50": round(ema50_arr[-1], 2),
        "ema200": round(ema200_arr[-1], 2),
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
        "candles": compact_candles
    }


def main():
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    prices_file = os.path.join(root_dir, "data", "prices.json")
    tech_file = os.path.join(root_dir, "data", "technical.json")
    force = ("--force" in sys.argv)

    existing_tech = {}
    if os.path.exists(tech_file):
        try:
            with open(tech_file, "r", encoding="utf-8") as f:
                existing_tech = json.load(f)
        except Exception:
            existing_tech = {}

    # Collect tickers from DEFAULT_TICKERS + prices.json (deduplicate BRK.B / BRK-B)
    tickers = set(DEFAULT_TICKERS)
    if os.path.exists(prices_file):
        try:
            with open(prices_file, "r", encoding="utf-8") as f:
                p_data = json.load(f)
            for k in (p_data.get("prices") or {}).keys():
                if k and k != "CASH":
                    tickers.add(k.upper().strip().replace(".", "-"))
        except Exception:
            pass

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    existing_tickers = set((existing_tech.get("tickers") or {}).keys())
    missing_tickers = [t for t in sorted(tickers) if t not in existing_tickers and t.replace("-", ".") not in existing_tickers]

    # Throttle full refresh to every 45 minutes so 5-min workflow stays fast
    if not force and existing_tech.get("updated_at") and not missing_tickers:
        try:
            last_dt = datetime.datetime.strptime(existing_tech["updated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            if (now_utc - last_dt).total_seconds() < 45 * 60:
                print("Technical data is fresh (< 45 min old). Skipping refresh.")
                return
        except Exception:
            pass

    print("Fetching S&P 500 (^GSPC) 1Y daily history for Beta benchmark...")
    bench_bars = fetch_daily_ohlcv("^GSPC", "1y")
    bench_ret_map = {}
    if bench_bars:
        for i in range(1, len(bench_bars)):
            prev_c = bench_bars[i - 1][4]
            if prev_c > 0:
                bench_ret_map[bench_bars[i][0]] = (bench_bars[i][4] - prev_c) / prev_c
        print(f"  [OK] ^GSPC benchmark: {len(bench_bars)} trading days")

    results = existing_tech.get("tickers", {}) if isinstance(existing_tech.get("tickers"), dict) else {}
    ok_count = 0

    print(f"Computing real technical & risk metrics for {len(tickers)} tickers...")
    for tk in sorted(tickers):
        bars = fetch_daily_ohlcv(tk, "1y")
        if bars:
            analysis = analyze_ticker(bars, bench_ret_map)
            canonical = tk.replace("-", ".") if tk == "BRK-B" else tk
            results[canonical] = analysis
            if "-" in tk:
                results[tk] = analysis
            ok_count += 1
            print(
                f"  [OK] {canonical}: ${analysis['price']} | RSI={analysis['rsi14']} | "
                f"Beta={analysis['risk']['beta']} | Vol={analysis['risk']['volatilityAnnualPct']}% | {analysis['signal']}"
            )
        else:
            print(f"  [FAIL] {tk} (kept previous)")

    thai_tz = datetime.timezone(datetime.timedelta(hours=7))
    now_thai = now_utc.astimezone(thai_tz)
    thai_months = ["", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
    thai_str = f"{now_thai.day} {thai_months[now_thai.month]} {now_thai.year + 543} {now_thai.strftime('%H:%M')} น."

    output = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_thai": thai_str,
        "source": "Yahoo Finance 1Y Daily OHLCV",
        "tickers": results
    }

    os.makedirs(os.path.dirname(tech_file), exist_ok=True)
    with open(tech_file, "w", encoding="utf-8") as f:
        json.dump(output, f, separators=(",", ":"), ensure_ascii=False)

    print(f"Successfully updated {tech_file} ({ok_count}/{len(tickers)} tickers) at {thai_str}")


if __name__ == "__main__":
    main()
