# V900.3 SR PUMP DUMP DAYS GAP LIQUIDITY TOP5 CONCISE NO VOLUME
import json, os, requests, statistics
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Africa/Nairobi"); UTC=timezone.utc
ACTIVE_FILE="active.json"; HISTORY_FILE="movers_history.json"; TRACKER_FILE="tracker.json"; SENT_FILE="sent.json"
TELEGRAM_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")
MAX_ACTIVE_DAYS=3; MAX_LONG=5; MAX_SHORT=5; SCAN_TOP=120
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
def fmt(p): return f"{p:.8f}".rstrip('0').rstrip('.') if p else "0"
def session_name(h):
    if 3<=h<11: return "Asian"
    if 11<=h<17: return "London"
    if 17<=h<24: return "NewYork"
    return "Late"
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
def get_kline(sym,interval,limit=1000):
    try:
        r=requests.get(f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}&limit={limit}",timeout=10,headers={"User-Agent":"Mozilla/5.0"}).json()
        d=r.get("data",{})
        if isinstance(d,dict) and "time" in d:
            return [{"time":d["time"][i],"open":float(d["open"][i]),"high":float(d["high"][i]),"low":float(d["low"][i]),"close":float(d["close"][i])} for i in range(len(d["time"]))]
    except Exception as e: print(sym,interval,e)
    return []
def swing_points(daily):
    pts=[]
    for i in range(2,len(daily)-2):
        if daily[i]["high"]>=max(daily[i-2]["high"],daily[i-1]["high"],daily[i+1]["high"],daily[i+2]["high"]):
            pts.append((i,"P",daily[i]["high"]))
        if daily[i]["low"]<=min(daily[i-2]["low"],daily[i-1]["low"],daily[i+1]["low"],daily[i+2]["low"]):
            pts.append((i,"T",daily[i]["low"]))
    clean=[]
    for p in sorted(pts):
        if clean and clean[-1][1]==p[1]:
            if p[1]=="P" and p[2]>clean[-1][2]: clean[-1]=p
            if p[1]=="T" and p[2]<clean[-1][2]: clean[-1]=p
        else: clean.append(p)
    return clean
def sr_levels(daily,monthly,price):
    highs=[]; lows=[]
    for _,t,lv in swing_points(daily[-180:]):
        if t=="P": highs.append(lv)
        else: lows.append(lv)
    for c in monthly[-6:]:
        highs.append(c["high"]); lows.append(c["low"])
    def cluster(levels):
        out=[]
        for lv in sorted(levels):
            found=None
            for o in out:
                if abs(lv-o[0])/o[0]<=0.03: found=o; break
            if found: found[1]+=1; found[0]=(found[0]+lv)/2
            else: out.append([lv,1])
        return [(x,n) for x,n in out]
    resistance=sorted([x for x in cluster(highs) if x[0]>price*1.02])[:4]
    support=sorted([x for x in cluster(lows) if x[0]<price*0.98],reverse=True)[:4]
    return support,resistance
def gap_levels(daily,price):
    below=[]; above=[]
    for i,c in enumerate(daily):
        rng=c["high"]-c["low"]; body=abs(c["close"]-c["open"])
        if rng<=0 or body/rng<=0.7 or body/c["open"]*100<8: continue
        for lv in [c["open"],(c["open"]+c["close"])/2]:
            if any(f["low"]<=lv<=f["high"] for f in daily[i+1:]): continue
            if price*0.65<lv<price: below.append(lv)
            if price<lv<price*1.35: above.append(lv)
    def clean(vals,rev):
        out=[]
        for x in sorted(vals,reverse=rev):
            if not out or abs(x-out[-1])/out[-1]>0.03: out.append(x)
        return out[:4]
    return clean(below,True),clean(above,False)
