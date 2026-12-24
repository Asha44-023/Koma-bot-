# V900.3 FINAL PATCH W LIQUIDITY GRAB STRUCTURE FILL CHOP TWO WAYS
import json, os, requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Africa/Nairobi"); UTC=timezone.utc
ACTIVE_FILE="active.json"; HISTORY_FILE="movers_history.json"; TRACKER_FILE="tracker.json"; SENT_FILE="sent.json"
TELEGRAM_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")
MIN_VOLUME=5000000; MAX_ACTIVE_DAYS=3; MAX_LONG=5; MAX_SHORT=5
Q_MIN_ATR_PCT=20.0; Q_ATR_PERIOD=3; Q_MIN_1D_RANGE_PCT=100.0; Q_FACE_TOL=0.20
VOLATILE_MIN_1D=150.0; VOLATILE_MAX_PER_SCAN=2
STABLECOINS={"USDT","USDC","DAI","FDUSD","TUSD","USDE","USDS","USD1","PYUSD","GUSD","FRAX","LUSD","SUSDE","WBTC","CBBTC","EURC","XUSD","AUSD","USDG","USDD"}
def load_json(p,d):
    try:
        with open(p) as f:
            x=json.load(f); return x if type(x)==type(d) else d
    except: return d
def save_json(p,d):
    with open(p,"w") as f: json.dump(d,f,indent=2)
def send_telegram(msg):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM missing"); return
    try:
        r=requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",json={"chat_id":TELEGRAM_CHAT_ID,"text":msg,"parse_mode":"HTML"},timeout=10)
        print("TELEGRAM",r.status_code)
    except Exception as e: print(e)
def fmt(p): return f"{p:.8f}".rstrip('0').rstrip('.')
def was_sent_recently(sym):
    s=load_json(SENT_FILE,{}); ts=s.get(sym)
    if not ts: return False
    try:
        t=datetime.fromisoformat(str(ts).replace("Z","+00:00"))
        if t.tzinfo is None: t=t.replace(tzinfo=TZ)
        return (datetime.now(TZ)-t).total_seconds()<3600
    except: return False
def mark_sent(sym):
    s=load_json(SENT_FILE,{}); s[sym]=datetime.now(TZ).isoformat(); save_json(SENT_FILE,s)
def is_in_cooldown(sym):
    h=load_json(HISTORY_FILE,[]); now=datetime.now(TZ)
    for rec in reversed(h[-20:]):
        if rec.get("sym")==sym and "SL" in str(rec.get("hit","")):
            try:
                t=datetime.fromisoformat(str(rec.get("time_out","")).replace("Z","+00:00"))
                if t.tzinfo is None: t=t.replace(tzinfo=TZ)
                if (now-t).total_seconds()<86400: return True
            except: pass
    return False
def get_mexc_kline(sym,interval,limit=1000):
    try:
        r=requests.get(f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}&limit={limit}",timeout=10,headers={"User-Agent":"Mozilla/5.0"}).json()
        d=r.get("data",{})
        if isinstance(d,dict) and "time" in d:
            return [{"time":d["time"][i],"open":float(d["open"][i]),"high":float(d["high"][i]),"low":float(d["low"][i]),"close":float(d["close"][i])} for i in range(len(d["time"]))]
    except Exception as e: print(sym,interval,e)
    return []
def calc_atr_pct(candles,period=3):
    if len(candles)<period+1: return 0
    trs=[max(candles[i]["high"]-candles[i]["low"],abs(candles[i]["high"]-candles[i-1]["close"]),abs(candles[i]["low"]-candles[i-1]["close"])) for i in range(1,len(candles))]
    atr=sum(trs[-period:])/min(period,len(trs)); price=candles[-1]["close"]
    return atr/price*100 if price else 0
def check_monster(daily,face):
    if not daily or len(daily)<30: return False,0,0,0
    last=daily[-365:]; price=last[-1]["close"]
    max1d=max([(c["high"]-c["low"])/c["low"]*100 for c in last if c["low"]>0],default=0)
    atr=calc_atr_pct(last,Q_ATR_PERIOD)
    p7=last[-8]["close"] if len(last)>=8 else last[0]["close"]
    move7=(price-p7)/p7*100 if p7 else 0
    if atr<Q_MIN_ATR_PCT or max1d<Q_MIN_1D_RANGE_PCT: return False,atr,max1d,move7
    if face=="SHORT" and move7<50: return False,atr,max1d,move7
    if face=="LONG" and move7>-30: return False,atr,max1d,move7
    return True,atr,max1d,move7
