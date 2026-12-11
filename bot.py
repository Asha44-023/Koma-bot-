# V900.7 LEVELS ONLY - ON V900.3 BASE - KEEP V900.3 - DO NOT RENAME
# CHANGE 1: MAX_SIGNALS 4 -> 3, sorted by MOST VOLATILE
# CHANGE 2: LEVELS ONLY - Find Support/Resistance, predict direction. No pumped, no shed, no volume, no percentages.
# CHANGE 3: TPs FROM MONTHLY WALLS - kept from V900.3 PATCH A
import json, os, requests, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Africa/Nairobi")
UTC = timezone.utc
ACTIVE_FILE = "active.json"
HISTORY_FILE = "movers_history.json"
TRACKER_FILE = "tracker.json"

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")

MIN_VOLUME = 5000000
MAX_ACTIVE_DAYS = 7
WARNING_DAY = 5
MAX_SIGNALS_PER_SCAN = 3  # <-- CHANGED: was 4, now 3 most volatile only
GROUP_RANK = {"Big": 3, "Mid": 2, "Small": 1}

# --- OLD FILTERS REMOVED ---
# PUMP_BLOCK, SHED_DONE, FRESH_SPIKE, MONTHLY_PUMP_MIN, MONTHLY_SHED_MIN/MAX - all deleted
# No pumped %, no shed %, no spike guards

EXPECTED_DAYS = {"Small": "3-5 days", "Mid": "2-4 days", "Big": "1-3 days"}
LEG2_BOUNCE_PCT = 0.12
LEG2_CONFIRM_PCT = 0.02

FIXED_TPS = {
    "Small": (8.0, 16.0, 25.0, 7.0),
    "Mid":   (6.0, 12.0, 18.0, 7.0),
    "Big":   (4.0, 8.0,  12.0, 7.0),
}

def load_json(path, default):
    try:
        with open(path) as f:
            data = json.load(f)
            if isinstance(default, list) and not isinstance(data, list):
                return []
            if isinstance(default, dict) and not isinstance(data, dict):
                return {}
            return data
    except:
        return default

def save_json(path, data):
    with open(path, "w") as f: json.dump(data, f, indent=2)

def send_telegram(msg):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM ERROR: Token/Chat missing")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=10)
        print(f"TELEGRAM: {r.status_code} {r.text[:200]}")
    except Exception as e:
        print(f"TELEGRAM EXCEPTION: {e}")

def fmt(p):
    return f"{p:.8f}".rstrip('0').rstrip('.')

def is_in_cooldown(sym):
    history = load_json(HISTORY_FILE, [])
    if not isinstance(history, list):
        return False
    now = datetime.now(TZ)
    for rec in reversed(history[-20:]):
        if rec.get("sym") != sym:
            continue
        hit = str(rec.get("hit", ""))
        if "TP2" in hit or "RUNNER" in hit:
            try:
                t_out = datetime.fromisoformat(str(rec.get("time_out","")).replace("Z","+00:00"))
                if t_out.tzinfo is None:
                    t_out = t_out.replace(tzinfo=TZ)
                hours = (now - t_out).total_seconds() / 3600
                if hours < 24:
                    print(f"{sym} SKIP - COOLDOWN - {hit} hit {hours:.1f}h ago, wait 24h")
                    return True
            except:
                pass
    return False

