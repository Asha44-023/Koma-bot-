# V900.3 SUPPORT RESISTANCE PUMP DUMP DAYS GAP LIQUIDITY PREDICTION
import json, os, requests
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Africa/Nairobi"); UTC=timezone.utc
ACTIVE_FILE="active.json"; HISTORY_FILE="movers_history.json"; TRACKER_FILE="tracker.json"; SENT_FILE="sent.json"
TELEGRAM_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")
MIN_VOLUME=5000000; MAX_ACTIVE_DAYS=3; MAX_LONG=5; MAX_SHORT=5
Q_MIN_ATR_PCT=20.0; Q_ATR_PERIOD=3; Q_MIN_1D_RANGE_PCT=100.0
VOLATILE_MIN_1D=150.0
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
def atr_pct(candles,period=3):
    if len(candles)<period+1: return 0
    trs=[max(candles[i]["high"]-candles[i]["low"],abs(candles[i]["high"]-candles[i-1]["close"]),abs(candles[i]["low"]-candles[i-1]["close"])) for i in range(1,len(candles))]
    atr=sum(trs[-period:])/min(period,len(trs)); p=candles[-1]["close"]
    return atr/p*100 if p else 0
def monster(daily,face):
    if not daily or len(daily)<30: return False
    last=daily[-365:]; price=last[-1]["close"]
    max1d=max([(c["high"]-c["low"])/c["low"]*100 for c in last if c["low"]>0],default=0)
    if atr_pct(last,Q_ATR_PERIOD)<Q_MIN_ATR_PCT or max1d<Q_MIN_1D_RANGE_PCT: return False
    p7=last[-8]["close"] if len(last)>=8 else last[0]["close"]
    move7=(price-p7)/p7*100 if p7 else 0
    if face=="SHORT" and move7<50: return False
    if face=="LONG" and move7>-30: return False
    return True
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
        return [(round(x,8),n) for x,n in out]
    resistance=[x for x in cluster(highs) if x[0]>price*1.02]
    support=[x for x in cluster(lows) if x[0]<price*0.98]
    resistance=sorted(resistance)[:4]
    support=sorted(support,reverse=True)[:4]
    return support,resistance
def gap_levels(daily,price):
    below=[]; above=[]
    for i,c in enumerate(daily):
        rng=c["high"]-c["low"]; body=abs(c["close"]-c["open"])
        if rng<=0 or body/rng<=0.7 or body/c["open"]*100<10: continue
        for lv in [c["open"],(c["open"]+c["close"])/2]:
            if any(f["low"]<=lv<=f["high"] for f in daily[i+1:]): continue
            if price*0.5<lv<price: below.append(lv)
            if price<lv<price*1.6: above.append(lv)
    def clean(vals,rev):
        out=[]
        for x in sorted(vals,reverse=rev):
            if not out or abs(x-out[-1])/out[-1]>0.03: out.append(x)
        return out[:4]
    return clean(below,True),clean(above,False)
def session_stats(hours):
    if not hours: return -1,"NoClear",0
    sessions=[session_name(h) for h in hours]
    best=max(set(sessions),key=sessions.count)
    pct=int(sessions.count(best)/len(sessions)*100)
    if pct<40: return -1,"NoClear",pct
    in_sess=[h for h in hours if session_name(h)==best]
    hour=max(set(in_sess),key=in_sess.count)
    return hour,best,pct