def swing_levels(daily):
    highs=[]; lows=[]
    for i in range(2,len(daily)-2):
        if daily[i]["high"]>=daily[i-1]["high"] and daily[i]["high"]>=daily[i+1]["high"]: highs.append(daily[i]["high"])
        if daily[i]["low"]<=daily[i-1]["low"] and daily[i]["low"]<=daily[i+1]["low"]: lows.append(daily[i]["low"])
    return highs,lows
def unfilled_levels(daily):
    out=[]
    for c in daily:
        rng=c["high"]-c["low"]; body=abs(c["close"]-c["open"])
        if rng>0 and body/rng>0.7:
            out.append(c["open"]); out.append((c["open"]+c["close"])/2)
    return out
def clean_levels(levels,entry,side):
    cand=sorted([x for x in levels if x>entry*1.05]) if side=="LONG" else sorted([x for x in levels if x<entry*0.95],reverse=True)
    out=[]
    for x in cand:
        if not out or abs(x-out[-1])/out[-1]>0.03: out.append(x)
    return out
def analyze_patch_w(sym,daily,ml,mh,price,face):
    if not daily or len(daily)<60 or mh<=ml: return 0,"UNKNOWN",-1,999,0,0,0
    highs,lows=swing_levels(daily[-90:]); fills=unfilled_levels(daily[-90:])
    if face=="SHORT":
        dist=abs(mh-price)/mh*100; liq=[h for h in highs if h>=mh*0.92]; cand=clean_levels(lows+fills,price,"SHORT")
    else:
        dist=abs(price-ml)/ml*100; liq=[l for l in lows if l<=ml*1.08]; cand=clean_levels(highs+fills,price,"LONG")
    zone=30 if dist<=3 else 22 if dist<=8 else 12 if dist<=15 else 0
    liq_score=15 if len(liq)>=2 else 8 if liq else 0
    tp1=cand[0] if cand else 0
    tp2=cand[1] if len(cand)>1 else (ml if face=="SHORT" else mh)
    runner=ml if face=="SHORT" else mh
    fill=25 if tp1 and 5<=abs(tp1-price)/price*100<=35 else 10 if tp1 else 0
    peaks=[i for i,c in enumerate(daily) if c["high"]>=mh*0.92]
    troughs=[i for i,c in enumerate(daily) if c["low"]<=ml*1.08]
    points=sorted([(i,"P") for i in peaks]+[(i,"T") for i in troughs])
    gaps=[b[0]-a[0] for a,b in zip(points,points[1:]) if a[1]!=b[1]]
    avg=sum(gaps)/len(gaps) if gaps else 5
    cycle="SAME DAY" if avg<=1.5 else "MULTI DAY"
    days_in=len(daily)-1-points[-1][0] if points else 0
    timing=20 if days_in>=avg*0.8 else int(20*days_in/max(avg,1))
    cons=min(10,len(points)*2)
    score=zone+liq_score+fill+timing+cons
    hourly=get_mexc_kline(sym,"Min60",1000); peak=-1; eta=999
    if hourly:
        hours=[]
        for c in hourly[-720:]:
            if face=="SHORT" and c["high"]>=mh*0.95: hours.append(datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ).hour)
            if face=="LONG" and c["low"]<=ml*1.05: hours.append(datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ).hour)
        if hours:
            peak=max(set(hours),key=hours.count); eta=(peak-datetime.now(TZ).hour)%24
            if eta<=3: score=min(100,score+5)
    print(sym,face,"price",fmt(price),"ml",fmt(ml),"mh",fmt(mh),"dist",round(dist,1),"PATCH W",score,"zone",zone,"liq",liq_score,"fill",fill,"timing",timing,"cons",cons,cycle,"avg",round(avg,1),"days_in",days_in,"peakEAT",peak,"eta",eta,"tp1",fmt(tp1) if tp1 else 0,"tp_pct",round(abs(tp1-price)/price*100,1) if tp1 else 0)
    return score,cycle,peak,eta,tp1,tp2,runner
