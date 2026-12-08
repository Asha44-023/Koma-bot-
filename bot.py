# V900.3 FINAL - PERPS ONLY - BINANCE OUT - MULTI-EXCHANGE MONTHLY/WEEKLY
# V900.3 PATCHED - 3 HOLES FIXED - STILL V900.3 - DO NOT RENAME
# FIX 1: MEXC vs Gecko 5% check now ENFORCED (was defined but never used)
# FIX 2: SHED DONE GUARD 90%+ -> goes to LONG watch, not SKIP to nothing
# FIX 3: SHORT SL 10% -> 7% (entry * 1.07) - LONG SL stays 10% -> V900.3 BRAIN: SL now 7% BOTH SIDES
# FIX 4: 24H COOLDOWN AFTER TP2/RUNNER - stops flip signal like BULLA SHORT after LONG TP2
# FIX 5: 2D -> 3D - 7 is odd, 3 is half-week (3+1+3), 2d cut week wrong.
# FIX 6: PUMP BLOCK BY GROUP - flat 25% blocked everything with 3d. Small 80% / Mid 60% / Big 40%
# MONTHLY/WEEKLY: MEXC Perps -> Bybit Perps -> Bitget Perps -> OKX Perps -> CoinGecko
# BINANCE REMOVED - NOT USED ANYWHERE
# ENTRY / SL / TP / VOL / 24H = MEXC ONLY. Other exchanges ONLY for Monthly High/Low + Weekly Low.
# MEXC PERPS KLINE: /kline/EVAA_USDT?interval=Month1 - Columnar: {"time":[], "open":[], "high":[], "low":[], "close":[]}
# MONTHLY: Pump >100% + Shed -30% to -60% = TAKE. WEEKLY: Last Low > Prev Low = HL = TAKE, Last Low < Prev Low = LL = WAIT.
# PUMP 3D BLOCK BY GROUP = Small 80% / Mid 60% / Big 40% | MEXC 24H BLOCK = 30% | SHED COOLING = 10% | TRACKER = tracker.json
# MONTHLY CHECK IS AFTER 7D PUMPED FILTER - only calls kline for coins that already pumped
# V900.3 BRAIN UPDATE: TPs FIXED by group, NOT from 4h liquidity. Brain uses Monthly/Weekly/7d S/R in % to predict LONG/SHORT + room check.
# TRADES 7 DAYS A WEEK - NO WEEKEND BLOCK - TRASH FILTERED BY VOL / MONTHLY / PUMP 3D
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
MAX_SIGNALS_PER_SCAN = 4
GROUP_RANK = {"Big": 3, "Mid": 2, "Small": 1}

PUMP_BLOCK_BY_GROUP = {"Small": 80.0, "Mid": 60.0, "Big": 40.0}
SHED_DONE_BLOCK = 0.90
MAX_SPIKES_7D = 2
FRESH_SPIKE_48H_PCT = 90.0
MEXC_24H_BLOCK = 30.0
SHED_COOLING_MAX = 10.0

MONTHLY_PUMP_MIN = 100.0
MONTHLY_SHED_MIN = 30.0
MONTHLY_SHED_MAX = 60.0
MEXC_VS_GECKO_MAX_DIFF = 5.0

EXPECTED_DAYS = {"Small": "3-5 days", "Mid": "2-4 days", "Big": "1-3 days"}
LEG2_BOUNCE_PCT = 0.12
LEG2_CONFIRM_PCT = 0.02

# --- V900.3 BRAIN - FIXED TPs ---
# (TP1%, TP2%, RUNNER%, SL%) - Same input = Same TP, every time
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

def calc_monthly_pump(monthly_low, monthly_high):
    if monthly_low <= 0: return 0
    return (monthly_high - monthly_low) / monthly_low * 100

def calc_monthly_shed(monthly_high, current_price):
    if monthly_high <= 0: return 0
    return (current_price - monthly_high) / monthly_high * 100

def check_weekly_structure(weekly_lows):
    if len(weekly_lows) < 2: return "UNKNOWN", "WAIT - Not enough weekly lows"
    last = weekly_lows[-1]
    prev = weekly_lows[-2]
    if last > prev:
        return "HL", "HL formed - Anticipate HH next - BUY the HL"
    else:
        return "LL", "New LL - Anticipate LH next - WAIT, DO NOT BUY"

def get_mexc_kline(sym, interval):
    try:
        url = f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}"
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"}
        resp = requests.get(url, timeout=10, headers=headers)
        if not resp.text.strip().startswith("{"):
            print(f"MEXC PERP KLINE NON-JSON {sym} {interval} - got HTML/block")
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
        if not lst:
            return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except:
        return []

def get_bitget_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}
    g = mapping.get(interval, interval)
    try:
        url = f"https://api.bitget.com/api/v2/mix/market/candles?symbol={sym}USDT&granularity={g}&limit=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, timeout=10, headers=headers).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst:
            return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except:
        return []

def get_okx_kline(sym, interval):
    mapping = {"Month1": "1M", "Week1": "1W", "Day1": "1D"}
    bar = mapping.get(interval, interval)
    try:
        url = f"https://www.okx.com/api/v5/market/candles?instId={sym}-USDT-SWAP&bar={bar}&limit=5"
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, timeout=10, headers=headers).json()
        lst = r.get("data", []) if isinstance(r, dict) else []
        if not lst:
            return []
        candles = []
        for c in lst:
            candles.append({"time": int(c[0]), "open": float(c[1]), "high": float(c[2]), "low": float(c[3]), "close": float(c[4])})
        return candles[::-1]
    except:
        return []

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
            print(f"GECKO RATE LIMITED for {gecko_id} - will use Perps only")
            return []
        prices = r.get("prices", [])
        return [p[1] for p in prices]
    except Exception as e:
        print(f"GECKO 90D ERROR {gecko_id}: {e}")
        return []