def session_stats(sym):
    hourly=get_kline(sym,"Min60",720); by_day={}
    for c in hourly:
        dt=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ)
        by_day.setdefault(dt.date(),[]).append((dt.hour,c))
    def stats(hours):
        if not hours: return -1,"NoClear",0
        sessions=[session_name(h) for h in hours]
        best=max(set(sessions),key=sessions.count)
        pct=int(sessions.count(best)/len(sessions)*100)
        if pct<40: return -1,"NoClear",pct
        in_sess=[h for h in hours if session_name(h)==best]
        return max(set(in_sess),key=in_sess.count),best,pct
    peak=[max(arr,key=lambda x:x[1]["high"])[0] for arr in by_day.values()]
    trough=[min(arr,key=lambda x:x[1]["low"])[0] for arr in by_day.values()]
    return stats(peak),stats(trough)
def analyze(sym,daily,monthly,ml,mh,price):
    hist=daily[-180:]; pts=swing_points(hist)
    if len(pts)<4: return None
    pump_days=[]; dump_days=[]; pump_pct=[]; dump_pct=[]
    for a,b in zip(pts,pts[1:]):
        d=b[0]-a[0]
        if d<=0 or d>10: continue
        if a[1]=="T" and b[1]=="P":
            pump_days.append(d); pump_pct.append((b[2]-a[2])/a[2]*100/d)
        if a[1]=="P" and b[1]=="T":
            dump_days.append(d); dump_pct.append((a[2]-b[2])/a[2]*100/d)
    if not pump_days or not dump_days: return None
    pump_days=pump_days[-6:]; dump_days=dump_days[-6:]
    med_pump=statistics.median(pump_days); med_dump=statistics.median(dump_days)
    med_pump_pct=statistics.median(pump_pct[-6:]) if pump_pct else 5
    med_dump_pct=statistics.median(dump_pct[-6:]) if dump_pct else 5
    last_type=pts[-1][1]; days_in=len(hist)-1-pts[-1][0]
    now_state="Pump" if last_type=="T" else "Dump"
    expected=med_pump if now_state=="Pump" else med_dump
    remain=max(0,round(expected-days_in,1))
    support,resistance=sr_levels(daily,monthly,price)
    gaps_below,gaps_above=gap_levels(hist,price)
    # side: near support = LONG, near resistance = SHORT, else by state
    sup_dist=(price-support[0][0])/price*100 if support else 999
    res_dist=(resistance[0][0]-price)/price*100 if resistance else 999
    if sup_dist<=15 and sup_dist<res_dist: side="LONG"
    elif res_dist<=15 and res_dist<sup_dist: side="SHORT"
    elif now_state=="Dump" and sup_dist<=25: side="LONG"
    elif now_state=="Pump" and res_dist<=25: side="SHORT"
    else: side="LONG" if sup_dist<res_dist else "SHORT"
    if side=="LONG":
        cand=[x for x in gaps_above if price*1.05<x<=price*1.35] or [x for x,n in resistance if price*1.05<x<=price*1.35]
        tp1=cand[0] if cand else 0
        tp_pct=(tp1-price)/price*100 if tp1 else 0
        level=support[0][0] if support else ml; level_dist=sup_dist; level_name="Support"
        exp_move=min(50,med_pump_pct*max(remain,1))
    else:
        cand=[x for x in gaps_below if price*0.65<=x<price*0.95] or [x for x,n in support if price*0.65<=x<price*0.95]
        tp1=cand[0] if cand else 0
        tp_pct=(price-tp1)/price*100 if tp1 else 0
        level=resistance[0][0] if resistance else mh; level_dist=res_dist; level_name="Resistance"
        exp_move=min(50,med_dump_pct*max(remain,1))
    reachable=bool(tp1 and exp_move>=tp_pct*0.7)
    regular=1 if max(pump_days)-min(pump_days)<=4 and max(dump_days)-min(dump_days)<=4 else 0
    score=0
    if level_dist<=8: score+=35
    elif level_dist<=15: score+=25
    elif level_dist<=25: score+=10
    if remain<=1: score+=25
    elif remain<=2: score+=15
    elif remain<=3: score+=5
    if tp1 and 10<=tp_pct<=25: score+=25
    elif tp1 and tp_pct<=35: score+=15
    if reachable: score+=10
    if regular: score+=5
    # session only for promising
    peak_info=(-1,"NoClear",0); trough_info=(-1,"NoClear",0)
    if score>=40:
        peak_info,trough_info=session_stats(sym)
        sess=peak_info if side=="SHORT" else trough_info
        if sess[1]!="NoClear": score+=10
    else:
        sess=(-1,"NoClear",0)
    now=datetime.now(TZ)
    turn=(now+timedelta(days=remain)).strftime("%m-%d")
    next_pump_days=remain if now_state=="Dump" else round(remain+med_dump,1)
    next_pump=(now+timedelta(days=next_pump_days)).strftime("%m-%d")
    concise=(f"{side} {sym} {fmt(price)} Score {score} | {level_name} {fmt(level)} {level_dist:.1f}% | "
             f"TP gap {fmt(tp1)} {tp_pct:.1f}% | Pump {pump_days} med {med_pump}d Dump {dump_days} med {med_dump}d | "
             f"Now {now_state} day {days_in} remain {remain}d turn {turn} | Next pump {next_pump} | "
             f"Session {sess[1]} {sess[2]}% {sess[0]}:00 EAT")
    print(concise)
    return {"sym":sym,"side":side,"price":price,"tp1":tp1,"tp_pct":tp_pct,"score":score,"concise":concise,
            "sl":price*1.10 if side=="SHORT" else price*0.90,"runner":ml if side=="SHORT" else mh}