def analyze(sym,daily,monthly,ml,mh,price,face):
    hist=daily[-180:]; pts=swing_points(hist)
    pump_days=[]; dump_days=[]; pump_pct=[]; dump_pct=[]
    for a,b in zip(pts,pts[1:]):
        d=b[0]-a[0]
        if d>14: continue
        if a[1]=="T" and b[1]=="P":
            pump_days.append(d); pump_pct.append((b[2]-a[2])/a[2]*100/max(d,1))
        if a[1]=="P" and b[1]=="T":
            dump_days.append(d); dump_pct.append((a[2]-b[2])/a[2]*100/max(d,1))
    pump_days=pump_days[-6:]; dump_days=dump_days[-6:]
    avg_pump=sum(pump_days)/len(pump_days) if pump_days else 2
    avg_dump=sum(dump_days)/len(dump_days) if dump_days else 2
    avg_pump_pct=sum(pump_pct[-6:])/len(pump_pct[-6:]) if pump_pct else 10
    avg_dump_pct=sum(dump_pct[-6:])/len(dump_pct[-6:]) if dump_pct else 10
    last_type=pts[-1][1] if pts else "?"
    days_in=len(hist)-1-pts[-1][0] if pts else 0
    now_state="Pump" if last_type=="T" else "Dump" if last_type=="P" else "Unknown"
    expected=avg_pump if now_state=="Pump" else avg_dump
    remain=max(0,round(expected-days_in,1))
    support,resistance=sr_levels(daily,monthly,price)
    gaps_below,gaps_above=gap_levels(hist,price)
    hourly=get_kline(sym,"Min60",1000)
    by_day={}
    for c in hourly[-720:]:
        dt=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ)
        by_day.setdefault(dt.date(),[]).append((dt.hour,c))
    peak_hours=[max(arr,key=lambda x:x[1]["high"])[0] for arr in by_day.values()]
    trough_hours=[min(arr,key=lambda x:x[1]["low"])[0] for arr in by_day.values()]
    peak_hour,pump_sess,pump_sess_pct=session_stats(peak_hours)
    trough_hour,dump_sess,dump_sess_pct=session_stats(trough_hours)
    now=datetime.now(TZ)
    # prediction target: if pumping, target resistance/gap above; if dumping, target support/gap below
    if now_state=="Pump":
        target=resistance[0][0] if resistance else (gaps_above[0] if gaps_above else mh)
        gap=gaps_above[0] if gaps_above else target
        liq=target*1.02
        exp_move=avg_pump_pct*remain
        need=(target-price)/price*100
        reachable="YES" if exp_move>=need*0.7 else "WEAK"
        pred=f"Continue pump {remain}d to resistance {fmt(target)} +{need:.1f}% fill gap {fmt(gap)} take liquidity {fmt(liq)} Reachable {reachable} exp move {exp_move:.1f}% then dump {avg_dump:.1f}d to support {fmt(support[0][0]) if support else fmt(ml)}"
        next_pump_days=round(remain+avg_dump,1)
        target_hour,target_sess=peak_hour,pump_sess
    else:
        target=support[0][0] if support else (gaps_below[0] if gaps_below else ml)
        gap=gaps_below[0] if gaps_below else target
        liq=target*0.98
        exp_move=avg_dump_pct*remain
        need=(price-target)/price*100
        reachable="YES" if exp_move>=need*0.7 else "WEAK"
        pred=f"Continue dump {remain}d to support {fmt(target)} -{need:.1f}% fill gap {fmt(gap)} take liquidity {fmt(liq)} Reachable {reachable} exp move {exp_move:.1f}% then pump {avg_pump:.1f}d to resistance {fmt(resistance[0][0]) if resistance else fmt(mh)}"
        next_pump_days=remain
        target_hour,target_sess=trough_hour,dump_sess
    eta=(target_hour-now.hour)%24 if target_hour>=0 else 999
    turn_date=(now+timedelta(days=remain)).strftime("%Y-%m-%d")
    next_pump_date=(now+timedelta(days=next_pump_days)).strftime("%Y-%m-%d")
    sup_txt=", ".join([f"{fmt(x)} x{n} -{(price-x)/price*100:.1f}%" for x,n in support]) or "none"
    res_txt=", ".join([f"{fmt(x)} x{n} +{(x-price)/price*100:.1f}%" for x,n in resistance]) or "none"
    info=(f"Support below: {sup_txt}\n"
          f"Resistance above: {res_txt}\n"
          f"Gaps below {[fmt(x) for x in gaps_below]} above {[fmt(x) for x in gaps_above]}\n"
          f"Pump days {pump_days} avg {avg_pump:.1f}d {avg_pump_pct:.1f}%/day\n"
          f"Dump days {dump_days} avg {avg_dump:.1f}d {avg_dump_pct:.1f}%/day\n"
          f"Now {now_state} day {days_in} Remain {remain}d Turn {turn_date}\n"
          f"High session {pump_sess} {pump_sess_pct}% {peak_hour}:00 EAT Low session {dump_sess} {dump_sess_pct}% {trough_hour}:00 EAT\n"
          f"Prediction: {pred}\n"
          f"Next pump start about {next_pump_date} in {next_pump_days}d")
    # score for signal: near support long, near resistance short, remain small, gap reachable
    near_sup=support and (price-support[0][0])/price*100<=15
    near_res=resistance and (resistance[0][0]-price)/price*100<=15
    score=0
    if face=="LONG" and near_sup: score+=35
    if face=="SHORT" and near_res: score+=35
    if remain<=1: score+=25
    elif remain<=2: score+=15
    if reachable=="YES": score+=25
    if target_sess!="NoClear": score+=15
    tp1=0; tp2=0; runner=0
    if face=="LONG":
        cand=[x for x in gaps_above if x>price*1.05] or [x for x,n in resistance if x>price*1.05]
        tp1=cand[0] if cand else 0; tp2=cand[1] if len(cand)>1 else mh; runner=mh
    else:
        cand=[x for x in gaps_below if x<price*0.95] or [x for x,n in support if x<price*0.95]
        tp1=cand[0] if cand else 0; tp2=cand[1] if len(cand)>1 else ml; runner=ml
    print(sym,face,"price",fmt(price),"score",score,"tp1",fmt(tp1))
    print(info.replace("\n"," | "))
    return score,target_hour,eta,tp1,tp2,runner,info