def get_monthly_weekly(sym, gecko_id, current_price):
    monthly_low = 0
    monthly_high = 0
    weekly_lows = []
    weekly_highs = []
    source = "NONE"
    month_candles, month_source = get_kline_any(sym, "Month1")
    week_candles, week_source = get_kline_any(sym, "Week1")
    if month_candles:
        last_months = month_candles[-2:] if len(month_candles) >= 2 else month_candles
        monthly_low = min([c["low"] for c in last_months if c["low"] > 0])
        monthly_high = max([c["high"] for c in last_months if c["high"] > 0])
        source = month_source
    if week_candles:
        weekly_lows = [c["low"] for c in week_candles[-3:] if c["low"] > 0]
        weekly_highs = [c["high"] for c in week_candles[-3:] if c["high"] > 0]
        if source == "NONE":
            source = week_source
        elif week_source != source:
            source = source + "+" + week_source
    if monthly_low == 0 or not weekly_lows:
        if gecko_id:
            prices_90d = get_gecko_90d(gecko_id)
            if prices_90d and len(prices_90d) >= 30:
                if monthly_low == 0:
                    monthly_low = min(prices_90d[-30:])
                    monthly_high = max(prices_90d[-30:])
                    source = source + "+GECKO" if source != "NONE" else "COINGECKO-BACKUP"
                if not weekly_lows:
                    chunks = [prices_90d[i:i+7] for i in range(0, len(prices_90d), 7)]
                    weekly_lows = [min(ch) for ch in chunks[-3:] if ch]
                    weekly_highs = [max(ch) for ch in chunks[-3:] if ch]
    if monthly_low == 0:
        return {"monthly_pump": 0, "monthly_shed": 0, "monthly_low": 0, "monthly_high": 0, "weekly_lows": [], "weekly_highs": [], "weekly_state": "UNKNOWN", "source": "NONE", "has_data": False}
    monthly_pump = calc_monthly_pump(monthly_low, monthly_high)
    monthly_shed = calc_monthly_shed(monthly_high, current_price)
    weekly_state, weekly_reason = check_weekly_structure(weekly_lows)
    return {"monthly_pump": monthly_pump, "monthly_shed": monthly_shed, "monthly_low": monthly_low, "monthly_high": monthly_high, "weekly_lows": weekly_lows, "weekly_highs": weekly_highs, "weekly_state": weekly_state, "weekly_reason": weekly_reason, "source": source, "has_data": True}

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
    msg = f"\n\n📊 <b>TRACKER UPDATE</b>\nRecord: {t['wins']}W - {t['losses']}L\nWin Rate: {win_rate:.0f}%\nTotal P&L: {t['total_pnl_pct']:+.1f}%"
    return msg

def get_group(cap_at_low):
    if cap_at_low < 200_000_000: return "Small", 150.0, 45.0, 0.75
    elif cap_at_low <= 2_000_000_000: return "Mid", 100.0, 30.0, 0.60
    else: return "Big", 60.0, 20.0, 0.53

# --- V900.3 BRAIN - PREDICTIVE S/R ---
def predict_from_sr(entry_price, monthly_high, monthly_low, weekly_lows, weekly_highs, high_7d, low_7d):
    d = {}
    d['res_month'] = (monthly_high - entry_price) / entry_price * 100 if monthly_high > 0 else 999
    d['sup_month'] = (entry_price - monthly_low) / entry_price * 100 if monthly_low > 0 else 999
    d['res_7d'] = (high_7d - entry_price) / entry_price * 100 if high_7d > 0 else 999
    d['sup_7d'] = (entry_price - low_7d) / entry_price * 100 if low_7d > 0 else 999
    d['sup_week'] = (entry_price - min(weekly_lows)) / entry_price * 100 if weekly_lows else 999
    d['res_week'] = (max(weekly_highs) - entry_price) / entry_price * 100 if weekly_highs else 999
    nearest_sup = min(d['sup_month'], d['sup_week'], d['sup_7d'])
    nearest_res = min(d['res_month'], d['res_week'], d['res_7d'])
    score = 0
    reasons = []
    pos_in_month = 50
    if monthly_high > monthly_low and monthly_high > 0:
        pos_in_month = (entry_price - monthly_low) / (monthly_high - monthly_low) * 100
        if pos_in_month < 20:
            score += 40
            reasons.append(f"Price {pos_in_month:.0f}% in Monthly Range - NEAR MONTHLY SUPPORT")
        elif pos_in_month > 80:
            score -= 40
            reasons.append(f"Price {pos_in_month:.0f}% in Monthly Range - NEAR MONTHLY RESISTANCE")
        else:
            reasons.append(f"Price {pos_in_month:.0f}% in Monthly Range - MIDDLE")
    if nearest_sup <= 5:
        score += 30
        reasons.append(f"Support {nearest_sup:.1f}% below - ON SUPPORT")
    elif nearest_sup <= 10:
        score += 15
        reasons.append(f"Support {nearest_sup:.1f}% below - NEAR SUPPORT")
    if nearest_res <= 5:
        score -= 30
        reasons.append(f"Resistance {nearest_res:.1f}% above - ON RESISTANCE")
    elif nearest_res <= 10:
        score -= 15
        reasons.append(f"Resistance {nearest_res:.1f}% above - NEAR RESISTANCE")
    if score >= 30:
        side, conf = "LONG", min(85, 50 + score)
    elif score <= -30:
        side, conf = "SHORT", min(85, 50 + abs(score))
    else:
        side, conf = "NO_TRADE", 50
    return {"side": side, "score": score, "confidence_pct": conf, "reasons": reasons, "distances": d, "nearest_sup_pct": nearest_sup, "nearest_res_pct": nearest_res, "room_up_pct": nearest_res, "room_down_pct": nearest_sup, "pos_in_month_pct": pos_in_month}

# --- V900.3 FIXED TPs - NO 4H LIQUIDITY ---
def get_tps_range(side, high, low, ret2, entry, sym="", group="Small"):
    tp1_pct, tp2_pct, runner_pct, sl_pct = FIXED_TPS.get(group, (6.0, 12.0, 18.0, 7.0))
    if side == "SHORT":
        tp1 = entry * (1 - tp1_pct / 100)
        tp2 = entry * (1 - tp2_pct / 100)
        runner = entry * (1 - runner_pct / 100)
        sl = entry * (1 + sl_pct / 100)
    else:
        tp1 = entry * (1 + tp1_pct / 100)
        tp2 = entry * (1 + tp2_pct / 100)
        runner = entry * (1 + runner_pct / 100)
        sl = entry * (1 - sl_pct / 100)
    print(f"{sym} V900.3 FIXED TP - {group} {side} Entry {fmt(entry)} TP1 {fmt(tp1)} (+{tp1_pct}%) TP2 {fmt(tp2)} (+{tp2_pct}%) Runner {fmt(runner)} (+{runner_pct}%) SL {fmt(sl)}")
    return tp1, tp2, runner, sl