def get_mexc():
    try:
        r=requests.get("https://contract.mexc.com/api/v1/contract/ticker",timeout=20).json(); out={}
        for t in r.get("data",[]):
            raw=t.get("symbol","")
            if "_USDT" not in raw: continue
            sym=raw.replace("_USDT","")
            if sym in ["BTC","ETH"] or sym in STABLECOINS or "STOCK" in sym: continue
            try:
                price=float(t.get("lastPrice",0) or 0)
                change=float(t.get("riseFallRate",0) or 0)*100
            except: continue
            if price: out[sym]={"price":price,"change":change}
        return out
    except Exception as e:
        print("MEXC fail",e); return {}
def get_coingecko_backup():
    out={}
    for page in [1,2,3,4]:
        try:
            r=requests.get(f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}&price_change_percentage=24h",timeout=20).json()
            for c in r:
                sym=c.get("symbol","").upper()
                if sym in STABLECOINS or sym in out: continue
                price=c.get("current_price",0) or 0
                if price: out[sym]={"price":price,"change":c.get("price_change_percentage_24h",0) or 0}
        except Exception as e: print("CoinGecko backup fail",e); break
    return out
def monthly_data(sym):
    m=get_kline(sym,"Month1",12)
    if len(m)>=2: return m,m[-2]["low"],m[-2]["high"]
    if m: return m,m[-1]["low"],m[-1]["high"]
    return [],0,0
def update_tracker(sym,side,pct,hit):
    t=load_json(TRACKER_FILE,{"wins":0,"losses":0,"total_pnl_pct":0.0})
    t["wins" if pct>=0 else "losses"]+=1
    t["total_pnl_pct"]=round(t.get("total_pnl_pct",0)+pct,2); save_json(TRACKER_FILE,t)
    total=t["wins"]+t["losses"]; wr=t["wins"]/total*100 if total else 0
    return f"\nRecord {t['wins']}W {t['losses']}L Win {wr:.0f}% Total {t['total_pnl_pct']:+.1f}%"