def get_global():
    out={}
    for page in [1,2,3,4]:
        try:
            r=requests.get(f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}&price_change_percentage=7d&sparkline=true",timeout=20).json()
            for c in r:
                sym=c.get("symbol","").upper()
                if sym in STABLECOINS or sym in out: continue
                out[sym]={"cap":c.get("market_cap",0) or 0,"price":c.get("current_price",0) or 0,"vol":c.get("total_volume",0) or 0,"spark":(c.get("sparkline_in_7d",{}) or {}).get("price",[]) or []}
        except Exception as e: print("global",e); break
    return out
def get_mexc():
    r=requests.get("https://contract.mexc.com/api/v1/contract/ticker",timeout=20).json()
    out={}
    for t in r.get("data",[]):
        raw=t.get("symbol","")
        if "_USDT" not in raw: continue
        sym=raw.replace("_USDT","")
        if sym in ["BTC","ETH","BNB","SOL","XRP","DOGE"] or sym in STABLECOINS or "STOCK" in sym: continue
        try:
            price=float(t.get("lastPrice",0) or 0); amt=float(t.get("amount24",0) or 0); vol24=float(t.get("volume24",0) or 0)
            vol=amt if amt>1000 else vol24*price
        except: continue
        if price: out[sym]={"price":price,"vol":vol}
    return out
def monthly_levels(sym):
    m=get_mexc_kline(sym,"Month1",10)
    if len(m)>=2: return m[-2]["low"],m[-2]["high"]
    if m: return m[-1]["low"],m[-1]["high"]
    return 0,0
def update_tracker(sym,side,pct,hit):
    t=load_json(TRACKER_FILE,{"wins":0,"losses":0,"total_pnl_pct":0.0,"history":[]})
    if pct>=0: t["wins"]+=1
    else: t["losses"]+=1
    t["total_pnl_pct"]=round(t.get("total_pnl_pct",0)+pct,2)
    t["history"].append({"sym":sym,"side":side,"hit":hit,"pnl_pct":round(pct,2),"time":datetime.now(TZ).isoformat()})
    save_json(TRACKER_FILE,t)
    total=t["wins"]+t["losses"]; wr=t["wins"]/total*100 if total else 0
    return f"\nRecord {t['wins']}W {t['losses']}L Win {wr:.0f}% Total {t['total_pnl_pct']:+.1f}%"
def check_active(active,mexc):
    hist=load_json(HISTORY_FILE,[]); now=datetime.now(TZ); remove=[]
    for sym,sig in list(active.items()):
        if sym not in mexc: continue
        cur=mexc[sym]["price"]; entry=sig["price"]; side=sig["side"]
        try:
            t=datetime.fromisoformat(str(sig["time"]).replace("Z","+00:00"))
            if t.tzinfo is None: t=t.replace(tzinfo=TZ)
            days=(now-t).total_seconds()/86400
        except: days=0
        tp=sig["tp1"]; sl=sig["sl"]
        sl_hit=(cur>=sl if side=="SHORT" else cur<=sl)
        if sl_hit:
            sig["sl_count"]=sig.get("sl_count",0)+1
            if sig["sl_count"]<2: continue
        else: sig["sl_count"]=0
        tp_hit=(cur<=tp if side=="SHORT" else cur>=tp)
        hit="TP1" if tp_hit else "SL" if sl_hit and sig.get("sl_count",0)>=2 else "EXPIRED" if days>=MAX_ACTIVE_DAYS else None
        if hit:
            pct=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100
            msg=update_tracker(sym,side,pct,hit)
            send_telegram(f"{'✅' if hit=='TP1' else '🛑' if hit=='SL' else '⏰'} <b>{sym} {hit} CLOSE ALL</b>\nEntry {fmt(entry)} Now {fmt(cur)}\nResult {pct:+.1f}%{msg}")
            hist.append({"sym":sym,"side":side,"entry":entry,"exit_price":cur,"hit":hit,"time_in":sig.get("time"),"time_out":now.isoformat()})
            save_json(HISTORY_FILE,hist); remove.append(sym)
    for s in remove: active.pop(s,None)
    return active
