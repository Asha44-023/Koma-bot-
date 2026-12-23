# V900.3 FINAL - PERPS ONLY - BINANCE OUT - MULTI-EXCHANGE MONTHLY/WEEKLY
# V900.3 PATCHED - KEEP V900.3 - DO NOT RENAME
# PATCH A-C KEPT: TPs FROM MONTHLY WALLS, SIMPLE TELEGRAM, SL 10%
# PATCH D: MONTHLY ONLY - Only Monthly Support / Resistance
# PATCH E: MAX 5 ACTIVE - If 5 already open, send 0 new
# PATCH F: STABLECOINS BLOCKED - USDC/USDT/DAI etc never signal
# PATCH G: TP CAPPED AT 50% - No more +372% TP
# PATCH H: SL COOLDOWN - After SL, block re-entry for 24h. No instant KITE re-entry.
# PATCH I: WIDER SCAN - Junction tolerance 3.5%, SL 10%, Cap 5
# PATCH J: VOLATILE ONLY - Pump % must be >= 100% - DISABLED IN PATCH M FOR CONSOLIDATION
# PATCH K: 5 LONG + 5 SHORT - Top and Bottom both, split slots
# PATCH L: MONTHLY FACE + WEEKLY SMALL CANDLES - Signal AHEAD, Both Ways
# PATCH M: FIX PATCH L FILTERS - Face tol 10%, Weekly small 20%, Pump filter OFF
# PATCH N: NO CLEAR FACE = SKIP - If Monthly range < 30%, Bottom and Ceiling overlap, bot must NOT guess. Fixes CT wrong SHORT.
# PATCH Q: MONSTER HUNT - Old Logic + Fast Filter - ATR>20%, Proven 100% in a day, Pumped +50% to Ceiling / Dumped -30% to Bottom in 7d
# PATCH R: FIX WEEKLY BLOCK - Monster coins never have small weekly candles. For monsters, weekly <20% is REMOVED. Monthly Face + Monster = SIGNAL.
# PATCH S: FIX ATR LAG + FACE TOO TIGHT - ATR uses 3 days not 14 days (shows NOW not 2 weeks ago), Monthly Face widened to 20% for monsters. Fixes BASED blocked at ATR 10.3% though it pumped +53%.
# PATCH T: NO DUPLICATE - Fixes O sent twice at 1.1105 and 1.1128. Bot now saves sent.json, blocks same coin within 1h even if 2 GitHub runs overlap.
# PATCH U: WICK-PROOF SL + FIB BOUNCE + TP ZONES - SL = Level + 1.5x ATR1D, Close-Only (2 scans), TPs = Zones not single price, Re-entry = 38.2% Fib Zone. Fixes O SL 1.22408 wicked, Bounce 0.74256 too shallow vs real 0.8319.
# PATCH V2: S/R BREAK FLIP - If LONG at Support breaks below, flip to SHORT. If SHORT at Resistance breaks above, flip to LONG. No break + invalid TP/SL = SKIP. Never send negative SL or TP on wrong side of entry.
# PATCH V3: S/R FROM LAST CLOSED MONTH - Monthly High/Low = last closed month, not current open month. Fixes JELLYJELLY pump moving resistance to 0.08 and missing the top. Works for all coins.
# PATCH VOLATILE: Random volatile coins - Bot filters for you
# If No Monthly face BUT MONSTER + pumped 150%+ in 1 day + Vol > $5M + over-pumped 7d
# Bot sends VOLATILE signal, HALF SIZE if just listed. Monthly logic untouched.
import json, os, requests, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Africa/Nairobi")
UTC = timezone.utc
ACTIVE_FILE = "active.json"
HISTORY_FILE = "movers_history.json"
TRACKER_FILE = "tracker.json"
SENT_FILE = "sent.json"

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")

MIN_VOLUME = 5000000
MAX_ACTIVE_DAYS = 7
WARNING_DAY = 5
MAX_SIGNALS_PER_SCAN = 5
MAX_ACTIVE = 10
MAX_LONG = 5
MAX_SHORT = 5
MIN_PUMP_PCT = 100.0
GROUP_RANK = {"Big": 3, "Mid": 2, "Small": 1}

Q_MIN_ATR_PCT = 20.0
Q_ATR_PERIOD = 3
Q_MIN_1D_RANGE_PCT = 100.0
Q_MIN_PUMP_7D_SHORT = 50.0
Q_MIN_DUMP_7D_LONG = -30.0
Q_FACE_TOL = 0.20
DUPLICATE_BLOCK_HOURS = 1.0
U_SL_ATR_MULT = 1.5
U_SL_CONFIRM_SCANS = 2
U_FIB_LOW = 0.236
U_FIB_BEST = 0.382
U_TP_ZONE_PCT = 0.03
U_LEG2_CONFIRM_PCT = 0.02

VOLATILE_MIN_1D = 150.0
VOLATILE_MAX_PER_SCAN = 2
VOLATILE_TP_PCT = 20.0
VOLATILE_SL_PCT = 10.0
VOLATILE_HOLD = "HOLD MAX 1 DAY - Close before funding"

STABLECOINS = {"USDT","USDC","DAI","FDUSD","TUSD","USDE","USDS","USD1","PYUSD","GUSD","FRAX","LUSD","SUSDE","WBTC","CBBTC","EURC","XUSD","AUSD","USDG","USDD"}
EXPECTED_DAYS = {"Small": "3-5 days", "Mid": "2-4 days", "Big": "1-3 days"}
LEG2_BOUNCE_PCT = 0.12
LEG2_CONFIRM_PCT = 0.02
FIXED_TPS = {"Small": (8.0, 16.0, 25.0, 10.0), "Mid": (6.0, 12.0, 18.0, 10.0), "Big": (4.0, 8.0, 12.0, 10.0)}

def load_json(path, default):
    try:
        with open(path) as f:
            data = json.load(f)
            if isinstance(default, list) and not isinstance(data, list): return []
            if isinstance(default, dict) and not isinstance(data, dict): return {}
            return data
    except: return default

def save_json(path, data):
    with open(path, "w") as f: json.dump(data, f, indent=2)

def send_telegram(msg):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM ERROR: Token/Chat missing"); return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=10)
        print(f"TELEGRAM: {r.status_code} {r.text[:200]}")
    except Exception as e: print(f"TELEGRAM EXCEPTION: {e}")

def fmt(p): return f"{p:.8f}".rstrip('0').rstrip('.')