def get_low_3d(spark):
    if not spark: return 0
    cut = max(1, int(len(spark) * 3 / 7))
    window = spark[-cut:]
    return min(window)

def is_tp1_only(group, shed, expected_shed, days_ago):
    if expected_shed <= 0: return False
    shed_ratio = shed / expected_shed
    if group == "Small": return shed_ratio < 0.60 and days_ago <= 3
    elif group == "Mid": return shed_ratio < 0.70 and days_ago <= 4
    else: return shed_ratio < 0.75 and days_ago <= 5

def days_since_spike(spark):
    if not spark or len(spark) < 48: return 99, 0, []
    n = len(spark); daily_closes = []; chunk = n // 7
    for i in range(7):
        start = i * chunk; end = (i + 1) * chunk if i < 6 else n
        daily_closes.append(spark[end - 1])
    spike_idx = -1; spike_pct = 0
    for i in range(1, len(daily_closes)):
        if daily_closes[i-1] <= 0: continue
        chg = (daily_closes[i] - daily_closes[i-1]) / daily_closes[i-1] * 100
        if chg > 50: spike_idx = i; spike_pct = chg
    if spike_idx == -1: return 99, 0, daily_closes
    days_ago = (len(daily_closes) - 1) - spike_idx
    return days_ago, spike_pct, daily_closes

def count_spikes_7d(spark):
    if not spark or len(spark) < 48: return 0
    n = len(spark); chunk = n // 7; daily_closes = []
    for i in range(7):
        start = i * chunk; end = (i + 1) * chunk if i < 6 else n
        daily_closes.append(spark[end - 1])
    count = 0
    for i in range(1, len(daily_closes)):
        if daily_closes[i-1] <= 0: continue
        chg = (daily_closes[i] - daily_closes[i-1]) / daily_closes[i-1] * 100
        if chg > 50: count += 1
    return count

def fresh_spike_48h_pct(spark):
    if not spark or len(spark) < 10: return 0
    window = spark[-48:] if len(spark) >= 48 else spark
    lo = min(window); hi = max(window)
    if lo <= 0: return 0
    return (hi - lo) / lo * 100

def parse_mexc_24h_change(t):
    for key in ["riseFallRate", "riseFallRate24", "priceChangePercent", "change24", "riseFallValueRate"]:
        if key in t and t.get(key) is not None:
            try:
                v = float(t.get(key))
                if abs(v) < 2: return v * 100.0
                return v
            except: continue
    try:
        last = float(t.get("lastPrice", 0) or 0)
        diff = float(t.get("riseFallValue", 0) or 0)
        if last != 0 and diff != 0:
            prev = last - diff
            if prev != 0: return diff / prev * 100.0
    except: pass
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
                    result[sym] = {"cap_now": c.get("market_cap",0) or 0, "global_price": c.get("current_price",0) or 0, "global_vol": c.get("total_volume",0) or 0, "gecko_id": c.get("id"), "change_7d": c.get("price_change_percentage_7d_in_currency", 0) or 0, "spark_7d": spark}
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
    if entry == 0 or tp1 == 0: return 30, "Unknown - no data", "WAIT - No clear next signal", 0, 40, 30
    total_dist = abs(entry - tp1)
    moved = abs(entry - cur) if (sig.get("side")=="SHORT" and cur < entry) or (sig.get("side")=="LONG" and cur > entry) else -abs(cur - entry)
    progress = max(0, min(100, (moved / total_dist * 100) if total_dist > 0 else 0))
    if progress >= 70: p_tp1, p_chop, p_sl = 65, 25, 10; cause = "On track - move in progress, momentum intact"
    elif progress >= 40: p_tp1, p_chop, p_sl = 45, 35, 20; cause = "Slowing - move stalled, opposite side defending"
    elif progress >= 20: p_tp1, p_chop, p_sl = 30, 45, 25; cause = "Momentum lost - stalled for days, volume fading"
    else:
        if (sig.get("side")=="SHORT" and cur >= entry) or (sig.get("side")=="LONG" and cur <= entry): p_tp1, p_chop, p_sl = 15, 35, 50; cause = "Invalidated - price back past entry, thesis wrong"
        else: p_tp1, p_chop, p_sl = 20, 50, 30; cause = "Dead - no momentum, chop / sideways"
    if days >= 5 and progress < 50: p_tp1 = max(10, p_tp1 - 15); p_chop = p_chop + 10; cause += " | Overdue - past expected 3-5 days"
    if sig.get("side")=="SHORT":
        if cur >= high_7d or cur >= entry * 1.05: next_sig = "INVALIDATED - DO NOT RE-SHORT | Next: WATCH LONG if it holds above high for 24h\nRe-short only if pumps +15% to " + fmt(entry * 1.15) + " then rejects"
        elif progress >= 50: next_sig = f"HOLD / RE-SHORT ON BOUNCE | Next: If bounces +12% to {fmt(cur * 1.12)} and rejects, re-short"
        elif progress >= 20: next_sig = "WAIT - Shed never started properly | Next: Ignore until fresh pump +50% from here, then re-evaluate"
        else: next_sig = "NO TRADE - Chop / Invalidated | Next: Move on, ignore coin until new pump"
    else:
        low_7d = sig.get("low_7d", entry)
        if cur <= low_7d or cur <= entry * 0.95: next_sig = "INVALIDATED - DO NOT RE-LONG | Broke below low, dump won\nRe-long only if dumps -15% to " + fmt(entry * 0.85) + " then holds"
        elif progress >= 50: next_sig = f"HOLD / RE-LONG ON DIP | Next: If dips -12% to {fmt(cur * 0.88)} and holds, re-long"
        elif progress >= 20: next_sig = "WAIT - Bounce never started properly | Next: Ignore until fresh dump -50% from here, then re-evaluate"
        else: next_sig = "NO TRADE - Chop / Invalidated | Next: Move on, ignore coin until new pump"
    return p_tp1, cause, next_sig, progress, p_chop, p_sl