def run_once():
    active=load_json(ACTIVE_FILE,{}); now=datetime.now(TZ)
    global_data=get_global(); mexc=get_mexc()
    print("active",list(active.keys()),"mexc",len(mexc))
    active=check_active(active,mexc)
    slots_long=MAX_LONG-sum(1 for v in active.values() if v["side"]=="LONG")
    slots_short=MAX_SHORT-sum(1 for v in active.values() if v["side"]=="SHORT")
    candidates=[]; volatile=[]
    for sym,m in mexc.items():
        if sym in active or is_in_cooldown(sym) or was_sent_recently(sym): continue
        g=global_data.get(sym)
        if not g or not g["spark"] or max(g["vol"],m["vol"])<MIN_VOLUME: continue
        price=m["price"]; ml,mh=monthly_levels(sym)
        if not ml or not mh: continue
        rng=(mh-ml)/ml*100
        if rng<30: continue
        near_low=abs(price-ml)/ml<Q_FACE_TOL; near_high=abs(price-mh)/mh<Q_FACE_TOL
        if near_low and near_high: continue
        daily=get_mexc_kline(sym,"Day1",1000)
        if not near_low and not near_high:
            is_m,atr,max1d,move7=check_monster(daily,"SHORT"); side="SHORT"
            if not is_m:
                is_m,atr,max1d,move7=check_monster(daily,"LONG"); side="LONG"
            if is_m and max1d>=VOLATILE_MIN_1D and len(volatile)<VOLATILE_MAX_PER_SCAN:
                score,cycle,peak,eta,tp1,tp2,runner=analyze_patch_w(sym,daily,ml,mh,price,side)
                if tp1 and score>=60:
                    sl=price*1.10 if side=="SHORT" else price*0.90
                    volatile.append({"sym":sym,"side":side,"price":price,"tp1":tp1,"tp2":tp2,"runner":runner,"sl":sl,"score":score,"cycle":cycle,"peak":peak,"eta":eta,"label":"VOLATILE"})
            continue
        face="LONG" if near_low else "SHORT"; side=face
        is_m,atr,max1d,move7=check_monster(daily,face)
        if not is_m: continue
        score,cycle,peak,eta,tp1,tp2,runner=analyze_patch_w(sym,daily,ml,mh,price,face)
        if score<55 or not tp1: continue
        if score<60 and eta<=6:
            zone=f"{fmt(mh*0.99)} - {fmt(mh*1.01)}" if side=="SHORT" else f"{fmt(ml*0.99)} - {fmt(ml*1.01)}"
            send_telegram(f"👀 <b>WATCH AHEAD {side} {sym}</b>\nLiquidity grab {peak}:00 EAT in {eta}h\nLimit zone {zone}\nChop TP1 fill {fmt(tp1)}\nCycle {cycle} Score {score}")
            continue
        if score<60: continue
        atr1=calc_atr_pct(daily,1) or atr
        buffer=min(max(price*0.10,price*atr1/100*1.5),price*0.40)
        sl=price+buffer if side=="SHORT" else max(price-buffer,price*0.05)
        candidates.append({"sym":sym,"side":side,"price":price,"tp1":tp1,"tp2":tp2,"runner":runner,"sl":sl,"score":score,"cycle":cycle,"peak":peak,"eta":eta,"label":"MONTHLY","atr":atr,"max1d":max1d,"move7":move7})
    all_c=sorted(candidates+volatile,key=lambda x:x["score"],reverse=True)
    sent=0
    for c in all_c:
        if sent>=5: break
        if c["side"]=="LONG" and slots_long<=0: continue
        if c["side"]=="SHORT" and slots_short<=0: continue
        sym=c["sym"]
        if sym in active or was_sent_recently(sym): continue
        active[sym]={"sym":sym,"side":c["side"],"price":c["price"],"tp1":c["tp1"],"tp2":c["tp2"],"runner":c["runner"],"sl":c["sl"],"time":now.isoformat(),"tp1_only":True,"sl_count":0}
        mark_sent(sym); sent+=1
        if c["side"]=="LONG": slots_long-=1
        else: slots_short-=1
        emoji="🟢" if c["side"]=="LONG" else "🔴"
        send_telegram(f"{emoji} <b>{c['side']} {sym} {c['label']} CHOP</b>\nEntry {fmt(c['price'])}\nSL {fmt(c['sl'])} Close Only\nTP1 Fill {fmt(c['tp1'])} Sell ALL\nNext {fmt(c['tp2'])}\nCeiling Bottom {fmt(c['runner'])}\nScore {c['score']}/100 Cycle {c['cycle']} Peak {c['peak']}:00 EAT")
    save_json(ACTIVE_FILE,active); print("done active",len(active),"sent",sent)
if __name__=="__main__":
    run_once()