def check_active(active,prices):
    hist=load_json(HISTORY_FILE,[]); now=datetime.now(TZ); remove=[]
    for sym,sig in list(active.items()):
        if sym not in prices: continue
        cur=prices[sym]["price"]; entry=sig["price"]; side=sig["side"]
        try:
            t=datetime.fromisoformat(str(sig["time"]).replace("Z","+00:00"))
            if t.tzinfo is None: t=t.replace(tzinfo=TZ)
            days=(now-t).total_seconds()/86400
        except: days=0
        sl_hit=cur>=sig["sl"] if side=="SHORT" else cur<=sig["sl"]
        if sl_hit:
            sig["sl_count"]=sig.get("sl_count",0)+1
            if sig["sl_count"]<2: continue
        else: sig["sl_count"]=0
        tp_hit=cur<=sig["tp1"] if side=="SHORT" else cur>=sig["tp1"]
        hit="TP1" if tp_hit else "SL" if sl_hit and sig.get("sl_count",0)>=2 else "EXPIRED" if days>=MAX_ACTIVE_DAYS else None
        if hit:
            pct=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100
            send_telegram(f"{'✅' if hit=='TP1' else '🛑' if hit=='SL' else '⏰'} <b>{sym} {hit} CLOSE ALL</b>\nEntry {fmt(entry)} Now {fmt(cur)}\nResult {pct:+.1f}%{update_tracker(sym,side,pct,hit)}")
            hist.append({"sym":sym,"side":side,"hit":hit,"time_out":now.isoformat()}); save_json(HISTORY_FILE,hist); remove.append(sym)
    for s in remove: active.pop(s,None)
    return active
def run_once():
    active=load_json(ACTIVE_FILE,{}); now=datetime.now(TZ)
    print("Now",now.strftime("%Y-%m-%d %H:%M"),session_name(now.hour))
    prices=get_mexc(); source="MEXC"
    if not prices:
        prices=get_coingecko_backup(); source="CoinGeckoBackup"
    print("source",source,"coins",len(prices),"active",list(active.keys()))
    active=check_active(active,prices)
    # scan top movers by price change only, no volume. Price change is same across exchanges.
    ranked=sorted(prices.items(),key=lambda x:abs(x[1]["change"]),reverse=True)[:SCAN_TOP]
    results=[]
    for sym,m in ranked:
        if sym in active: continue
        price=m["price"]; monthly,ml,mh=monthly_data(sym)
        if not ml or not mh: continue
        daily=get_kline(sym,"Day1",365)
        if len(daily)<60: continue
        r=analyze(sym,daily,monthly,ml,mh,price)
        if r and r["tp1"]: results.append(r)
    results=sorted(results,key=lambda x:x["score"],reverse=True)
    top=results[:5]
    print("TOP5")
    for r in top: print(r["concise"])
    if top:
        lines=[f"📊 <b>TOP {len(top)} CONCISE {session_name(now.hour)}</b>"]
        for i,r in enumerate(top,1):
            emoji="🟢" if r["side"]=="LONG" else "🔴"
            lines.append(f"{i}. {emoji} {r['concise']}")
        send_telegram("\n".join(lines))
    # signal only score 70 plus, TP within 35 already
    slots={"LONG":MAX_LONG-sum(1 for v in active.values() if v["side"]=="LONG"),"SHORT":MAX_SHORT-sum(1 for v in active.values() if v["side"]=="SHORT")}
    sent=0
    for r in top:
        if r["score"]<70 or sent>=5 or slots[r["side"]]<=0 or was_sent_recently(r["sym"]): continue
        active[r["sym"]]={"sym":r["sym"],"side":r["side"],"price":r["price"],"tp1":r["tp1"],"sl":r["sl"],"time":now.isoformat(),"sl_count":0}
        mark_sent(r["sym"]); sent+=1; slots[r["side"]]-=1
        emoji="🟢" if r["side"]=="LONG" else "🔴"
        send_telegram(f"{emoji} <b>{r['side']} {r['sym']} CHOP</b>\nEntry {fmt(r['price'])}\nSL {fmt(r['sl'])} Close Only\nTP1 Gap {fmt(r['tp1'])} +{r['tp_pct']:.1f}% Sell ALL\n{r['concise']}")
    save_json(ACTIVE_FILE,active); print("done active",len(active),"sent",sent)
if __name__=="__main__":
    run_once()