def analyze_sl(sig, cur, days):
    entry = sig.get("price", 0); high_7d = sig.get("high_7d", entry); low_7d = sig.get("low_7d", entry); side = sig.get("side","SHORT")
    if side == "SHORT":
        above_high_pct = (cur - high_7d) / high_7d * 100 if high_7d > 0 else 0
        if cur >= high_7d:
            cause = f"Invalidated - price broke above 7d high (+{above_high_pct:.1f}% above high). Pump won, buyers in control. Short thesis dead."
            p_pump_again, p_dump, p_chop = 70, 15, 15
            next_sig = "DO NOT RE-SHORT - Pump is still alive\nNext: 1) WAIT 24h - if holds above high, WATCH LONG\n2) Only re-short if it pumps +50% fresh from here and then rejects\n3) If it dumps back below entry, re-short on bounce to entry"
        elif cur >= entry:
            cause = "Shed failed - price reclaimed entry. Buyers defended, momentum flipped."
            p_pump_again, p_dump, p_chop = 55, 25, 20
            next_sig = "DO NOT RE-SHORT immediately\nNext: WAIT 24h. If price holds above entry, invalidated. If it falls back below entry and rejects, then re-short on bounce."
        else:
            cause = "SL hit on wick / volatility - price spiked to SL then fell back"
            p_pump_again, p_dump, p_chop = 35, 40, 25
            next_sig = "WICK SL - Can re-short on bounce\nNext: Wait for bounce +10% to entry, if it rejects, re-short with same SL."
    else:
        below_low_pct = (low_7d - cur) / low_7d * 100 if low_7d > 0 else 0
        if cur <= low_7d:
            cause = f"Invalidated - price broke below 7d low (-{below_low_pct:.1f}% below low). Dump won, sellers in control. Long thesis dead."
            p_pump_again, p_dump, p_chop = 15, 70, 15
            next_sig = "DO NOT RE-LONG - Dump is still alive\nNext: 1) WAIT 24h - if holds below low, WATCH SHORT\n2) Only re-long if it dumps -50% fresh from here and then holds\n3) If it bounces back above entry, re-long on dip to entry"
        elif cur <= entry:
            cause = "Bounce failed - price fell back below entry. Sellers defended, momentum flipped."
            p_pump_again, p_dump, p_chop = 25, 55, 20
            next_sig = "DO NOT RE-LONG immediately\nNext: WAIT 24h. If price holds below entry, invalidated. If it bounces back above entry and holds, then re-long on dip."
        else:
            cause = "SL hit on wick / volatility - price dipped to SL then bounced back"
            p_pump_again, p_dump, p_chop = 40, 35, 25
            next_sig = "WICK SL - Can re-long on dip\nNext: Wait for dip -10% to entry, if it holds, re-long with same SL."
    return cause, next_sig, p_pump_again, p_dump, p_chop