# --- V900.7: LEVELS ONLY PREDICTION - REPLACES OLD BRAIN ---
def predict_from_levels(price, monthly_high, monthly_low, weekly_high, weekly_low, daily_high, daily_low):
    # No percentages, no volume. Just: is price at / broke a level?
    tol = 0.02  # 2% = touching a level
    def near(level):
        if level <= 0: return False
        return abs(price - level) / level < tol

    # At Support -> UP
    if near(monthly_low):
        return {"side": "LONG", "level": monthly_low, "level_name": "Monthly Support", "target": monthly_high, "target_name": "Monthly Resistance"}
    if near(weekly_low):
        return {"side": "LONG", "level": weekly_low, "level_name": "Weekly Support", "target": weekly_high, "target_name": "Weekly Resistance"}
    if near(daily_low):
        return {"side": "LONG", "level": daily_low, "level_name": "Daily Support", "target": daily_high, "target_name": "Daily Resistance"}
    # At Resistance -> DOWN
    if near(monthly_high):
        return {"side": "SHORT", "level": monthly_high, "level_name": "Monthly Resistance", "target": monthly_low, "target_name": "Monthly Support"}
    if near(weekly_high):
        return {"side": "SHORT", "level": weekly_high, "level_name": "Weekly Resistance", "target": weekly_low, "target_name": "Weekly Support"}
    if near(daily_high):
        return {"side": "SHORT", "level": daily_high, "level_name": "Daily Resistance", "target": daily_low, "target_name": "Daily Support"}
    # Broke Support -> DOWN to next support
    if price < weekly_low and price > monthly_low:
        return {"side": "SHORT", "level": weekly_low, "level_name": "Broke Weekly Support", "target": monthly_low, "target_name": "Monthly Support"}
    if price < monthly_low:
        return {"side": "SHORT", "level": monthly_low, "level_name": "Broke Monthly Support", "target": monthly_low, "target_name": "Next Support"}
    # Broke Resistance -> UP to next resistance
    if price > weekly_high and price < monthly_high:
        return {"side": "LONG", "level": weekly_high, "level_name": "Broke Weekly Resistance", "target": monthly_high, "target_name": "Monthly Resistance"}
    if price > monthly_high:
        return {"side": "LONG", "level": monthly_high, "level_name": "Broke Monthly Resistance", "target": monthly_high, "target_name": "Next Resistance"}
    return {"side": "NO_TRADE", "level": 0, "level_name": "", "target": 0, "target_name": ""}

# Keep old name for compatibility with rest of file
def predict_from_sr(entry_price, monthly_high, monthly_low, weekly_lows, weekly_highs, high_7d, low_7d):
    w_low = min(weekly_lows) if weekly_lows else 0
    w_high = max(weekly_highs) if weekly_highs else 0
    # Daily approx from 7d - will be refined in run_once, use weekly/monthly for now
    r = predict_from_levels(entry_price, monthly_high, monthly_low, w_high, w_low, high_7d, low_7d)
    # Keep fields old code expects
    r["score"] = 80 if r["side"] != "NO_TRADE" else 0
    r["confidence_pct"] = 80 if r["side"] != "NO_TRADE" else 50
    r["reasons"] = [f"{r['level_name']} -> {r['target_name']}"] if r["side"] != "NO_TRADE" else ["Middle - no level"]
    r["pos_in_month_pct"] = 50
    r["nearest_sup_pct"] = 0
    r["nearest_res_pct"] = 0
    r["room_up_pct"] = 10
    r["room_down_pct"] = 10
    return r