def calc_zone(center, atr_pct_1d):
    half = center * max(U_TP_ZONE_PCT, (atr_pct_1d / 100.0 * 0.25)) if center else 0
    return (center - half, center + half)

def calc_fib_bounce(entry, tp1_low, side):
    rng = abs(entry - tp1_low)
    if side == "SHORT":
        return tp1_low + rng * U_FIB_LOW, tp1_low + rng * U_FIB_BEST, rng
    else:
        return tp1_low - rng * U_FIB_BEST, tp1_low - rng * U_FIB_LOW, rng

def was_sent_recently(sym):
    sent = load_json(SENT_FILE, {})
    if not isinstance(sent, dict): return False
    ts_str = sent.get(sym)
    if not ts_str: return False
    try:
        t = datetime.fromisoformat(str(ts_str).replace("Z","+00:00"))
        if t.tzinfo is None: t = t.replace(tzinfo=TZ)
        hours = (datetime.now(TZ) - t).total_seconds() / 3600
        if hours < DUPLICATE_BLOCK_HOURS:
            print(f"{sym} SKIP - PATCH T DUPLICATE - Already sent {hours*60:.0f}m ago, wait 1h"); return True
    except: pass
    return False

def mark_sent(sym):
    sent = load_json(SENT_FILE, {})
    if not isinstance(sent, dict): sent = {}
    sent[sym] = datetime.now(TZ).isoformat()
    now = datetime.now(TZ)
    for k in list(sent.keys()):
        try:
            t = datetime.fromisoformat(str(sent[k]).replace("Z","+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=TZ)
            if (now - t).total_seconds() > 7200: del sent[k]
        except: del sent[k]
    save_json(SENT_FILE, sent)

def is_in_cooldown(sym):
    history = load_json(HISTORY_FILE, [])
    if not isinstance(history, list): return False
    now = datetime.now(TZ)
    for rec in reversed(history[-20:]):
        if rec.get("sym") != sym: continue
        hit = str(rec.get("hit", ""))
        if "TP2" in hit or "RUNNER" in hit or "SL" in hit:
            try:
                t_out = datetime.fromisoformat(str(rec.get("time_out","")).replace("Z","+00:00"))
                if t_out.tzinfo is None: t_out = t_out.replace(tzinfo=TZ)
                hours = (now - t_out).total_seconds() / 3600
                if hours < 24:
                    print(f"{sym} SKIP - COOLDOWN - {hit} hit {hours:.1f}h ago, wait 24h"); return True
            except: pass
    return False

def check_weekly_consolidation(weekly_candles, monthly_low, monthly_high, price):
    if not weekly_candles or len(weekly_candles) < 1: return False, 0, "NONE"
    if monthly_low > 0 and monthly_high > 0:
        monthly_range_pct = (monthly_high - monthly_low) / monthly_low * 100
        if monthly_range_pct < 30.0: return False, 0, "NONE"
    tol = 0.10
    near_low = abs(price - monthly_low) / monthly_low < tol if monthly_low > 0 else False
    near_high = abs(price - monthly_high) / monthly_high < tol if monthly_high > 0 else False
    if near_low and near_high: return False, 0, "NONE"
    if not near_low and not near_high: return False, 0, "NONE"
    face = "LONG" if near_low else "SHORT"
    weeks = 0
    for c in reversed(weekly_candles[-3:]):
        lo = c.get("low", 0); hi = c.get("high", 0)
        if lo <= 0 or hi <= 0: continue
        rng = (hi - lo) / lo * 100
        if rng < 20.0: weeks += 1
        else: break
    if weeks >= 1: return True, weeks, face
    return False, 0, "NONE"

def check_monthly_face_only(monthly_low, monthly_high, price):
    if monthly_low <= 0 or monthly_high <= 0: return False, "NONE"
    monthly_range_pct = (monthly_high - monthly_low) / monthly_low * 100
    if monthly_range_pct < 30.0: return False, "NONE"
    tol = Q_FACE_TOL
    near_low = abs(price - monthly_low) / monthly_low < tol
    near_high = abs(price - monthly_high) / monthly_high < tol
    if near_low and near_high: return False, "NONE"
    if near_low: return True, "LONG"
    if near_high: return True, "SHORT"
    return False, "NONE"

def predict_from_levels(price, monthly_high, monthly_low):
    tol = 0.035
    def near(level):
        if level <= 0: return False
        return abs(price - level) / level < tol
    if near(monthly_low): return {"side": "LONG", "level": monthly_low, "level_name": "Monthly Support", "target": monthly_high, "target_name": "Monthly Resistance"}
    if near(monthly_high): return {"side": "SHORT", "level": monthly_high, "level_name": "Monthly Resistance", "target": monthly_low, "target_name": "Monthly Support"}
    if price < monthly_low: return {"side": "SHORT", "level": monthly_low, "level_name": "Broke Monthly Support", "target": monthly_low, "target_name": "Next Support"}
    if price > monthly_high: return {"side": "LONG", "level": monthly_high, "level_name": "Broke Monthly Resistance", "target": monthly_high, "target_name": "Next Resistance"}
    return {"side": "NO_TRADE", "level": 0, "level_name": "", "target": 0, "target_name": ""}

def predict_from_sr(entry_price, monthly_high, monthly_low, weekly_lows, weekly_highs, high_7d, low_7d):
    r = predict_from_levels(entry_price, monthly_high, monthly_low)
    r["score"] = 80 if r["side"] != "NO_TRADE" else 0
    r["confidence_pct"] = 80 if r["side"] != "NO_TRADE" else 50
    r["reasons"] = [f"{r['level_name']} -> {r['target_name']}"] if r["side"] != "NO_TRADE" else ["Middle - no Monthly level"]
    r["pos_in_month_pct"] = 50; r["nearest_sup_pct"] = 0; r["nearest_res_pct"] = 0; r["room_up_pct"] = 10; r["room_down_pct"] = 10
    return r

def get_mexc_kline(sym, interval):
    try:
        url = f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}"
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}
        resp = requests.get(url, timeout=10, headers=headers)
        if not resp.text.strip().startswith("{"): return []
        r = resp.json(); data = r.get("data", {}) if isinstance(r, dict) else {}
        if isinstance(data, dict) and "time" in data:
            candles = []
            for i in range(len(data["time"])): candles.append({"time": data["time"][i], "open": float(data["open"][i]), "high": float(data["high"][i]), "low": float(data["low"][i]), "close": float(data["close"][i])})
            return candles
        if isinstance(data, list):
            candles = []
            for c in data:
                if isinstance(c, list) and len(c) >= 5: candles.append({"time": c[0], "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
                elif isinstance(c, dict): candles.append({"time": c.get("time", 0), "open": float(c.get("open", 0) or 0), "high": float(c.get("high", 0) or 0), "low": float(c.get("low", 0) or 0), "close": float(c.get("close", 0) or 0)})
            return candles
        return []
    except Exception as e: print(f"MEXC PERP KLINE ERROR {sym} {interval}: {e}"); return []

def get_mexc_daily_365(sym):
    try:
        url = f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval=Day1&limit=1000"
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, timeout=15, headers=headers)
        if not resp.text.strip().startswith("{"): return []
        r = resp.json(); data = r.get("data", {}) if isinstance(r, dict) else {}
        if isinstance(data, dict) and "time" in data:
            candles = []
            for i in range(len(data["time"])): candles.append({"time": data["time"][i], "open": float(data["open"][i]), "high": float(data["high"][i]), "low": float(data["low"][i]), "close": float(data["close"][i])})
            return candles
        if isinstance(data, list):
            candles = []
            for c in data:
                if isinstance(c, list) and len(c) >= 5: candles.append({"time": c[0], "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
            return candles
        return []
    except Exception as e: print(f"MEXC DAILY 365 ERROR {sym}: {e}"); return []

def calc_atr_pct(candles, period=14):
    if len(candles) < period + 1: return 0
    trs = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]; l = candles[i]["low"]; pc = candles[i-1]["close"]
        trs.append(max(h-l, abs(h-pc), abs(l-pc)))
    if not trs: return 0
    atr = sum(trs[-period:]) / min(period, len(trs))
    price = candles[-1]["close"]
    if price <= 0: return 0
    return atr / price * 100

def check_monster(daily, face):
    if not daily or len(daily) < 30: return False, 0, 0, 0
    last365 = daily[-365:] if len(daily) >= 365 else daily
    closes = [c["close"] for c in last365]; price = closes[-1]
    max_1d = 0
    for c in last365:
        if c["low"] > 0:
            rng = (c["high"] - c["low"]) / c["low"] * 100
            if rng > max_1d: max_1d = rng
    atr_pct = calc_atr_pct(last365, Q_ATR_PERIOD)
    price_7d_ago = closes[-8] if len(closes) >= 8 else closes[0]
    move_7d = (price - price_7d_ago) / price_7d_ago * 100 if price_7d_ago > 0 else 0
    if atr_pct < Q_MIN_ATR_PCT: return False, atr_pct, max_1d, move_7d
    if max_1d < Q_MIN_1D_RANGE_PCT: return False, atr_pct, max_1d, move_7d
    if face == "SHORT" and move_7d < Q_MIN_PUMP_7D_SHORT: return False, atr_pct, max_1d, move_7d
    if face == "LONG" and move_7d > Q_MIN_DUMP_7D_LONG: return False, atr_pct, max_1d, move_7d
    return True, atr_pct, max_1d, move_7d

def get_bybit_kline(sym, interval):
    mapping = {"Month1": "M", "Week1": "W", "Day1": "D"}; b_interval = mapping.get(interval, interval)
    try:
        url = f"https://api.bybit.com/v5/market/kline?category=linear&symbol={sym}USDT&interval={b_interval}&limit=5"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"}).json()
        lst = r.get("result", {}).get("list", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst: candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_bitget_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}; g = mapping.get(interval, interval)
    try:
        url = f"https://api.bitget.com/api/v2/mix/market/candles?symbol={sym}USDT&granularity={g}&limit=5"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"}).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst: candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_okx_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}; bar = mapping.get(interval, interval)
    try:
        url = f"https://www.okx.com/api/v5/market/candles?instId={sym}-USDT-SWAP&bar={bar}&limit=5"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"}).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst: return []
        candles = []
        for c in lst: candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except: return []

def get_kline_any(sym, interval):
    for name, func in [("MEXC-PERPS", get_mexc_kline), ("BYBIT-PERPS", get_bybit_kline), ("BITGET-PERPS", get_bitget_kline), ("OKX-PERPS", get_okx_kline)]:
        candles = func(sym, interval)
        if candles and len(candles) >= 1: return candles, name
    return [], "NONE"

def get_gecko_90d(gecko_id):
    try:
        url = f"https://api.coingecko.com/api/v3/coins/{gecko_id}/market_chart?vs_currency=usd&days=90"
        r = requests.get(url, timeout=20).json()
        if isinstance(r, dict) and "status" in r: return []
        return [p[1] for p in r.get("prices", [])]
    except Exception as e: print(f"GECKO 90D ERROR {gecko_id}: {e}"); return []

def get_monthly_weekly(sym, gecko_id, current_price):
    monthly_low = 0; monthly_high = 0; weekly_lows = []; weekly_highs = []; source = "NONE"
    weekly_candles_full = []
    month_candles, month_source = get_kline_any(sym, "Month1")
    week_candles, week_source = get_kline_any(sym, "Week1")
    day_candles, day_source = get_kline_any(sym, "Day1")
    daily_low = 0; daily_high = 0
    if day_candles:
        daily_low = min([c["low"] for c in day_candles[-2:] if c["low"] > 0]) if day_candles else 0
        daily_high = max([c["high"] for c in day_candles[-2:] if c["high"] > 0]) if day_candles else 0
    if month_candles:
        if len(month_candles) >= 2:
            closed_month = month_candles[-2]
            monthly_low = closed_month["low"]; monthly_high = closed_month["high"]
        else:
            monthly_low = month_candles[-1]["low"]; monthly_high = month_candles[-1]["high"]
        source = month_source
    if week_candles:
        weekly_candles_full = week_candles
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
        return {"monthly_low": 0, "monthly_high": 0, "weekly_lows": [], "weekly_highs": [], "weekly_candles": [], "daily_low": 0, "daily_high": 0, "source": "NONE", "has_data": False}
    vol_score = (monthly_high - monthly_low) / monthly_low if monthly_low > 0 else 0
    return {"monthly_low": monthly_low, "monthly_high": monthly_high, "weekly_lows": weekly_lows, "weekly_highs": weekly_highs, "weekly_candles": weekly_candles_full, "daily_low": daily_low, "daily_high": daily_high, "source": source, "has_data": True, "vol_score": vol_score}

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
    total = t["wins"] + t["losses"]; win_rate = (t["wins"] / total * 100) if total > 0 else 0
    return f"\n\n📊 Record: {t['wins']}W - {t['losses']}L | Win: {win_rate:.0f}% | Total: {t['total_pnl_pct']:+.1f}%"

def get_group(cap_at_low):
    if cap_at_low < 200_000_000: return "Small", 150.0, 45.0, 0.75
    elif cap_at_low <= 2_000_000_000: return "Mid", 100.0, 30.0, 0.60
    else: return "Big", 60.0, 20.0, 0.53

def get_tps_range(side, high, low, ret2, entry, sym="", group="Small", monthly_high=0, monthly_low=0, weekly_highs=[], weekly_lows=[], atr_1d_pct=0):
    if monthly_high <= 0 or monthly_low <= 0:
        tp1_pct, tp2_pct, runner_pct, sl_pct = FIXED_TPS.get(group, (6.0, 12.0, 18.0, 10.0))
        if side == "SHORT":
            tp1 = entry * (1 - tp1_pct / 100); tp2 = entry * (1 - tp2_pct / 100); runner = entry * (1 - runner_pct / 100)
            sl = entry * (1 + max(sl_pct, atr_1d_pct * U_SL_ATR_MULT) / 100)
        else:
            tp1 = entry * (1 + tp1_pct / 100); tp2 = entry * (1 + tp2_pct / 100); runner = entry * (1 + runner_pct / 100)
            sl = entry * (1 - min(max(sl_pct, atr_1d_pct * U_SL_ATR_MULT), 40.0) / 100)
            sl = max(sl, entry * 0.05)
        return tp1, tp2, runner, sl
    if side == "LONG":
        weekly_res = max([h for h in weekly_highs if h > entry], default=0) if weekly_highs else 0
        tp1 = weekly_res if weekly_res > entry else high; tp2 = monthly_high; runner = monthly_high * 1.05
        atr_buffer = entry * (atr_1d_pct / 100 * U_SL_ATR_MULT) if atr_1d_pct else entry * 0.10
        atr_buffer = min(atr_buffer, entry * 0.40)
        sl = entry - max(atr_buffer, entry * 0.10); sl = max(sl, entry * 0.05)
        if (tp2 - entry) / entry * 100 < 3: tp2 = high
        tp2 = min(tp2, entry * 1.50); runner = min(runner, entry * 1.60); tp1 = min(tp1, entry * 1.30)
    else:
        weekly_sup = min([l for l in weekly_lows if l < entry], default=0) if weekly_lows else 0
        tp1 = weekly_sup if weekly_sup > 0 and weekly_sup < entry else low; tp2 = monthly_low; runner = monthly_low * 0.95
        atr_buffer = entry * (atr_1d_pct / 100 * U_SL_ATR_MULT) if atr_1d_pct else entry * 0.10
        atr_buffer = min(atr_buffer, entry * 0.40)
        sl = entry + max(atr_buffer, entry * 0.10)
        if (entry - tp2) / entry * 100 < 3: tp2 = low
        tp2 = max(tp2, entry * 0.50); runner = max(runner, entry * 0.40); tp1 = max(tp1, entry * 0.70)
    print(f"{sym} V900.3 PATCH U TP - {group} {side} Entry {fmt(entry)} TP1 {fmt(tp1)} TP2 {fmt(tp2)} Runner {fmt(runner)} SL {fmt(sl)} ATR1D {atr_1d_pct:.1f}%")
    return tp1, tp2, runner, sl

def get_low_3d(spark):
    if not spark: return 0
    cut = max(1, int(len(spark) * 3 / 7)); return min(spark[-cut:])

def parse_mexc_24h_change(t):
    for key in ["riseFallRate", "riseFallRate24", "priceChangePercent", "change24", "riseFallValueRate"]:
        if key in t and t.get(key) is not None:
            try:
                v = float(t.get(key))
                return v * 100.0 if abs(v) < 2 else v
            except: continue
    return 0.0

def get_global_data():
    result = {}
    for page in [1, 2, 3, 4]:
        try:
            r = requests.get(f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}&price_change_percentage=7d&sparkline=true", timeout=20).json()
            for c in r:
                sym = c.get("symbol","").upper()
                if sym in STABLECOINS: continue
                if sym not in result:
                    spark = c.get("sparkline_in_7d", {}).get("price", []) or []
                    result[sym] = {"cap_now": c.get("market_cap",0) or 0, "global_price": c.get("current_price",0) or 0, "global_vol": c.get("total_volume",0) or 0, "gecko_id": c.get("id"), "spark_7d": spark}
        except Exception as e: print(f"GLOBAL API ERROR page {page}: {e}"); break
    return result

def get_mexc_perps():
    SKIP_SUFFIX = ["STOCK", "STOCKS"]
    SKIP_EXACT = {"XAU","XAG","NVIDIA","ANTHROPIC","OPENAI","SPX","NASDAQ","DJI","US100","US30","GOLD","SILVER","OIL","BTCDOM"}
    r = requests.get("https://contract.mexc.com/api/v1/contract/ticker", timeout=20).json()
    data_list = r.get("data",[]) if isinstance(r, dict) else r; movers = {}
    for t in data_list:
        sym_raw = t.get('symbol','')
        if "_USDT" not in sym_raw: continue
        sym = sym_raw.replace("_USDT","")
        if sym in ["BTC","ETH","BNB","SOL","XRP","DOGE"]: continue
        if sym in STABLECOINS: continue
        if sym in SKIP_EXACT: continue
        if any(sym.endswith(s) for s in SKIP_SUFFIX): continue
        if "STOCK" in sym: continue
        try:
            price = float(t.get('lastPrice',0) or 0); amount24 = float(t.get('amount24',0) or 0); volume24 = float(t.get('volume24',0) or 0)
            vol = amount24 if amount24 > 1000 else volume24 * price
        except: continue
        if price == 0: continue
        movers[sym] = {"price": price, "vol": vol, "symbol": sym_raw, "change_24h": parse_mexc_24h_change(t)}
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
    history = load_json(HISTORY_FILE, [])
    if not isinstance(history, list): history = []
    now = datetime.now(TZ); to_remove = []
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
        tp1_lo = sig.get("tp1_lo", tp1 * 0.97 if side=="SHORT" else tp1); tp1_hi = sig.get("tp1_hi", tp1 if side=="SHORT" else tp1 * 1.03)
        tp2_lo = sig.get("tp2_lo", tp2 * 0.97 if side=="SHORT" else tp2); tp2_hi = sig.get("tp2_hi", tp2 if side=="SHORT" else tp2 * 1.03)
        group = sig.get("group","Small"); expected = EXPECTED_DAYS.get(group, "3-5 days"); leg = sig.get("leg", 1)
        if leg == 2 and not sig.get("leg2_active"):
            tp2_hit = (cur <= tp2_hi) if side == "SHORT" else (cur >= tp2_lo)
            runner_hit = (cur <= runner) if side == "SHORT" else (cur >= runner)
            if runner_hit or tp2_hit:
                hit_label = "RUNNER HIT WITHOUT LEG 2" if runner_hit else "TP2 HIT WITHOUT LEG 2"
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                tracker_msg = update_tracker(sym, side, group, pct, hit_label)
                send_telegram(f"✅ <b>{sym} {hit_label}</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
                history.append({"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit_label, "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}); save_json(HISTORY_FILE, history); to_remove.append(sym); continue
        if leg == 2 and not sig.get("leg2_active"):
            tp1_price = sig.get("tp1_hit_price", tp1); bounce_target = sig.get("bounce_target", 0); bounce_high = sig.get("bounce_high", 0); bounce_done = sig.get("bounce_done", False)
            bounce_lo = sig.get("bounce_lo", bounce_target); bounce_best = sig.get("bounce_best", bounce_target)
            if side == "SHORT":
                if cur > bounce_high: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur >= bounce_lo:
                    sig["bounce_done"] = True; send_telegram(f"📈 <b>{sym} LEG 2 - BOUNCE ZONE REACHED</b>\nTP1 {fmt(tp1_price)} -> Bounced to {fmt(cur)}\nZone: {fmt(bounce_lo)} - {fmt(bounce_best)} (Best {fmt(bounce_best)})\nWait for rejection."); continue
                if bounce_done and cur <= bounce_high * (1 - LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 1.02, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("low_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY SHORT {sym}</b>\nEntry: {fmt(new_entry)}\nSL Zone: {fmt(new_sl)} (Close-Only)\nTP: {fmt(new_tp2)}")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()}); continue
                if days >= MAX_ACTIVE_DAYS:
                    history.append({"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}); save_json(HISTORY_FILE, history); to_remove.append(sym); send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b>\nTP1 hit, no bounce in {days:.1f}d.")
                continue
            else:
                if cur < bounce_high or bounce_high == 0: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur <= bounce_lo:
                    sig["bounce_done"] = True; send_telegram(f"📉 <b>{sym} LEG 2 - DIP ZONE REACHED</b>\nTP1 {fmt(tp1_price)} -> Dipped to {fmt(cur)}\nZone: {fmt(bounce_best)} - {fmt(bounce_lo)}\nWait for hold."); continue
                if bounce_done and cur >= bounce_high * (1 + LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 0.98, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("high_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY LONG {sym}</b>\nEntry: {fmt(new_entry)}\nSL Zone: {fmt(new_sl)} (Close-Only)\nTP: {fmt(new_tp2)}")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()}); continue
                if days >= MAX_ACTIVE_DAYS:
                    history.append({"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}); save_json(HISTORY_FILE, history); to_remove.append(sym); send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b>\nTP1 hit, no dip in {days:.1f}d.")
                continue
        hit = None
        sl_breach = (cur >= sl) if side == "SHORT" else (cur <= sl)
        if sl_breach and not sig.get("leg2_active") and leg != 2:
            cnt = sig.get("sl_breach_count", 0) + 1; sig["sl_breach_count"] = cnt
            if cnt < U_SL_CONFIRM_SCANS:
                print(f"{sym} PATCH U SL WICK - breach {cnt}/{U_SL_CONFIRM_SCANS} at {fmt(cur)} vs SL {fmt(sl)} - waiting for close confirm"); continue
        else: sig["sl_breach_count"] = 0
        if sig.get("leg2_active"):
            if side == "SHORT":
                if cur <= runner and cur < entry: hit = "RUNNER"
                elif cur <= tp2_hi and cur < entry: hit = "TP2"
                elif cur <= tp1_hi and cur < entry: hit = "TP1-LEG2"
                elif sl_breach and sig.get("sl_breach_count",0) >= U_SL_CONFIRM_SCANS: hit = "SL-LEG2"
            else:
                if cur >= runner and cur > entry: hit = "RUNNER"
                elif cur >= tp2_lo and cur > entry: hit = "TP2"
                elif cur >= tp1_lo and cur > entry: hit = "TP1-LEG2"
                elif sl_breach and sig.get("sl_breach_count",0) >= U_SL_CONFIRM_SCANS: hit = "SL-LEG2"
        else:
            if side == "SHORT":
                if cur <= runner and cur < entry: hit = "RUNNER"
                elif cur <= tp2_hi and cur < entry: hit = "TP2"
                elif cur <= tp1_hi and cur < entry: hit = "TP1"
                elif sl_breach and sig.get("sl_breach_count",0) >= U_SL_CONFIRM_SCANS: hit = "SL"
            else:
                if cur >= runner and cur > entry: hit = "RUNNER"
                elif cur >= tp2_lo and cur > entry: hit = "TP2"
                elif cur >= tp1_lo and cur > entry: hit = "TP1"
                elif sl_breach and sig.get("sl_breach_count",0) >= U_SL_CONFIRM_SCANS: hit = "SL"
        if not hit and days >= WARNING_DAY and not sig.get("warned_5d") and not sig.get("leg2_active"):
            p_tp1, cause, next_sig, progress, p_chop, p_sl = analyze_outcome(sig, cur, days)
            pct_now = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
            send_telegram(f"⚠️ <b>{sym} Day {days:.1f} WARNING</b>\nNow: {fmt(cur)} | Result: {pct_now:+.1f}% | Progress: {progress:.0f}%\n{cause}"); sig["warned_5d"] = True
        if not hit and days >= MAX_ACTIVE_DAYS: hit = "EXPIRED"
        if hit:
            if hit == "TP1" and not sig.get("leg2_active"):
                if sig.get("tp1_only"):
                    pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                    tracker_msg = update_tracker(sym, side, group, pct, "TP1-ONLY")
                    send_telegram(f"✅ <b>{sym} TP1 HIT - CLOSE ALL</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
                    history.append({"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1-ONLY", "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}); save_json(HISTORY_FILE, history); to_remove.append(sym); continue
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                if side == "SHORT":
                    b_lo, b_best, _rng = calc_fib_bounce(entry, cur, "SHORT"); bounce_msg = f"SELL HALF - Wait for bounce zone {fmt(b_lo)} - {fmt(b_best)} (Best {fmt(b_best)}) then re-enter to TP2 Zone {fmt(tp2_lo)} - {fmt(tp2_hi)}"; bounce_target = b_best
                else:
                    b_lo, b_best, _rng = calc_fib_bounce(entry, cur, "LONG"); bounce_msg = f"SELL HALF - Wait for dip zone {fmt(b_lo)} - {fmt(b_best)} (Best {fmt(b_lo)}) then re-enter to TP2 Zone {fmt(tp2_lo)} - {fmt(tp2_hi)}"; bounce_target = b_lo
                send_telegram(f"✅ <b>{sym} TP1 HIT - SELL HALF</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%\n{bounce_msg}")
                sig.update({"leg": 2, "tp1_hit_price": cur, "bounce_target": bounce_target, "bounce_lo": b_lo, "bounce_best": b_best, "bounce_high": cur, "bounce_done": False, "leg2_active": False, "warned_5d": False, "time": now.isoformat(), "sl": entry, "sl_breach_count": 0}); continue
            history.append({"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit, "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}); save_json(HISTORY_FILE, history); to_remove.append(sym)
            pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
            if hit == "EXPIRED":
                tracker_msg = update_tracker(sym, side, group, pct, hit); send_telegram(f"⏰ <b>{sym} EXPIRED</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nResult: {pct:+.1f}%{tracker_msg}")
            elif hit in ("SL", "SL-LEG2"):
                tracker_msg = update_tracker(sym, side, group, pct, hit); send_telegram(f"🛑 <b>{sym} SL HIT (Close-Confirmed)</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nLoss: {pct:+.1f}%{tracker_msg}")
            else:
                tracker_msg = update_tracker(sym, side, group, pct, hit); send_telegram(f"✅ <b>{sym} {hit} HIT</b>\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%{tracker_msg}")
    for sym in to_remove:
        if sym in active: del active[sym]
    return active

def run_once():
    active = load_json(ACTIVE_FILE, {}); now = datetime.now(TZ); fresh = {}
    for k,v in active.items():
        try:
            t = datetime.fromisoformat(str(v.get("time","")).replace("Z","+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=TZ)
            if (now - t).total_seconds() < MAX_ACTIVE_DAYS*24*3600: fresh[k]=v
        except: fresh[k]=v
    active = fresh; print(f"Active: {len(active)} - {list(active.keys())}")
    global_data = get_global_data(); mexc = get_mexc_perps(); print(f"MEXC perps: {len(mexc)} | Global: {len(global_data)}")
    active = check_active_tps(active, mexc, global_data)
    active_longs = sum(1 for v in active.values() if v.get("side") == "LONG"); active_shorts = sum(1 for v in active.values() if v.get("side") == "SHORT")
    slots_long = MAX_LONG - active_longs; slots_short = MAX_SHORT - active_shorts
    print(f"LONGs: {active_longs}/{MAX_LONG} slots left {slots_long} | SHORTs: {active_shorts}/{MAX_SHORT} slots left {slots_short}")
    if slots_long <= 0 and slots_short <= 0:
        print(f"Already {len(active)} active - SKIP new signals"); save_json(ACTIVE_FILE, active); return
    candidates = []
    volatile_candidates = []
    for sym, m in mexc.items():
        if sym in active: print(f"{sym} SKIP - Already active"); continue
        if is_in_cooldown(sym): continue
        if was_sent_recently(sym): continue
        price_exec = m["price"]; vol_local = m["vol"]; g = global_data.get(sym, {})
        cap_now = g.get("cap_now", 0); global_price = g.get("global_price", price_exec); global_vol = g.get("global_vol", vol_local); gecko_id = g.get("gecko_id")
        if cap_now == 0 or global_price == 0: print(f"{sym} SKIP - No global data"); continue
        spark = g.get("spark_7d", [])
        if not spark: print(f"{sym} SKIP - No 7d sparkline"); continue
        if max(global_vol, vol_local) < MIN_VOLUME: print(f"{sym} SKIP - Vol < $5M"); continue
        mw = get_monthly_weekly(sym, gecko_id, price_exec)
        if not mw.get("has_data"): print(f"{sym} SKIP - No Monthly data"); continue
        monthly_low = mw["monthly_low"]; monthly_high = mw["monthly_high"]
        pump_pct = (monthly_high - monthly_low) / monthly_low * 100 if monthly_low > 0 else 0
        position_pct = (price_exec - monthly_low) / (monthly_high - monthly_low) * 100 if monthly_high > monthly_low else 50
        shed_pct = (monthly_high - price_exec) / (monthly_high - monthly_low) * 100 if monthly_high > monthly_low else 0
        if monthly_low > 0 and pump_pct < 30.0: print(f"{sym} SKIP - No clear face - Monthly range {pump_pct:.1f}% < 30% - CT case"); continue
        weekly_lows = mw["weekly_lows"]; weekly_highs = mw["weekly_highs"]; weekly_candles = mw.get("weekly_candles", []); vol_score = mw.get("vol_score", 0)
        low_7d = min(spark); high_7d = max(spark); cap_at_low = cap_now * (low_7d / global_price) if global_price > 0 else cap_now
        group, _, expected_shed, ret2 = get_group(cap_at_low)
        has_face, face = check_monthly_face_only(monthly_low, monthly_high, price_exec)
        if not has_face:
            # === PATCH VOLATILE - Bot filters for you ===
            daily_v = get_mexc_daily_365(sym)
            if daily_v and len(daily_v) >= 30:
                is_m, atr_v, max1d_v, move7d_v = check_monster(daily_v, "SHORT")
                if not is_m:
                    is_m, atr_v, max1d_v, move7d_v = check_monster(daily_v, "LONG")
                vol_ok = max(global_vol, vol_local) >= MIN_VOLUME
                volatile_ok = is_m and max1d_v >= VOLATILE_MIN_1D and vol_ok
                if volatile_ok:
                    just_listed = len(daily_v) < 30
                    v_side = "SHORT" if move7d_v >= 50 else "LONG"
                    if len(volatile_candidates) >= VOLATILE_MAX_PER_SCAN:
                        print(f"{sym} SKIP - VOLATILE - Max 2 per scan already")
                    else:
                        if v_side == "SHORT":
                            v_sl = round(price_exec * (1 + VOLATILE_SL_PCT/100), 8)
                            v_tp1 = round(price_exec * (1 - VOLATILE_TP_PCT/100), 8)
                        else:
                            v_sl = round(price_exec * (1 - VOLATILE_SL_PCT/100), 8)
                            v_tp1 = round(price_exec * (1 + VOLATILE_TP_PCT/100), 8)
                        volatile_candidates.append({"sym": sym, "side": v_side, "price": price_exec, "sl": v_sl, "tp1": v_tp1, "just_listed": just_listed, "atr": atr_v, "max1d": max1d_v, "move7d": move7d_v, "vol": max(global_vol, vol_local), "cap_now": cap_now})
                        print(f"{sym} VOLATILE CANDIDATE - {v_side} Max1d {max1d_v:.0f}% Move7d {move7d_v:+.0f}% ATR {atr_v:.1f}% JustListed={just_listed}")
                    continue
            print(f"{sym} SKIP - No Monthly face - not at Support/Resistance"); continue
        if face == "LONG": pred = {"side": "LONG", "level": monthly_low, "level_name": "Monthly Support", "target": monthly_high, "target_name": "Monthly Resistance"}
        elif face == "SHORT": pred = {"side": "SHORT", "level": monthly_high, "level_name": "Monthly Resistance", "target": monthly_low, "target_name": "Monthly Support"}
        else: print(f"{sym} SKIP - No Monthly face"); continue
        daily = get_mexc_daily_365(sym)
        is_monster, atr_pct, max_1d, move_7d = check_monster(daily, face)
        if not is_monster: print(f"{sym} SKIP - PATCH Q NOT MONSTER - ATR3d {atr_pct:.1f}% < 20% or Max1d {max_1d:.0f}% < 100% or Move7d {move_7d:+.0f}% - too slow"); continue
        side = pred["side"]; weeks_count = 0
        print(f"{sym} PATCH S MONSTER - {pred['level_name']} {fmt(pred['level'])} -> {side} to {pred['target_name']} | ATR3d {atr_pct:.1f}% Max1d {max_1d:.0f}% Move7d {move_7d:+.0f}% | Pump {pump_pct:.1f}% Pos {position_pct:.1f}% | VolScore {vol_score:.2f}")
        entry_price = price_exec; entry_high = round(price_exec * 1.02, 8); entry_low = round(price_exec * 0.98, 8); valid_until = now + timedelta(hours=1)
        atr_1d = calc_atr_pct(daily, 1) if daily else atr_pct
        if atr_1d == 0: atr_1d = atr_pct
        tp1, tp2, runner, sl = get_tps_range(side, high_7d, low_7d, ret2, entry_price, sym=sym, group=group, monthly_high=monthly_high, monthly_low=monthly_low, weekly_highs=weekly_highs, weekly_lows=weekly_lows, atr_1d_pct=atr_1d)
        tp1, tp2, runner, sl = round(tp1, 8), round(tp2, 8), round(runner, 8), round(sl, 8)
        if side == "LONG" and tp1 <= entry_price: print(f"{sym} SKIP - TP1 ALREADY PASSED"); continue
        if side == "SHORT" and tp1 >= entry_price: print(f"{sym} SKIP - TP1 ALREADY PASSED"); continue
        emoji = "🔴" if side == "SHORT" else "🟢"
        tp1_lo, tp1_hi = calc_zone(tp1, atr_1d); tp2_lo, tp2_hi = calc_zone(tp2, atr_1d); sl_lo, sl_hi = calc_zone(sl, atr_1d)
        def _v2_valid(s, _tp1, _tp1_lo, _tp1_hi, _tp2_lo, _tp2_hi, _sl, _entry):
            if s == "LONG": return _sl > 0 and _sl < _entry and _tp1 > _entry and _tp1_lo > _entry and _tp2_lo > _entry
            else: return _sl > _entry and _tp1 < _entry and _tp1_hi < _entry and _tp2_hi < _entry
        if not _v2_valid(side, tp1, tp1_lo, tp1_hi, tp2_lo, tp2_hi, sl, entry_price):
            flipped = False
            if side == "LONG" and price_exec < monthly_low:
                print(f"{sym} PATCH V2 FLIP LONG->SHORT - Broke Monthly Support {fmt(monthly_low)} at {fmt(price_exec)}")
                side = "SHORT"; pred = {"side": "SHORT", "level": monthly_low, "level_name": "Broke Monthly Support", "target": monthly_low, "target_name": "Next Support"}
                tp1, tp2, runner, sl = get_tps_range(side, high_7d, low_7d, ret2, entry_price, sym=sym, group=group, monthly_high=monthly_high, monthly_low=monthly_low, weekly_highs=weekly_highs, weekly_lows=weekly_lows, atr_1d_pct=atr_1d)
                tp1, tp2, runner, sl = round(tp1, 8), round(tp2, 8), round(runner, 8), round(sl, 8)
                tp1_lo, tp1_hi = calc_zone(tp1, atr_1d); tp2_lo, tp2_hi = calc_zone(tp2, atr_1d); sl_lo, sl_hi = calc_zone(sl, atr_1d); emoji = "🔴"; flipped = True
            elif side == "SHORT" and price_exec > monthly_high:
                print(f"{sym} PATCH V2 FLIP SHORT->LONG - Broke Monthly Resistance {fmt(monthly_high)} at {fmt(price_exec)}")
                side = "LONG"; pred = {"side": "LONG", "level": monthly_high, "level_name": "Broke Monthly Resistance", "target": monthly_high, "target_name": "Next Resistance"}
                tp1, tp2, runner, sl = get_tps_range(side, high_7d, low_7d, ret2, entry_price, sym=sym, group=group, monthly_high=monthly_high, monthly_low=monthly_low, weekly_highs=weekly_highs, weekly_lows=weekly_lows, atr_1d_pct=atr_1d)
                tp1, tp2, runner, sl = round(tp1, 8), round(tp2, 8), round(runner, 8), round(sl, 8)
                tp1_lo, tp1_hi = calc_zone(tp1, atr_1d); tp2_lo, tp2_hi = calc_zone(tp2, atr_1d); sl_lo, sl_hi = calc_zone(sl, atr_1d); emoji = "🟢"; flipped = True
            if not flipped: print(f"{sym} SKIP - PATCH V2 INVALID - No S/R break, TP/SL on wrong side of entry"); continue
            if not _v2_valid(side, tp1, tp1_lo, tp1_hi, tp2_lo, tp2_hi, sl, entry_price): print(f"{sym} SKIP - PATCH V2 INVALID AFTER FLIP - Still invalid"); continue
        candidates.append({"sym": sym, "side": side, "mode": "MONTHLY", "price": entry_price, "entry_high": entry_high, "entry_low": entry_low, "valid_until": valid_until, "cap_at_low": cap_at_low, "cap_now": cap_now, "group": group, "low_7d": low_7d, "high_7d": high_7d, "sl": sl, "sl_lo": sl_lo, "sl_hi": sl_hi, "tp1": tp1, "tp1_lo": tp1_lo, "tp1_hi": tp1_hi, "tp2": tp2, "tp2_lo": tp2_lo, "tp2_hi": tp2_hi, "runner": runner, "reason": f"{pred['level_name']} -> {pred['target_name']} | MONSTER ATR3d {atr_pct:.0f}% Max1d {max_1d:.0f}% Move7d {move_7d:+.0f}%", "emoji": emoji, "vol": max(global_vol, vol_local), "expected_shed": expected_shed, "ret2": ret2, "tp1_only": False, "weekly_lows": weekly_lows, "mw_source": mw["source"], "pred": pred, "vol_score": vol_score, "level_name": pred["level_name"], "target_name": pred["target_name"], "weeks_count": weeks_count, "atr_1d": atr_1d})
    if candidates:
        long_cands = sorted([c for c in candidates if c["side"] == "LONG"], key=lambda x: x["vol_score"], reverse=True)
        short_cands = sorted([c for c in candidates if c["side"] == "SHORT"], key=lambda x: x["vol_score"], reverse=True)
        top_longs = long_cands[:max(0, slots_long)]; top_shorts = short_cands[:max(0, slots_short)]; top_signals = top_longs + top_shorts
        for c in candidates:
            if c not in top_signals: print(f"SKIPPED - {c['sym']} {c['side']} VolScore {c['vol_score']:.2f} - no slot / weaker")
        for best in top_signals:
            sym = best["sym"]
            if sym in active: print(f"{sym} SKIP - PATCH T - Already active at send time"); continue
            if was_sent_recently(sym): continue
            pred = best["pred"]
            signal = {"sym": sym, "side": best["side"], "price": best["price"], "entry_high": best["entry_high"], "entry_low": best["entry_low"], "valid_until": best["valid_until"].isoformat(), "cap_at_low": best["cap_at_low"], "group": best["group"], "low_7d": best["low_7d"], "high_7d": best["high_7d"], "sl": best["sl"], "sl_lo": best["sl_lo"], "sl_hi": best["sl_hi"], "tp1": best["tp1"], "tp1_lo": best["tp1_lo"], "tp1_hi": best["tp1_hi"], "tp2": best["tp2"], "tp2_lo": best["tp2_lo"], "tp2_hi": best["tp2_hi"], "runner": best["runner"], "reason": best["reason"], "time": now.isoformat(), "warned_5d": False, "leg": 1, "leg2_active": False, "tp1_only": False, "mw_source": best["mw_source"], "sl_breach_count": 0, "atr_1d": best["atr_1d"]}
            active[sym] = signal; mark_sent(sym)
            if best["side"] == "SHORT": why = f"{best['level_name']}, going down. MONSTER at Ceiling - ready to dump. {best['reason']}"; overall = f"Target: {best['target_name']}."; label = "MONTHLY"
            else: why = f"{best['level_name']}, going up. MONSTER at Bottom - ready to pump. {best['reason']}"; overall = f"Target: {best['target_name']}."; label = "MONTHLY"
            msg = (f"{best['emoji']} <b>{best['side']} {sym} - {label}</b>\nEntry: {fmt(best['price'])}\nSL Zone: {fmt(best['sl_lo'])} - {fmt(best['sl_hi'])} (Close-Only, Wick-Proof)\nTP1 Zone: {fmt(best['tp1_lo'])} - {fmt(best['tp1_hi'])} (Sell 50%)\nTP2 Zone: {fmt(best['tp2_lo'])} - {fmt(best['tp2_hi'])} (Sell 30%)\nTP3 / Runner: {fmt(best['runner'])} (Sell 20%)\n\n{why}\n{overall}")
            send_telegram(msg); print(f"{sym} {best['side']} - SENT - MONTHLY MONSTER PATCH U - VolScore {best['vol_score']:.2f}")
    # === SEND VOLATILE SIGNALS - Bot filtered ===
    for v in volatile_candidates[:VOLATILE_MAX_PER_SCAN]:
        sym = v["sym"]
        if sym in active: continue
        if was_sent_recently(sym): continue
        if v["side"] == "LONG" and slots_long <= 0: continue
        if v["side"] == "SHORT" and slots_short <= 0: continue
        tag = "⚡ VOLATILE - JUST LISTED - HALF SIZE" if v["just_listed"] else "⚡ VOLATILE - OLD COIN PUMP"
        size_note = "Use HALF size - new coin, crazy wicks" if v["just_listed"] else "Normal size - real pump & dump"
        emoji = "🔴" if v["side"] == "SHORT" else "🟢"
        signal = {"sym": sym, "side": v["side"], "price": v["price"], "entry_high": v["price"]*1.02, "entry_low": v["price"]*0.98, "valid_until": (now + timedelta(hours=1)).isoformat(), "cap_at_low": v.get("cap_now", 0), "group": "Small", "low_7d": v["price"]*0.8, "high_7d": v["price"]*1.2, "sl": v["sl"], "sl_lo": v["sl"], "sl_hi": v["sl"], "tp1": v["tp1"], "tp1_lo": v["tp1"], "tp1_hi": v["tp1"], "tp2": v["tp1"], "tp2_lo": v["tp1"], "tp2_hi": v["tp1"], "runner": v["tp1"], "reason": f"VOLATILE Max1d {v['max1d']:.0f}% Move7d {v['move7d']:+.0f}%", "time": now.isoformat(), "warned_5d": False, "leg": 1, "leg2_active": False, "tp1_only": True, "mw_source": "VOLATILE", "sl_breach_count": 0, "atr_1d": v["atr"]}
        active[sym] = signal; mark_sent(sym)
        msg = (f"{emoji} <b>{v['side']} {sym} - {tag}</b>\nEntry: {fmt(v['price'])}\nSL: {fmt(v['sl'])} (Close-Only, 10%)\nTP1: {fmt(v['tp1'])} (Sell ALL - Fast 20%)\n\n{size_note}\n{VOLATILE_HOLD}\nMax1d {v['max1d']:.0f}% | Move7d {v['move7d']:+.0f}% | ATR3d {v['atr']:.1f}%")
        send_telegram(msg); print(f"{sym} {v['side']} - SENT - VOLATILE")
    save_json(ACTIVE_FILE, active); print(f"Done - Active: {len(active)}")

if __name__ == "__main__":
    run_once()