def get_global():
    out={}
    for page in [1,2,3,4]:
        try:
            r=requests.get(f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}&price_change_percentage=7d&sparkline=true",timeout=20).json()
            for c in r:
                sym=c.get("symbol","").upper()
                if sym in STABLECOINS or sym in out: continue
                out[sym]={"vol":c.get("total_volume",0) or 0,"spark":(c.get("sparkline_in_7d",{}) or {}).get("price",[]) or []}
        except Exception as e: print("global",e); break
    return out
def get_mexc():
    r=requests.get("https://contract.mexc.com/api/v1/contract/ticker",timeout=20).json(); out={}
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
def monthly_data(sym):
    m=get_kline(sym,"Month1",12)
    if len(m)>=2: return m,m[-2]["low"],m[-2]["high"]
    if m: return m,m[-1]["low"],m[-1]["high"]
    return [],0,0
def update_tracker(sym,side,pct,hit):
    t=load_json(TRACKER_FILE,{"wins":0,"losses":0,"total_pnl_pct":0.0,"history":[]})
    t["wins" if pct>=0 else "losses"]+=1
    t["total_pnl_pct"]=round(t.get("total_pnl_pct",0)+pct,2)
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
            hist.append({"sym":sym,"side":side,"entry":entry,"exit_price":cur,"hit":hit,"time_out":now.isoformat()})
            save_json(HISTORY_FILE,hist); remove.append(sym)
    for s in remove: active.pop(s,None)
    return active
def run_once():
    active=load_json(ACTIVE_FILE,{}); now=datetime.now(TZ)
    print("Now",now.strftime("%Y-%m-%d %H:%M"),session_name(now.hour))
    global_data=get_global(); mexc=get_mexc()
    print("active",list(active.keys()),"mexc",len(mexc))
    active=check_active(active,mexc)
    slots={"LONG":MAX_LONG-sum(1 for v in active.values() if v["side"]=="LONG"),"SHORT":MAX_SHORT-sum(1 for v in active.values() if v["side"]=="SHORT")}
    candidates=[]
    for sym,m in mexc.items():
        if sym in active or was_sent_recently(sym): continue
        g=global_data.get(sym)
        if not g or not g["spark"] or max(g["vol"],m["vol"])<MIN_VOLUME: continue
        price=m["price"]; monthly,ml,mh=monthly_data(sym)
        if not ml or not mh or (mh-ml)/ml*100<30: continue
        daily=get_kline(sym,"Day1",1000)
        # decide side by nearest monthly face, else by swing state in analyze via both checks
        near_low=abs(price-ml)/ml<0.20; near_high=abs(price-mh)/mh<0.20
        if near_low and not near_high: sides=["LONG"]
        elif near_high and not near_low: sides=["SHORT"]
        else: sides=["LONG","SHORT"]
        for side in sides:
            if not monster(daily,side): continue
            score,peak,eta,tp1,tp2,runner,info=analyze(sym,daily,monthly,ml,mh,price,side)
            if score<50 or not tp1: continue
            if score<60:
                send_telegram(f"👀 <b>WATCH {side} {sym}</b>\nPrice {fmt(price)} TP Gap {fmt(tp1)} Score {score}\n{info}")
                continue
            sl=price*1.10 if side=="SHORT" else price*0.90
            candidates.append({"sym":sym,"side":side,"price":price,"tp1":tp1,"tp2":tp2,"runner":runner,"sl":sl,"score":score,"info":info})
            break
    sent=0
    for c in sorted(candidates,key=lambda x:x["score"],reverse=True):
        if sent>=5 or slots[c["side"]]<=0 or c["sym"] in active: continue
        active[c["sym"]]={"sym":c["sym"],"side":c["side"],"price":c["price"],"tp1":c["tp1"],"tp2":c["tp2"],"runner":c["runner"],"sl":c["sl"],"time":now.isoformat(),"sl_count":0}
        mark_sent(c["sym"]); sent+=1; slots[c["side"]]-=1
        emoji="🟢" if c["side"]=="LONG" else "🔴"
        send_telegram(f"{emoji} <b>{c['side']} {c['sym']} CHOP</b>\nEntry {fmt(c['price'])}\nSL {fmt(c['sl'])} Close Only\nTP1 Gap Fill {fmt(c['tp1'])} Sell ALL\nNext {fmt(c['tp2'])}\nScore {c['score']}/100\n{c['info']}")
    save_json(ACTIVE_FILE,active); print("done active",len(active),"sent",sent)
if __name__=="__main__":
    run_once()