def get_mexc_kline(sym, interval):
    try:
        url = f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}"
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}
        resp = requests.get(url, timeout=10, headers=headers)
        if not resp.text.strip().startswith("{"):
            return []
        r = resp.json()
        data = r.get("data", {}) if isinstance(r, dict) else {}
        if isinstance(data, dict) and "time" in data:
            candles = []
            for i in range(len(data["time"])):
                candles.append({"time": data["time"][i], "open": float(data["open"][i]), "high": float(data["high"][i]), "low": float(data["low"][i]), "close": float(data["close"][i])})
            return candles
        if isinstance(data, list):
            candles = []
            for c in data:
                if isinstance(c, list) and len(c) >= 5:
                    candles.append({"time": c[0], "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
                elif isinstance(c, dict):
                    candles.append({"time": c.get("time", 0), "open": float(c.get("open", 0) or 0), "high": float(c.get("high", 0) or 0), "low": float(c.get("low", 0) or 0), "close": float(c.get("close", 0) or 0)})
            return candles
        return []
    except Exception as e:
        print(f"MEXC PERP KLINE ERROR {sym} {interval}: {e}")
        return []

def get_bybit_kline(sym, interval):
    mapping = {"Month1": "M", "Week1": "W", "Day1": "D"}
    b_interval = mapping.get(interval, interval)
    try:
        url = f"https://api.bybit.com/v5/market/kline?category=linear&symbol={sym}USDT&interval={b_interval}&limit=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, timeout=10, headers=headers).json()
        lst = r.get("result", {}).get("list", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_bitget_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}
    g = mapping.get(interval, interval)
    try:
        url = f"https://api.bitget.com/api/v2/mix/market/candles?symbol={sym}USDT&granularity={g}&limit=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, timeout=10, headers=headers).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_okx_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}
    bar = mapping.get(interval, interval)
    try:
        url = f"https://www.okx.com/api/v5/market/candles?instId={sym}-USDT-SWAP&bar={bar}&limit=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, timeout=10, headers=headers).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_kline_any(sym, interval):
    for name, func in [("MEXC-PERPS", get_mexc_kline), ("BYBIT-PERPS", get_bybit_kline), ("BITGET-PERPS", get_bitget_kline), ("OKX-PERPS", get_okx_kline)]:
        candles = func(sym, interval)
        if candles and len(candles) >= 1:
            return candles, name
    return [], "NONE"

def get_gecko_90d(gecko_id):
    try:
        url = f"https://api.coingecko.com/api/v3/coins/{gecko_id}/market_chart?vs_currency=usd&days=90"
        r = requests.get(url, timeout=20).json()
        if isinstance(r, dict) and "status" in r:
            return []
        prices = r.get("prices", [])
        return [p[1] for p in prices]
    except Exception as e:
        print(f"GECKO 90D ERROR {gecko_id}: {e}")
        return []

def get_monthly_weekly(sym, gecko_id, current_price):
    monthly_low = 0; monthly_high = 0; weekly_lows = []; weekly_highs = []; source = "NONE"
    month_candles, month_source = get_kline_any(sym, "Month1")
    week_candles, week_source = get_kline_any(sym, "Week1")
    day_candles, day_source = get_kline_any(sym, "Day1")
    daily_low = 0; daily_high = 0
    if day_candles:
        daily_low = min([c["low"] for c in day_candles[-2:] if c["low"] > 0]) if day_candles else 0
        daily_high = max([c["high"] for c in day_candles[-2:] if c["high"] > 0]) if day_candles else 0
    if month_candles:
        last_months = month_candles[-2:] if len(month_candles) >= 2 else month_candles
        monthly_low = min([c["low"] for c in last_months if c["low"] > 0])
        monthly_high = max([c["high"] for c in last_months if c["high"] > 0])
        source = month_source
    if week_candles:
        weekly_lows = [c["low"] for c in week_candles[-3:] if c["low"] > 0]
        weekly_highs = [c["high"] for c in week_candles[-3:] if c["high"] > 0]
        if source == "NONE": source = week_source
    if monthly_low == 0 or not weekly_lows:
        if gecko_id:
            prices_90d = get_gecko_90d(gecko_id)
            if prices_90d and len(prices_90d) >= 30:
                if monthly_low == 0:
                    monthly_low = min(prices_90d[-30:]); monthly_high = max(prices_90d[-30:])
                    source = source + "+GECKO" if source != "NONE" else "COINGECKO-BACKUP"
                if not weekly_lows:
                    chunks = [prices_90d[i:i+7] for i in range(0, len(prices_90d), 7)]
                    weekly_lows = [min(ch) for ch in chunks[-3:] if ch]
                    weekly_highs = [max(ch) for ch in chunks[-3:] if ch]
    if monthly_low == 0:
        return {"monthly_low": 0, "monthly_high": 0, "weekly_lows": [], "weekly_highs": [], "daily_low": 0, "daily_high": 0, "source": "NONE", "has_data": False}
    # Volatility for sorting Top 3 - only used to rank, not to filter
    vol_score = (monthly_high - monthly_low) / monthly_low if monthly_low > 0 else 0
    return {"monthly_low": monthly_low, "monthly_high": monthly_high, "weekly_lows": weekly_lows, "weekly_highs": weekly_highs, "daily_low": daily_low, "daily_high": daily_high, "source": source, "has_data": True, "vol_score": vol_score}

def get_tracker():
    t = load_json(TRACKER_FILE, {"wins": 0, "losses": 0, "total_pnl_pct": 0.0, "history": []})
    if not isinstance(t, dict): t = {"wins": 0, "losses": 0, "total_pnl_pct": 0.0, "history": []}
    return t

def update_tracker(sym, side, group, result_pct, hit):
    t = get_tracker()
    if result_pct >= 0: t["wins"] += 1
    else: t["losses"] += 1
    t["total_pnl_pct"] = round(t.get("total_pnl_pct", 0) + result_pct, 2)
    t["history"].append({"sym": sym, "side": side, "group": group, "hit": hit, "pnl_pct": round(result_pct, 2), "time": datetime.now(TZ).isoformat()})
    save_json(TRACKER_FILE, t)
    total = t["wins"] + t["losses"]
    win_rate = (t["wins"] / total * 100) if total > 0 else 0
    msg = f"\n\n📊 Record: {t['wins']}W - {t['losses']}L | Win: {win_rate:.0f}% | Total: {t['total_pnl_pct']:+.1f}%"
    return msg

def get_group(cap_at_low):
    if cap_at_low < 200_000_000: return "Small", 150.0, 45.0, 0.75
    elif cap_at_low <= 2_000_000_000: return "Mid", 100.0, 30.0, 0.60
    else: return "Big", 60.0, 20.0, 0.53

def get_tps_range(side, high, low, ret2, entry, sym="", group="Small", monthly_high=0, monthly_low=0, weekly_highs=[], weekly_lows=[]):
    # TPs FROM MONTHLY WALLS - kept from V900.3
    if monthly_high <= 0 or monthly_low <= 0:
        tp1_pct, tp2_pct, runner_pct, sl_pct = FIXED_TPS.get(group, (6.0, 12.0, 18.0, 7.0))
        if side == "SHORT":
            tp1 = entry * (1 - tp1_pct / 100); tp2 = entry * (1 - tp2_pct / 100); runner = entry * (1 - runner_pct / 100); sl = entry * (1 + sl_pct / 100)
        else:
            tp1 = entry * (1 + tp1_pct / 100); tp2 = entry * (1 + tp2_pct / 100); runner = entry * (1 + runner_pct / 100); sl = entry * (1 - sl_pct / 100)
        return tp1, tp2, runner, sl
    if side == "LONG":
        weekly_res = max([h for h in weekly_highs if h > entry], default=0) if weekly_highs else 0
        tp1 = weekly_res if weekly_res > entry else high
        tp2 = monthly_high
        runner = monthly_high * 1.05
        sl = entry * 0.93
        if (tp2 - entry) / entry * 100 < 3:
            tp2 = high
    else:
        weekly_sup = min([l for l in weekly_lows if l < entry], default=0) if weekly_lows else 0
        tp1 = weekly_sup if weekly_sup > 0 and weekly_sup < entry else low
        tp2 = monthly_low
        runner = monthly_low * 0.95
        sl = entry * 1.07
        if (entry - tp2) / entry * 100 < 3:
            tp2 = low
    print(f"{sym} V900.7 MONTHLY TP - {group} {side} Entry {fmt(entry)} TP1 {fmt(tp1)} TP2 {fmt(tp2)} Runner {fmt(runner)} SL {fmt(sl)}")
    return tp1, tp2, runner, sl

def get_low_3d(spark):
    if not spark: return 0
    cut = max(1, int(len(spark) * 3 / 7))
    window = spark[-cut:]
    return min(window)

def parse_mexc_24h_change(t):
    for key in ["riseFallRate", "riseFallRate24", "priceChangePercent", "change24", "riseFallValueRate"]:
        if key in t and t.get(key) is not None:
            try:
                v = float(t.get(key))
                if abs(v) < 2: return v * 100.0
                return v
            except: continue
    return 0.0

def get_global_data():
    result = {}
    for page in [1, 2, 3, 4]:
        try:
            r = requests.get(f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}&price_change_percentage=7d&sparkline=true", timeout=20).json()
            for c in r:
                sym = c.get("symbol","").upper()
                if sym not in result:
                    spark = c.get("sparkline_in_7d", {}).get("price", []) or []
                    result[sym] = {"cap_now": c.get("market_cap",0) or 0, "global_price": c.get("current_price",0) or 0, "global_vol": c.get("total_volume",0) or 0, "gecko_id": c.get("id"), "spark_7d": spark}
        except Exception as e:
            print(f"GLOBAL API ERROR page {page}: {e}")
            break
    return result

def get_mexc_perps():
    SKIP_SUFFIX = ["STOCK", "STOCKS"]
    SKIP_EXACT = {"XAU","XAG","NVIDIA","ANTHROPIC","OPENAI","SPX","NASDAQ","DJI","US100","US30","GOLD","SILVER","OIL","BTCDOM"}
    r = requests.get("https://contract.mexc.com/api/v1/contract/ticker", timeout=20).json()
    data_list = r.get("data",[]) if isinstance(r, dict) else r
    movers = {}
    for t in data_list:
        sym_raw = t.get('symbol','')
        if "_USDT" not in sym_raw: continue
        sym = sym_raw.replace("_USDT","")
        if sym in ["BTC","ETH","BNB","SOL","XRP","DOGE"]: continue
        if sym in SKIP_EXACT: continue
        if any(sym.endswith(s) for s in SKIP_SUFFIX): continue
        if "STOCK" in sym: continue
        try:
            price = float(t.get('lastPrice',0) or 0)
            amount24 = float(t.get('amount24',0) or 0)
            volume24 = float(t.get('volume24',0) or 0)
            vol = amount24 if amount24 > 1000 else volume24 * price
        except: continue
        if price == 0: continue
        change_24h = parse_mexc_24h_change(t)
        movers[sym] = {"price": price, "vol": vol, "symbol": sym_raw, "change_24h": change_24h}
    return movers

def analyze_outcome(sig, cur, days):
    entry = sig.get("price", 0); tp1 = sig.get("tp1", 0); high_7d = sig.get("high_7d", entry)
    if entry == 0 or tp1 == 0: return 30, "Unknown - no data", "WAIT", 0, 40, 30
    total_dist = abs(entry - tp1)
    moved = abs(entry - cur) if (sig.get("side")=="SHORT" and cur < entry) or (sig.get("side")=="LONG" and cur > entry) else -abs(cur - entry)
    progress = max(0, min(100, (moved / total_dist * 100) if total_dist > 0 else 0))
    if progress >= 70: p_tp1, p_chop, p_sl = 65, 25, 10; cause = "On track - move in progress"
    elif progress >= 40: p_tp1, p_chop, p_sl = 45, 35, 20; cause = "Slowing - stalled"
    elif progress >= 20: p_tp1, p_chop, p_sl = 30, 45, 25; cause = "Momentum lost"
    else:
        if (sig.get("side")=="SHORT" and cur >= entry) or (sig.get("side")=="LONG" and cur <= entry): p_tp1, p_chop, p_sl = 15, 35, 50; cause = "Invalidated"
        else: p_tp1, p_chop, p_sl = 20, 50, 30; cause = "Dead - chop"
    if days >= 5 and progress < 50: p_tp1 = max(10, p_tp1 - 15); p_chop = p_chop + 10
    if sig.get("side")=="SHORT":
        if cur >= high_7d or cur >= entry * 1.05: next_sig = "INVALIDATED - DO NOT RE-SHORT"
        elif progress >= 50: next_sig = f"HOLD / RE-SHORT ON BOUNCE to {fmt(cur * 1.12)}"
        elif progress >= 20: next_sig = "WAIT - Shed never started"
        else: next_sig = "NO TRADE - Chop"
    else:
        low_7d = sig.get("low_7d", entry)
        if cur <= low_7d or cur <= entry * 0.95: next_sig = "INVALIDATED - DO NOT RE-LONG"
        elif progress >= 50: next_sig = f"HOLD / RE-LONG ON DIP to {fmt(cur * 0.88)}"
        elif progress >= 20: next_sig = "WAIT - Bounce never started"
        else: next_sig = "NO TRADE - Chop"
    return p_tp1, cause, next_sig, progress, p_chop, p_sl

def analyze_sl(sig, cur, days):
    entry = sig.get("price", 0); high_7d = sig.get("high_7d", entry); low_7d = sig.get("low_7d", entry); side = sig.get("side","SHORT")
    if side == "SHORT":
        if cur >= high_7d: cause = "Invalidated - broke above 7d high."; p_pump_again, p_dump, p_chop = 70, 15, 15; next_sig = "DO NOT RE-SHORT - Pump alive"
        elif cur >= entry: cause = "Shed failed - reclaimed entry."; p_pump_again, p_dump, p_chop = 55, 25, 20; next_sig = "DO NOT RE-SHORT immediately"
        else: cause = "SL hit on wick"; p_pump_again, p_dump, p_chop = 35, 40, 25; next_sig = "WICK SL - Can re-short on bounce"
    else:
        if cur <= low_7d: cause = "Invalidated - broke below 7d low."; p_pump_again, p_dump, p_chop = 15, 70, 15; next_sig = "DO NOT RE-LONG - Dump alive"
        elif cur <= entry: cause = "Bounce failed - fell below entry."; p_pump_again, p_dump, p_chop = 25, 55, 20; next_sig = "DO NOT RE-LONG immediately"
        else: cause = "SL hit on wick"; p_pump_again, p_dump, p_chop = 40, 35, 25; next_sig = "WICK SL - Can re-long on dip"
    return cause, next_sig, p_pump_again, p_dump, p_chop

def check_active_tps(active, mexc, global_data):
    # KEPT EXACTLY FROM V900.3 - no change
    history = load_json(HISTORY_FILE, [])
    if not isinstance(history, list): history = []
    now = datetime.now(TZ)
    to_remove = []
    for sym, sig in list(active.items()):
        cur = None
        if sym in mexc: cur = mexc[sym]["price"]
        elif sym in global_data: cur = global_data[sym]["global_price"]
        if not cur: continue
        entry = sig.get("price", 0)
        if not entry: continue
        try:
            t = datetime.fromisoformat(str(sig.get("time","")).replace("Z","+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=TZ)
            days = (now - t).total_seconds() / 86400
        except: days = 0
        side = sig.get("side", "SHORT")
        tp1, tp2, runner, sl = sig.get("tp1",0), sig.get("tp2",0), sig.get("runner",0), sig.get("sl",0)
        group = sig.get("group","Small")
        expected = EXPECTED_DAYS.get(group, "3-5 days")
        leg = sig.get("leg", 1)
        if leg == 2 and not sig.get("leg2_active"):
            tp2_hit = (cur <= tp2) if side == "SHORT" else (cur >= tp2)
            runner_hit = (cur <= runner) if side == "SHORT" else (cur >= runner)
            if runner_hit or tp2_hit:
                hit_label = "RUNNER HIT WITHOUT LEG 2" if runner_hit else "TP2 HIT WITHOUT LEG 2"
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                tracker_msg = update_tracker(sym, side, group, pct, hit_label)
                send_telegram(f"✅ <b>{sym} {hit_label}</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
                record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit_label, "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                continue
        if leg == 2 and not sig.get("leg2_active"):
            tp1_price = sig.get("tp1_hit_price", tp1); bounce_target = sig.get("bounce_target", 0); bounce_high = sig.get("bounce_high", 0); bounce_done = sig.get("bounce_done", False)
            if side == "SHORT":
                if cur > bounce_high: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur >= bounce_target:
                    sig["bounce_done"] = True
                    send_telegram(f"📈 <b>{sym} LEG 2 - BOUNCE REACHED</b>\nTP1 {fmt(tp1_price)} -> Bounced to {fmt(cur)}\nWait for rejection.")
                    continue
                if bounce_done and cur <= bounce_high * (1 - LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 1.02, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("low_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY SHORT {sym}</b>\nEntry: {fmt(new_entry)}\nSL: {fmt(new_sl)}\nTP: {fmt(new_tp2)}")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()})
                    continue
                if days >= MAX_ACTIVE_DAYS:
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b>\nTP1 hit, no bounce in {days:.1f}d.")
                continue
            else:
                if cur < bounce_high or bounce_high == 0: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur <= bounce_target:
                    sig["bounce_done"] = True
                    send_telegram(f"📉 <b>{sym} LEG 2 - DIP REACHED</b>\nTP1 {fmt(tp1_price)} -> Dipped to {fmt(cur)}\nWait for hold.")
                    continue
                if bounce_done and cur >= bounce_high * (1 + LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 0.98, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("high_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY LONG {sym}</b>\nEntry: {fmt(new_entry)}\nSL: {fmt(new_sl)}\nTP: {fmt(new_tp2)}")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()})
                    continue
                if days >= MAX_ACTIVE_DAYS:
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b>\nTP1 hit, no dip in {days:.1f}d.")
                continue
        hit = None
        if sig.get("leg2_active"):
            if side == "SHORT":
                if cur <= runner: hit = "RUNNER"
                elif cur <= tp2: hit = "TP2"
                elif cur <= tp1: hit = "TP1-LEG2"
                elif cur >= sl: hit = "SL-LEG2"
            else:
                if cur >= runner: hit = "RUNNER"
                elif cur >= tp2: hit = "TP2"
                elif cur >= tp1: hit = "TP1-LEG2"
                elif cur <= sl: hit = "SL-LEG2"
        else:
            if side == "SHORT":
                if cur <= runner: hit = "RUNNER"
                elif cur <= tp2: hit = "TP2"
                elif cur <= tp1: hit = "TP1"
                elif cur >= sl: hit = "SL"
            else:
                if cur >= runner: hit = "RUNNER"
                elif cur >= tp2: hit = "TP2"
                elif cur >= tp1: hit = "TP1"
                elif cur <= sl: hit = "SL"
        if not hit and days >= WARNING_DAY and not sig.get("warned_5d") and not sig.get("leg2_active"):
            p_tp1, cause, next_sig, progress, p_chop, p_sl = analyze_outcome(sig, cur, days)
            pct_now = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
            send_telegram(f"⚠️ <b>{sym} Day {days:.1f} WARNING</b>\nNow: {fmt(cur)} | Result: {pct_now:+.1f}% | Progress: {progress:.0f}%\n{cause}")
            sig["warned_5d"] = True
        if not hit and days >= MAX_ACTIVE_DAYS: hit = "EXPIRED"
        if hit:
            if hit == "TP1" and not sig.get("leg2_active"):
                if sig.get("tp1_only"):
                    pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                    tracker_msg = update_tracker(sym, side, group, pct, "TP1-ONLY")
                    send_telegram(f"✅ <b>{sym} TP1 HIT - CLOSE ALL</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1-ONLY", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    continue
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                if side == "SHORT":
                    bounce_target = round(cur * (1 + LEG2_BOUNCE_PCT), 8)
                    bounce_msg = f"Wait for bounce to {fmt(bounce_target)} then re-enter to TP2 {fmt(tp2)}"
                else:
                    bounce_target = round(cur * (1 - LEG2_BOUNCE_PCT), 8)
                    bounce_msg = f"Wait for dip to {fmt(bounce_target)} then re-enter to TP2 {fmt(tp2)}"
                send_telegram(f"✅ <b>{sym} TP1 HIT - SELL HALF</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%\n{bounce_msg}")
                sig.update({"leg": 2, "tp1_hit_price": cur, "bounce_target": bounce_target, "bounce_high": cur, "bounce_done": False, "leg2_active": False, "warned_5d": False, "time": now.isoformat(), "sl": entry})
                continue
            record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit, "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
            history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
            pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
            if hit == "EXPIRED":
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"⏰ <b>{sym} EXPIRED</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nResult: {pct:+.1f}%{tracker_msg}")
            elif hit in ("SL", "SL-LEG2"):
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"🛑 <b>{sym} SL HIT</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nLoss: {pct:+.1f}%{tracker_msg}")
            else:
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"✅ <b>{sym} {hit} HIT</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
    for sym in to_remove:
        if sym in active: del active[sym]
    return active

def run_once():
    active = load_json(ACTIVE_FILE, {})
    now = datetime.now(TZ)
    fresh = {}
    for k,v in active.items():
        try:
            t = datetime.fromisoformat(str(v.get("time","")).replace("Z","+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=TZ)
            if (now - t).total_seconds() < MAX_ACTIVE_DAYS*24*3600: fresh[k]=v
        except: fresh[k]=v
    active = fresh
    print(f"Active: {len(active)} - {list(active.keys())}")
    global_data = get_global_data()
    mexc = get_mexc_perps()
    print(f"MEXC perps: {len(mexc)} | Global: {len(global_data)}")
    active = check_active_tps(active, mexc, global_data)
    candidates = []
    for sym, m in mexc.items():
        if sym in active:
            print(f"{sym} SKIP - Already active")
            continue
        if is_in_cooldown(sym):
            continue
        price_exec = m["price"]; vol_local = m["vol"]
        g = global_data.get(sym, {})
        cap_now = g.get("cap_now", 0); global_price = g.get("global_price", price_exec); global_vol = g.get("global_vol", vol_local)
        gecko_id = g.get("gecko_id")
        if cap_now == 0 or global_price == 0:
            print(f"{sym} SKIP - No global data"); continue
        spark = g.get("spark_7d", [])
        if not spark:
            print(f"{sym} SKIP - No 7d sparkline"); continue
        if max(global_vol, vol_local) < MIN_VOLUME:
            print(f"{sym} SKIP - Vol < $5M"); continue

        # --- V900.7 LEVELS ONLY: No pumped/shed/spike filters here ---
        mw = get_monthly_weekly(sym, gecko_id, price_exec)
        if not mw.get("has_data"):
            print(f"{sym} SKIP - No Monthly/Weekly data"); continue
        monthly_low = mw["monthly_low"]; monthly_high = mw["monthly_high"]
        weekly_lows = mw["weekly_lows"]; weekly_highs = mw["weekly_highs"]
        daily_low = mw["daily_low"]; daily_high = mw["daily_high"]
        vol_score = mw.get("vol_score", 0)  # For Top 3 sorting only, not a filter

        low_7d = min(spark); high_7d = max(spark)
        cap_at_low = cap_now * (low_7d / global_price) if global_price > 0 else cap_now
        group, _, expected_shed, ret2 = get_group(cap_at_low)

        # PREDICT FROM LEVELS ONLY
        pred = predict_from_levels(price_exec, monthly_high, monthly_low, max(weekly_highs) if weekly_highs else 0, min(weekly_lows) if weekly_lows else 0, daily_high, daily_low)
        if pred["side"] == "NO_TRADE":
            print(f"{sym} SKIP - Middle, no level")
            continue
        side = pred["side"]
        print(f"{sym} LEVELS - {pred['level_name']} {fmt(pred['level'])} -> Predict {side} to {pred['target_name']} {fmt(pred['target'])} | VolScore {vol_score:.2f}")

        entry_price = price_exec; entry_high = round(price_exec * 1.02, 8); entry_low = round(price_exec * 0.98, 8); valid_until = now + timedelta(hours=1)
        tp1, tp2, runner, sl = get_tps_range(side, high_7d, low_7d, ret2, entry_price, sym=sym, group=group, monthly_high=monthly_high, monthly_low=monthly_low, weekly_highs=weekly_highs, weekly_lows=weekly_lows)
        tp1, tp2, runner, sl = round(tp1, 8), round(tp2, 8), round(runner, 8), round(sl, 8)
        if side == "LONG" and tp1 <= entry_price:
            print(f"{sym} SKIP - TP1 ALREADY PASSED"); continue
        if side == "SHORT" and tp1 >= entry_price:
            print(f"{sym} SKIP - TP1 ALREADY PASSED"); continue
        emoji = "🔴" if side == "SHORT" else "🟢"
        candidates.append({"sym": sym, "side": side, "mode": "LEVELS", "price": entry_price, "entry_high": entry_high, "entry_low": entry_low, "valid_until": valid_until, "cap_at_low": cap_at_low, "cap_now": cap_now, "group": group, "low_7d": low_7d, "high_7d": high_7d, "sl": sl, "tp1": tp1, "tp2": tp2, "runner": runner, "reason": f"{pred['level_name']} -> {pred['target_name']}", "emoji": emoji, "vol": max(global_vol, vol_local), "expected_shed": expected_shed, "ret2": ret2, "tp1_only": False, "weekly_lows": weekly_lows, "mw_source": mw["source"], "pred": pred, "vol_score": vol_score, "level_name": pred["level_name"], "target_name": pred["target_name"]})

    if candidates:
        # --- TOP 3 MOST VOLATILE ONLY ---
        candidates.sort(key=lambda x: x["vol_score"], reverse=True)
        top_signals = candidates[:MAX_SIGNALS_PER_SCAN]
        for c in candidates[len(top_signals):]:
            print(f"SKIPPED - {c['sym']} VolScore {c['vol_score']:.2f} - weaker than Top 3")
        for best in top_signals:
            sym = best["sym"]
            pred = best["pred"]
            signal = {"sym": sym, "side": best["side"], "price": best["price"], "entry_high": best["entry_high"], "entry_low": best["entry_low"], "valid_until": best["valid_until"].isoformat(), "cap_at_low": best["cap_at_low"], "group": best["group"], "low_7d": best["low_7d"], "high_7d": best["high_7d"], "sl": best["sl"], "tp1": best["tp1"], "tp2": best["tp2"], "runner": best["runner"], "reason": best["reason"], "time": now.isoformat(), "warned_5d": False, "leg": 1, "leg2_active": False, "tp1_only": False, "mw_source": best["mw_source"]}
            active[sym] = signal
            # SIMPLE TELEGRAM - kept from V900.3 PATCH C
            if best["side"] == "SHORT":
                why = f"{best['level_name']}, going down."
                overall = f"Target: {best['target_name']}."
                label = "LEVELS"
            else:
                why = f"{best['level_name']}, going up."
                overall = f"Target: {best['target_name']}."
                label = "LEVELS"
            msg = (f"{best['emoji']} <b>{best['side']} {sym} - {label}</b>\n"
                   f"Entry: {fmt(best['price'])}\n"
                   f"SL: {fmt(best['sl'])}\n"
                   f"TP: {fmt(best['tp2'])}\n"
                   f"\n{why}\n{overall}")
            send_telegram(msg)
            print(f"{sym} {best['side']} - BEST SIGNAL SENT - LEVELS - VolScore {best['vol_score']:.2f}")
    save_json(ACTIVE_FILE, active)
    print(f"Done - Active: {len(active)}")

if __name__ == "__main__":
    run_once()