def check_active_tps(active, mexc, global_data):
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
                hit_label = "RUNNER HIT WITHOUT LEG 2 - LEG 2 SKIPPED" if runner_hit else "TP2 HIT WITHOUT LEG 2 - LEG 2 SKIPPED"
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                tracker_msg = update_tracker(sym, side, group, pct, hit_label)
                msg = f"✅ <b>{sym} {hit_label}</b> - {group}\nLeg 1 TP1 hit, then price ran straight through TP2 without the 12% bounce/dip.\nLeg 1 Entry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit if held from Leg 1: {pct:+.1f}%\nTP2 was: {fmt(tp2)} | Runner was: {fmt(runner)}\nLeg 2 bounce/dip to {fmt(sig.get('bounce_target', 0))} NEVER came - LEG 2 SKIPPED, DO NOT wait for it.\nDays taken: {days:.2f} days (Expected: {expected}){tracker_msg}"
                send_telegram(msg)
                record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit_label, "pumped": sig.get("pumped"), "shed": sig.get("shed"), "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                continue
        if leg == 2 and not sig.get("leg2_active"):
            tp1_price = sig.get("tp1_hit_price", tp1); bounce_target = sig.get("bounce_target", 0); bounce_high = sig.get("bounce_high", 0); bounce_done = sig.get("bounce_done", False)
            if side == "SHORT":
                if cur > bounce_high: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur >= bounce_target:
                    sig["bounce_done"] = True
                    send_telegram(f"📈 <b>{sym} LEG 2 - BOUNCE REACHED</b> - {group}\nTP1 was {fmt(tp1_price)} -> Bounced to {fmt(cur)} (+{LEG2_BOUNCE_PCT*100:.0f}%)\nNow WAIT for rejection - re-entry when price falls 2% below bounce high.\nBounce High so far: {fmt(bounce_high)}\nDo NOT enter yet.")
                    continue
                if bounce_done and cur <= bounce_high * (1 - LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 1.02, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("low_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY SHORT {sym}</b> - {group}\nLeg 1 TP1 {fmt(tp1_price)} hit, bounced to {fmt(bounce_high)}, rejected.\n\n🎯 <b>ENTER AT: {fmt(new_entry)}</b>\nEntry Zone: {fmt(new_entry*0.98)} - {fmt(new_entry*1.02)}\nSL: {fmt(new_sl)} (above bounce high)\nTP1: {fmt(new_tp1)} (old TP2)\nTP2: {fmt(new_tp2)} (old Runner)\nRunner: {fmt(new_runner)} (= Low 7d)\nValid Until: {(now + timedelta(hours=1)).strftime('%H:%M')} EAT (+1h) - If outside zone, SKIP")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()})
                    continue
                if days >= MAX_ACTIVE_DAYS:
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED - No bounce", "pumped": sig.get("pumped"), "shed": sig.get("shed"), "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b> - TP1 was hit, but no +12% bounce in {days:.1f}d. Closing. Profit from Leg 1 kept.")
                continue
            else:
                if cur < bounce_high or bounce_high == 0: sig["bounce_high"] = cur; bounce_high = cur
                if not bounce_done and cur <= bounce_target:
                    sig["bounce_done"] = True
                    send_telegram(f"📉 <b>{sym} LEG 2 - DIP REACHED</b> - {group}\nTP1 was {fmt(tp1_price)} -> Dipped to {fmt(cur)} (-{LEG2_BOUNCE_PCT*100:.0f}%)\nNow WAIT for rejection - re-entry when price rises 2% above dip low.\nDip Low so far: {fmt(bounce_high)}\nDo NOT enter yet.")
                    continue
                if bounce_done and cur >= bounce_high * (1 + LEG2_CONFIRM_PCT):
                    new_entry = cur; new_sl = round(bounce_high * 0.98, 8); new_tp1 = tp2; new_tp2 = runner; new_runner = round(sig.get("high_7d", tp2), 8)
                    send_telegram(f"🔁 <b>LEG 2 RE-ENTRY LONG {sym}</b> - {group}\nLeg 1 TP1 {fmt(tp1_price)} hit, dipped to {fmt(bounce_high)}, held.\n\n🎯 <b>ENTER AT: {fmt(new_entry)}</b>\nEntry Zone: {fmt(new_entry*0.98)} - {fmt(new_entry*1.02)}\nSL: {fmt(new_sl)} (below dip low)\nTP1: {fmt(new_tp1)} (old TP2)\nTP2: {fmt(new_tp2)} (old Runner)\nRunner: {fmt(new_runner)} (= High 7d)\nValid Until: {(now + timedelta(hours=1)).strftime('%H:%M')} EAT (+1h) - If outside zone, SKIP")
                    sig.update({"price": new_entry, "sl": new_sl, "tp1": new_tp1, "tp2": new_tp2, "runner": new_runner, "leg": 2, "leg2_active": True, "time": now.isoformat()})
                    continue
                if days >= MAX_ACTIVE_DAYS:
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1 + LEG2 EXPIRED - No dip", "pumped": sig.get("pumped"), "shed": sig.get("shed"), "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    send_telegram(f"⏰ <b>{sym} LEG 2 EXPIRED</b> - TP1 was hit, but no -12% dip in {days:.1f}d. Closing. Profit from Leg 1 kept.")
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
            send_telegram(f"⚠️ <b>{sym} Day {days:.1f} WARNING</b> - {group}\nStill no TP1 after {days:.1f} days (Expected: {expected})\nNow: {fmt(cur)} | Result so far: {pct_now:+.1f}% | Progress to TP1: {progress:.0f}%\nProbability to still hit TP1: {p_tp1}% | Chop: {p_chop}% | SL: {p_sl}%\nProbable Cause: {cause}\nAction: Consider exiting / move SL to entry. Bot will auto-expire on Day {MAX_ACTIVE_DAYS}.")
            sig["warned_5d"] = True
        if not hit and days >= MAX_ACTIVE_DAYS: hit = "EXPIRED"
        if hit:
            if hit == "TP1" and not sig.get("leg2_active"):
                if sig.get("tp1_only"):
                    pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                    tracker_msg = update_tracker(sym, side, group, pct, "TP1-ONLY")
                    send_telegram(f"✅ <b>{sym} TP1 HIT - TP1 ONLY - CLOSE ALL</b> - {group}\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%\nDays taken: {days:.2f} days (Expected: {expected})\nPumped was +{sig.get('pumped',0):.1f}% | Shed was -{sig.get('shed',0):.1f}%\n\n🔒 <b>TP1 ONLY MODE - NO LEG 2</b>\nReason: Fresh pump - spike was {sig.get('days_since_spike','?')}d ago, shed not mostly done.\nPump still alive, DO NOT wait for TP2 / Leg 2. Take profit and move on.{tracker_msg}")
                    record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": "TP1-ONLY", "pumped": sig.get("pumped"), "shed": sig.get("shed"), "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
                    history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
                    continue
                pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
                if side == "SHORT":
                    bounce_target = round(cur * (1 + LEG2_BOUNCE_PCT), 8)
                    bounce_msg = f"Wait for +12% bounce to {fmt(bounce_target)} then rejection, then re-enter SHORT to TP2 {fmt(tp2)}"
                else:
                    bounce_target = round(cur * (1 - LEG2_BOUNCE_PCT), 8)
                    bounce_msg = f"Wait for -12% dip to {fmt(bounce_target)} then hold, then re-enter LONG to TP2 {fmt(tp2)}"
                send_telegram(f"✅ <b>{sym} TP1 HIT - TAKE PROFIT - LEG 1 DONE - SELL HALF</b> - {group}\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}% - SELL HALF, MOVE SL TO ENTRY\nDays taken: {days:.2f} days (Expected: {expected})\nPumped was +{sig.get('pumped',0):.1f}%\n\n🔁 <b>LEG 2 - WAITING FOR BOUNCE/DIP</b>\n{bounce_msg}\nBot will alert you when bounce is reached and when to re-enter. DO NOT chase now.")
                sig.update({"leg": 2, "tp1_hit_price": cur, "bounce_target": bounce_target, "bounce_high": cur, "bounce_done": False, "leg2_active": False, "warned_5d": False, "time": now.isoformat(), "sl": entry})
                continue
            record = {"sym": sym, "side": side, "group": group, "entry": entry, "exit_price": cur, "hit": hit, "pumped": sig.get("pumped"), "shed": sig.get("shed"), "time_in": sig.get("time"), "time_out": now.isoformat(), "days_taken": round(days, 2), "expected_days": expected, "tp1": tp1, "tp2": tp2, "runner": runner, "sl": sl}
            history.append(record); save_json(HISTORY_FILE, history); to_remove.append(sym)
            pct = (entry - cur)/entry*100 if side == "SHORT" else (cur - entry)/entry*100
            if hit == "EXPIRED":
                p_tp1, cause, next_sig, progress, p_chop, p_sl = analyze_outcome(sig, cur, days)
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"⏰ <b>{sym} EXPIRED</b> - {group}\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nResult: {pct:+.1f}% | Progress to TP1: {progress:.0f}% | Days held: {days:.2f} (Expected: {expected})\n\n📊 <b>Probability if held longer:</b>\nTP1: {p_tp1}% | Chop: {p_chop}% | SL: {p_sl}%\n\n🔍 <b>Probable Cause:</b>\n{cause}\n\n➡️ <b>Next Signal:</b>\n{next_sig}\n\nClosing - no more tracking{tracker_msg}")
            elif hit in ("SL", "SL-LEG2"):
                cause, next_sig, p_pump, p_dump, p_chop = analyze_sl(sig, cur, days)
                leg_label = "LEG 2" if "LEG2" in hit else "LEG 1"
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"🛑 <b>{sym} SL HIT ({leg_label}) - DELETED FROM ACTIVE</b> - {group}\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nLoss: {pct:+.1f}% | Days: {days:.2f} (Expected: {expected})\nRemoved from ACTIVE - will NOT be tracked anymore.\n\n🔍 <b>Probable Cause:</b>\n{cause}\n\n📊 <b>What to expect next:</b>\nPump again: {p_pump}% | Dump back: {p_dump}% | Chop: {p_chop}%\n\n➡️ <b>Next Signal:</b>\n{next_sig}{tracker_msg}")
            else:
                tracker_msg = update_tracker(sym, side, group, pct, hit)
                send_telegram(f"✅ <b>{sym} {hit} HIT - DELETED FROM ACTIVE</b> - {group}\nEntry: {fmt(entry)} -> Now: {fmt(cur)}\nProfit: {pct:+.1f}%\nDays taken: {days:.2f} days (Expected: {expected})\nPumped was +{sig.get('pumped',0):.1f}%{tracker_msg}")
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
        price_exec = m["price"]; vol_local = m["vol"]; change_24h = m.get("change_24h", 0.0)
        g = global_data.get(sym, {})
        cap_now = g.get("cap_now", 0); global_price = g.get("global_price", price_exec); global_vol = g.get("global_vol", vol_local)
        gecko_id = g.get("gecko_id")
        if cap_now == 0 or global_price == 0:
            print(f"{sym} SKIP - No global data, cannot calc Pumped"); continue
        spark = g.get("spark_7d", [])
        if not spark:
            print(f"{sym} SKIP - No 7d sparkline"); continue
        if global_price > 0:
            mexc_diff = abs(price_exec - global_price) / global_price * 100
            if mexc_diff > MEXC_VS_GECKO_MAX_DIFF:
                print(f"{sym} SKIP - MEXC vs GECKO DIFF - {mexc_diff:.1f}% > {MEXC_VS_GECKO_MAX_DIFF:.0f}% (MEXC {fmt(price_exec)} vs Gecko {fmt(global_price)}) - prices disagree, do not trust pumped/shed")
                continue
        low_7d = min(spark); high_7d = max(spark); low_3d = get_low_3d(spark)
        pump_3d = (global_price - low_3d) / low_3d * 100 if low_3d > 0 else 0
        pump_midpoint = (low_3d + high_7d) / 2 if low_3d > 0 else 0
        pump_dead = global_price < low_3d
        if pump_dead: pump_state = "DEAD"
        elif global_price < pump_midpoint: pump_state = "WEAKENING"
        else: pump_state = "ALIVE"
        cap_at_low = cap_now * (low_7d / global_price) if global_price > 0 else cap_now
        group, pump_thresh, expected_shed, ret2 = get_group(cap_at_low)
        pumped = (high_7d - low_7d) / low_7d * 100 if low_7d > 0 else 0
        shed = (high_7d - global_price) / high_7d * 100 if high_7d > 0 else 0
        net = (global_price - low_7d) / low_7d * 100 if low_7d > 0 else 0
        print(f"{sym} | {group} CapLow ${cap_at_low/1e6:.1f}M | Pumped7d +{pumped:.1f}% | Shed7d -{shed:.1f}% | Net +{net:.1f}% | Pump3d +{pump_3d:.1f}% | MEXC 24h {change_24h:+.2f}%")
        if max(global_vol, vol_local) < MIN_VOLUME:
            print(f"{sym} SKIP - Vol ${max(global_vol, vol_local):,.0f} < $5M"); continue
        if abs(change_24h) > MEXC_24H_BLOCK:
            print(f"{sym} SKIP V900.3 - MEXC 24H BLOCK - {change_24h:+.2f}% > +- {MEXC_24H_BLOCK:.0f}%"); continue
        spike_count = count_spikes_7d(spark); fresh_48h = fresh_spike_48h_pct(spark); shed_ratio = shed / expected_shed if expected_shed > 0 else 0
        if spike_count >= MAX_SPIKES_7D:
            print(f"{sym} SKIP - SECOND PUMP GUARD - {spike_count}x spikes"); continue
        if fresh_48h > FRESH_SPIKE_48H_PCT:
            print(f"{sym} SKIP - FRESH SPIKE GUARD - +{fresh_48h:.1f}%"); continue
        if pumped < pump_thresh:
            print(f"{sym} SKIP - Pumped +{pumped:.1f}% < +{pump_thresh}%")
            continue
        mw = get_monthly_weekly(sym, gecko_id, price_exec)
        if not mw.get("has_data"):
            print(f"{sym} SKIP - No Monthly/Weekly data from MEXC/Bybit/Bitget/OKX/CoinGecko"); continue
        monthly_pump = mw["monthly_pump"]; monthly_shed = mw["monthly_shed"]
        weekly_state = mw["weekly_state"]; weekly_lows = mw["weekly_lows"]; mw_source = mw["source"]
        print(f"{sym} MONTHLY [{mw_source}] Pump +{monthly_pump:.1f}% (need >{MONTHLY_PUMP_MIN:.0f}%) | Shed {monthly_shed:.1f}% (need -{MONTHLY_SHED_MIN:.0f}% to -{MONTHLY_SHED_MAX:.0f}%) | WEEKLY {weekly_state} Lows {weekly_lows}")
        if monthly_pump < MONTHLY_PUMP_MIN:
            print(f"{sym} SKIP - MONTHLY PUMP - +{monthly_pump:.1f}% < +{MONTHLY_PUMP_MIN:.0f}% - not a real pump"); continue
        if not (MONTHLY_SHED_MIN <= abs(monthly_shed) <= MONTHLY_SHED_MAX):
            print(f"{sym} SKIP - MONTHLY SHED - {monthly_shed:.1f}% not in -{MONTHLY_SHED_MIN:.0f}% to -{MONTHLY_SHED_MAX:.0f}% - shed not in zone"); continue
        if weekly_state == "LL":
            print(f"{sym} SKIP - WEEKLY LL - Last Low < Prev Low - Anticipate LH next - WAIT"); continue
        if weekly_state == "UNKNOWN":
            print(f"{sym} SKIP - WEEKLY UNKNOWN - Not enough weekly lows"); continue

        # --- V900.3 BRAIN CHECK - MUST PASS BEFORE SIDE DECISION ---
        pred = predict_from_sr(price_exec, mw["monthly_high"], mw["monthly_low"], mw["weekly_lows"], mw.get("weekly_highs", []), high_7d, low_7d)
        print(f"{sym} BRAIN - Score {pred['score']} -> {pred['side']} {pred['confidence_pct']}% | PosMonth {pred['pos_in_month_pct']:.0f}% | RoomUp {pred['room_up_pct']:.1f}% RoomDown {pred['room_down_pct']:.1f}%")
        for r in pred['reasons']:
            print(f"  BRAIN: {r}")
        if pred['side'] == "NO_TRADE":
            print(f"{sym} SKIP - BRAIN NO_TRADE - Score {pred['score']} price in middle")
            continue

        side = None; reason = ""
        days_ago, spike_pct, daily_closes = days_since_spike(spark)
        print(f"{sym} Spike: {days_ago}d ago (+{spike_pct:.0f}%) | Shed ratio: {shed_ratio*100:.0f}% | MEXC 24h: {change_24h:+.2f}%")
        if days_ago < 2:
            print(f"{sym} SKIP - Spike {days_ago}d ago - TOO EARLY"); continue
        if shed < expected_shed and shed_ratio < SHED_DONE_BLOCK:
            side = "SHORT"; reason = f"{group} pumped +{pumped:.1f}% hit +{pump_thresh}%, shed only -{shed:.1f}%, expected -{expected_shed}% - SHORT now | Spike was {days_ago}d ago | Monthly Pump +{monthly_pump:.1f}% Shed {monthly_shed:.1f}% Weekly {weekly_state}"
        else:
            if shed_ratio >= SHED_DONE_BLOCK and shed < expected_shed:
                print(f"{sym} SHED DONE GUARD - {shed_ratio*100:.0f}% done - treating as LONG (was SKIP before patch)")
            if net <= 0:
                print(f"{sym} SKIP LONG - Net {net:.1f}% <= 0"); continue
            if abs(change_24h) > SHED_COOLING_MAX:
                print(f"{sym} SKIP LONG - SHED COOLING - MEXC 24h {change_24h:+.2f}%"); continue
            side = "LONG"; reason = f"{group} pumped +{pumped:.1f}%, shed -{shed:.1f}% DONE, net +{net:.1f}% - LONG bounce now | Spike was {days_ago}d ago | Monthly Pump +{monthly_pump:.1f}% Shed {monthly_shed:.1f}% Weekly {weekly_state} = HL, expect HH | MEXC 24h {change_24h:+.2f}% cooled"
        pump_block = PUMP_BLOCK_BY_GROUP.get(group, 60.0)
        if pump_3d > pump_block:
            print(f"{sym} SKIP V900.3 - PUMP BLOCK - Pump3d +{pump_3d:.1f}% > +{pump_block:.0f}% for {group} (Low3d {fmt(low_3d)} -> Live {fmt(global_price)})")
            continue
        if side == "SHORT" and global_price >= high_7d:
            print(f"{sym} SKIP - Price still >= High"); continue
        if side == "LONG" and global_price <= low_7d:
            print(f"{sym} SKIP - Price still <= Low"); continue
        if side is None:
            print(f"{sym} SKIP - Pumped +{pumped:.1f}% < +{pump_thresh}%"); continue

        # --- V900.3 BRAIN CONFLICT + ROOM CHECK ---
        if side != pred['side']:
            print(f"{sym} SKIP - BRAIN CONFLICT - Pump says {side} but S/R Brain says {pred['side']} (Score {pred['score']}) - don't fight wall")
            continue
        tp_needed = FIXED_TPS[group][0]
        room = pred['room_up_pct'] if side == "LONG" else pred['room_down_pct']
        if room < tp_needed:
            print(f"{sym} SKIP - NO ROOM - TP1 needs {tp_needed}% but wall is only {room:.1f}% away")
            continue

        entry_price = price_exec; entry_high = round(price_exec * 1.02, 8); entry_low = round(price_exec * 0.98, 8); valid_until = now + timedelta(hours=1)
        tp1, tp2, runner, sl = get_tps_range(side, high_7d, low_7d, ret2, entry_price, sym=sym, group=group)
        tp1, tp2, runner, sl = round(tp1, 8), round(tp2, 8), round(runner, 8), round(sl, 8)
        if side == "LONG" and tp1 <= entry_price:
            print(f"{sym} SKIP - TP1 ALREADY PASSED - LONG TP1 {fmt(tp1)} <= Entry {fmt(entry_price)}"); continue
        if side == "SHORT" and tp1 >= entry_price:
            print(f"{sym} SKIP - TP1 ALREADY PASSED - SHORT TP1 {fmt(tp1)} >= Entry {fmt(entry_price)}"); continue
        emoji = "🔴" if side == "SHORT" else "🟢"
        tp1_only = is_tp1_only(group, shed, expected_shed, days_ago)
        # TP % for telegram
        tp1_pct = (tp1 - entry_price) / entry_price * 100 if side == "LONG" else (entry_price - tp1) / entry_price * 100
        tp2_pct = (tp2 - entry_price) / entry_price * 100 if side == "LONG" else (entry_price - tp2) / entry_price * 100
        runner_pct = (runner - entry_price) / entry_price * 100 if side == "LONG" else (entry_price - runner) / entry_price * 100
        sl_pct = abs(entry_price - sl) / entry_price * 100
        print(f"{sym} TP1-ONLY: {tp1_only} | RANGE: High {fmt(high_7d)} Low {fmt(low_7d)} -> TP1 {fmt(tp1)} TP2 {fmt(tp2)} Runner {fmt(runner)} SL {fmt(sl)}")
        candidates.append({"sym": sym, "side": side, "price": entry_price, "entry_high": entry_high, "entry_low": entry_low, "valid_until": valid_until, "pumped": pumped, "shed": shed, "net": net, "cap_at_low": cap_at_low, "cap_now": cap_now, "group": group, "low_7d": low_7d, "high_7d": high_7d, "low_3d": low_3d, "pump_3d": pump_3d, "pump_block": pump_block, "pump_midpoint": pump_midpoint, "pump_state": pump_state, "sl": sl, "tp1": tp1, "tp2": tp2, "runner": runner, "reason": reason, "emoji": emoji, "vol": max(global_vol, vol_local), "days_ago": days_ago, "spike_pct": spike_pct, "expected_shed": expected_shed, "ret2": ret2, "tp1_only": tp1_only, "monthly_pump": monthly_pump, "monthly_shed": monthly_shed, "weekly_state": weekly_state, "weekly_lows": weekly_lows, "mw_source": mw_source, "pred": pred, "tp1_pct": tp1_pct, "tp2_pct": tp2_pct, "runner_pct": runner_pct, "sl_pct": sl_pct})
    if candidates:
        candidates.sort(key=lambda x: (GROUP_RANK.get(x["group"], 0), x["net"], x["vol"]), reverse=True)
        top_signals = candidates[:MAX_SIGNALS_PER_SCAN]
        for c in candidates[len(top_signals):]:
            print(f"SKIPPED - {c['sym']} {c['group']} Net +{c['net']:.1f}% - weaker than Top 4")
        for best in top_signals:
            sym = best["sym"]
            pred = best["pred"]
            signal = {"sym": sym, "side": best["side"], "price": best["price"], "entry_high": best["entry_high"], "entry_low": best["entry_low"], "valid_until": best["valid_until"].isoformat(), "pumped": best["pumped"], "shed": best["shed"], "net": best["net"], "cap_at_low": best["cap_at_low"], "group": best["group"], "low_7d": best["low_7d"], "high_7d": best["high_7d"], "low_3d": best["low_3d"], "pump_3d": best["pump_3d"], "pump_block": best["pump_block"], "pump_midpoint": best["pump_midpoint"], "sl": best["sl"], "tp1": best["tp1"], "tp2": best["tp2"], "runner": best["runner"], "reason": best["reason"], "time": now.isoformat(), "warned_5d": False, "days_since_spike": best["days_ago"], "spike_pct": best["spike_pct"], "leg": 1, "leg2_active": False, "tp1_only": best["tp1_only"], "monthly_pump": best["monthly_pump"], "monthly_shed": best["monthly_shed"], "weekly_state": best["weekly_state"], "mw_source": best["mw_source"]}
            active[sym] = signal
            exp_days = EXPECTED_DAYS.get(best["group"], "3-5 days")
            mode_line = "🔒 TP1 ONLY - Fresh Pump, Close at TP1, NO Leg 2" if best["tp1_only"] else "🔁 TP1 + LEG 2 to TP2"
            msg = (f"{best['emoji']} <b>V900.3 PERP {best['side']} {sym}</b> - {best['group']} - BEST SIGNAL\nMode: {mode_line}\nExpected to TP2: {exp_days}\nCap at Low: ${best['cap_at_low']/1e6:.1f}M (Now ${best['cap_now']/1e6:.1f}M)\nMonthly [{best['mw_source']}]: Pump +{best['monthly_pump']:.1f}% | Shed {best['monthly_shed']:.1f}%\nWeekly: {best['weekly_state']} Lows {best['weekly_lows']} - Anticipate {'HH' if best['weekly_state']=='HL' else 'LH'} next\nPumped 7d: +{best['pumped']:.1f}%\nShed so far: -{best['shed']:.1f}% (Expected -{best['expected_shed']}%)\nNet: +{best['net']:.1f}%\nLow 7d: {fmt(best['low_7d'])} | High 7d: {fmt(best['high_7d'])} | Range: {fmt(best['high_7d']-best['low_7d'])}\nLow 3d: {fmt(best['low_3d'])} | Pump 3d: +{best['pump_3d']:.1f}% (Block >{best['pump_block']:.0f}% for {best['group']}) | Pump Mid: {fmt(best['pump_midpoint'])} | State: {best['pump_state']}\nGlobal Vol: ${best['vol']:,.0f}\n{best['reason']}\n\n🧠 <b>S/R BRAIN:</b> {pred['side']} {pred['confidence_pct']}% (Score {pred['score']})\nPos in Monthly: {pred['pos_in_month_pct']:.0f}% | Room Up: {pred['room_up_pct']:.1f}% | Room Down: {pred['room_down_pct']:.1f}%\nRes Month: +{pred['distances']['res_month']:.1f}% | Sup Month: -{pred['distances']['sup_month']:.1f}%\nRes Week: +{pred['distances']['res_week']:.1f}% | Sup Week: -{pred['distances']['sup_week']:.1f}%\nRes 7d: +{pred['distances']['res_7d']:.1f}% | Sup 7d: -{pred['distances']['sup_7d']:.1f}%\n{' | '.join(pred['reasons'])}\n\n🎯 <b>ENTER AT: {fmt(best['price'])}</b>\nEntry Zone: {fmt(best['entry_low'])} - {fmt(best['entry_high'])}\nValid Until: {best['valid_until'].strftime('%H:%M')} EAT (+1h) - If price is outside zone when you see this, SKIP, do not chase\nSL: {fmt(best['sl'])} ({best['sl_pct']:.1f}%)\nTP1: {fmt(best['tp1'])} ({best['tp1_pct']:+.1f}%) - TAKE PROFIT{' - CLOSE ALL if TP1 ONLY' if best['tp1_only'] else ', then SELL HALF + SL to Entry, then wait for Leg 2'}\nTP2: {fmt(best['tp2'])} ({best['tp2_pct']:+.1f}%) - {'SKIPPED - TP1 ONLY MODE' if best['tp1_only'] else 'Via Leg 2 re-entry after bounce/dip'}\nRunner: {fmt(best['runner'])} ({best['runner_pct']:+.1f}%)")
            send_telegram(msg)
            print(f"{sym} {best['side']} - BEST SIGNAL SENT - TP1_ONLY={best['tp1_only']}")
    save_json(ACTIVE_FILE, active)
    print(f"Done - Active: {len(active)}")

if __name__ == "__main__":
    run_once()
