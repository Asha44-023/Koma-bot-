# V900.3 PATCH W BACKTEST MONTHLY STRUCTURE GAPS SESSION ANTICIPATE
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
def swing_points(daily):
    pts=[]
    for i in range(2,len(daily)-2):
        if daily[i]["high"]>=daily[i-1]["high"] and daily[i]["high"]>=daily[i+1]["high"] and daily[i]["high"]>=daily[i-2]["high"] and daily[i]["high"]>=daily[i+2]["high"]:
            pts.append((i,"P",daily[i]["high"]))
        if daily[i]["low"]<=daily[i-1]["low"] and daily[i]["low"]<=daily[i+1]["low"] and daily[i]["low"]<=daily[i-2]["low"] and daily[i]["low"]<=daily[i+2]["low"]:
            pts.append((i,"T",daily[i]["low"]))
    pts=sorted(pts); clean=[]
    for p in pts:
        if clean and clean[-1][1]==p[1]:
            if p[1]=="P" and p[2]>clean[-1][2]: clean[-1]=p
            if p[1]=="T" and p[2]<clean[-1][2]: clean[-1]=p
        else: clean.append(p)
    return clean
def gap_levels(daily,price):
    below=[]; above=[]
    for i,c in enumerate(daily):
        rng=c["high"]-c["low"]; body=abs(c["close"]-c["open"])
        if rng<=0 or body/rng<=0.7 or body/c["open"]*100<10: continue
        levels=[c["open"],(c["open"]+c["close"])/2]
        for lv in levels:
            filled=False
            for f in daily[i+1:]:
                if f["low"]<=lv<=f["high"]: filled=True; break
            if filled: continue
            if lv<price: below.append(lv)
            elif lv>price: above.append(lv)
    def clean(vals,reverse):
        out=[]
        for x in sorted(vals,reverse=reverse):
            if not out or abs(x-out[-1])/out[-1]>0.03: out.append(x)
        return out[:4]
    return clean(below,True),clean(above,False)
def session_stats(hours):
    if not hours: return -1,"Unknown",0
    peak=max(set(hours),key=hours.count)
    sessions=[session_name(h) for h in hours]
    best=max(set(sessions),key=sessions.count)
    return peak,best,int(sessions.count(best)/len(sessions)*100)
def backtest(sym,daily,monthly,ml,mh,price,face):
    # monthly structure prior to now
    mtxt=[]
    for c in monthly[-4:-1]:
        d=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ).strftime("%Y-%m")
        mtxt.append(f"{d} H{fmt(c['high'])} L{fmt(c['low'])}")
    ceil_touch=sum(1 for c in daily[-180:] if c["high"]>=mh*0.95)
    bot_touch=sum(1 for c in daily[-180:] if c["low"]<=ml*1.05)
    pts=swing_points(daily[-180:])
    base=len(daily)-len(daily[-180:])
    pump_days=[]; dump_days=[]
    for a,b in zip(pts,pts[1:]):
        d=b[0]-a[0]
        if a[1]=="T" and b[1]=="P": pump_days.append(d)
        if a[1]=="P" and b[1]=="T": dump_days.append(d)
    pump_days=pump_days[-6:]; dump_days=dump_days[-6:]
    avg_pump=sum(pump_days)/len(pump_days) if pump_days else 2
    avg_dump=sum(dump_days)/len(dump_days) if dump_days else 2
    last_type=pts[-1][1] if pts else "?"
    days_in=(len(daily[-180:])-1-pts[-1][0]) if pts else 0
    now_state="Pump" if last_type=="T" else "Dump" if last_type=="P" else "Unknown"
    expected=avg_pump if now_state=="Pump" else avg_dump
    remain=max(0,round(expected-days_in,1))
    # simulate past chop: short swing high to -10% before +10%, long swing low to +10% before -10%
    sw=sl_=lw=ll=0; s_days=[]; l_days=[]
    hist=daily[-180:]
    for idx,typ,lv in pts[:-1]:
        entry=hist[idx]["close"]
        for j in range(idx+1,min(len(hist),idx+15)):
            hi=hist[j]["high"]; lo=hist[j]["low"]
            if typ=="P":
                if lo<=entry*0.90: sw+=1; s_days.append(j-idx); break
                if hi>=entry*1.10: sl_+=1; break
            else:
                if hi>=entry*1.10: lw+=1; l_days.append(j-idx); break
                if lo<=entry*0.90: ll+=1; break
    below,above=gap_levels(daily[-180:],price)
    hourly=get_mexc_kline(sym,"Min60",1000)
    peak_hours=[]; trough_hours=[]
    # hourly swing approximation: top/bottom 5% range touches
    for c in hourly[-720:]:
        h=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ).hour
        if c["high"]>=mh*0.95: peak_hours.append(h)
        if c["low"]<=ml*1.05: trough_hours.append(h)
    # if no monthly touch in hourly, use daily swing hour proxy from hourly extremes per day
    if not peak_hours or not trough_hours:
        by_day={}
        for c in hourly[-720:]:
            dt=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ)
            by_day.setdefault(dt.date(),[]).append((dt.hour,c))
        for day,arr in by_day.items():
            peak_hours.append(max(arr,key=lambda x:x[1]["high"])[0])
            trough_hours.append(min(arr,key=lambda x:x[1]["low"])[0])
    peak_hour,pump_sess,pump_pct=session_stats(peak_hours)
    trough_hour,dump_sess,dump_pct=session_stats(trough_hours)
    now=datetime.now(TZ)
    if face=="SHORT":
        target_hour,target_sess=peak_hour,pump_sess; action="Anticipated dump after high grab"
        bt=f"Past short high {sw}W {sl_}L TP10 avg {sum(s_days)/len(s_days):.1f}d" if s_days else f"Past short high {sw}W {sl_}L"
    else:
        target_hour,target_sess=trough_hour,dump_sess; action="Anticipated pump after low grab"
        bt=f"Past long low {lw}W {ll}L TP10 avg {sum(l_days)/len(l_days):.1f}d" if l_days else f"Past long low {lw}W {ll}L"
    eta=(target_hour-now.hour)%24 if target_hour>=0 else 999
    when="Today" if now.hour+eta<24 else "Tomorrow"
    info=(f"Backtest Monthly {' | '.join(mtxt)}\n"
          f"Structure Ceil {fmt(mh)} touch {ceil_touch} Bot {fmt(ml)} touch {bot_touch}\n"
          f"Gaps below {[fmt(x) for x in below]} above {[fmt(x) for x in above]}\n"
          f"Cycle Pump {pump_days} avg {avg_pump:.1f}d Dump {dump_days} avg {avg_dump:.1f}d\n"
          f"Now {now_state} day {days_in} Remain {remain}d\n"
          f"High {pump_sess} {pump_pct}% {peak_hour}:00 EAT Low {dump_sess} {dump_pct}% {trough_hour}:00 EAT\n"
          f"{bt}\n"
          f"{action}: {when} {target_hour}:00 EAT {target_sess} in {eta}h, turn in {remain}d")
    return info,target_hour,eta,below,above,avg_pump,avg_dump,days_in,now_state
def analyze_patch_w(sym,daily,monthly,ml,mh,price,face):
    if not daily or len(daily)<60 or mh<=ml: return 0,"UNKNOWN",-1,999,0,0,0,""
    info,target_hour,eta,below,above,avg_pump,avg_dump,days_in,now_state=backtest(sym,daily,monthly,ml,mh,price,face)
    dist=abs(mh-price)/mh*100 if face=="SHORT" else abs(price-ml)/ml*100
    zone=30 if dist<=3 else 22 if dist<=8 else 12 if dist<=15 else 0
    liq_score=15 if (face=="SHORT" and price>=mh*0.92) or (face=="LONG" and price<=ml*1.08) else 8
    cand=[x for x in below if x<price*0.95] if face=="SHORT" else [x for x in above if x>price*1.05]
    # fallback structure levels if no gap
    if not cand:
        pts=swing_points(daily[-90:])
        levels=[lv for _,t,lv in pts if (face=="SHORT" and t=="T") or (face=="LONG" and t=="P")]
        cand=sorted([x for x in levels if x<price*0.95],reverse=True) if face=="SHORT" else sorted([x for x in levels if x>price*1.05])
    tp1=cand[0] if cand else 0
    tp2=cand[1] if len(cand)>1 else (ml if face=="SHORT" else mh)
    runner=ml if face=="SHORT" else mh
    fill=25 if tp1 and 5<=abs(tp1-price)/price*100<=35 else 10 if tp1 else 0
    expected=avg_pump if now_state=="Pump" else avg_dump
    timing=20 if days_in>=expected*0.8 else int(20*days_in/max(expected,1))
    cons=10
    score=zone+liq_score+fill+timing+cons
    if eta<=3: score=min(100,score+5)
    cycle="SAME DAY" if (avg_pump+avg_dump)/2<=1.5 else "MULTI DAY"
    print(sym,face,"price",fmt(price),"ml",fmt(ml),"mh",fmt(mh),"dist",round(dist,1),"PATCH W",score,"zone",zone,"liq",liq_score,"fill",fill,"timing",timing,cycle,"tp1",fmt(tp1))
    print(info.replace("\n"," | "))
    return score,cycle,target_hour,eta,tp1,tp2,runner,info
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
    m=get_mexc_kline(sym,"Month1",12)
    if len(m)>=2: return m,m[-2]["low"],m[-2]["high"]
    if m: return m,m[-1]["low"],m[-1]["high"]
    return [],0,0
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
    print("Now",now.strftime("%Y-%m-%d %H:%M"),session_name(now.hour))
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
        price=m["price"]; monthly,ml,mh=monthly_data(sym)
        if not ml or not mh or (mh-ml)/ml*100<30: continue
        near_low=abs(price-ml)/ml<Q_FACE_TOL; near_high=abs(price-mh)/mh<Q_FACE_TOL
        if near_low and near_high: continue
        daily=get_mexc_kline(sym,"Day1",1000)
        if not near_low and not near_high:
            is_m,atr,max1d,move7=check_monster(daily,"SHORT"); side="SHORT"
            if not is_m:
                is_m,atr,max1d,move7=check_monster(daily,"LONG"); side="LONG"
            if is_m and max1d>=VOLATILE_MIN_1D and len(volatile)<VOLATILE_MAX_PER_SCAN:
                score,cycle,peak,eta,tp1,tp2,runner,info=analyze_patch_w(sym,daily,monthly,ml,mh,price,side)
                if tp1 and score>=60:
                    sl=price*1.10 if side=="SHORT" else price*0.90
                    volatile.append({"sym":sym,"side":side,"price":price,"tp1":tp1,"tp2":tp2,"runner":runner,"sl":sl,"score":score,"cycle":cycle,"peak":peak,"eta":eta,"label":"VOLATILE","info":info})
            continue
        face="LONG" if near_low else "SHORT"; side=face
        is_m,atr,max1d,move7=check_monster(daily,face)
        if not is_m: continue
        score,cycle,peak,eta,tp1,tp2,runner,info=analyze_patch_w(sym,daily,monthly,ml,mh,price,face)
        if score<55 or not tp1: continue
        if score<60 and eta<=6:
            zone=f"{fmt(mh*0.99)} - {fmt(mh*1.01)}" if side=="SHORT" else f"{fmt(ml*0.99)} - {fmt(ml*1.01)}"
            send_telegram(f"👀 <b>WATCH AHEAD {side} {sym}</b>\nLimit zone {zone}\nTP1 Gap Fill {fmt(tp1)}\nScore {score} {cycle}\n{info}")
            continue
        if score<60: continue
        atr1=calc_atr_pct(daily,1) or atr
        buffer=min(max(price*0.10,price*atr1/100*1.5),price*0.40)
        sl=price+buffer if side=="SHORT" else max(price-buffer,price*0.05)
        candidates.append({"sym":sym,"side":side,"price":price,"tp1":tp1,"tp2":tp2,"runner":runner,"sl":sl,"score":score,"cycle":cycle,"peak":peak,"eta":eta,"label":"MONTHLY","info":info})
    all_c=sorted(candidates+volatile,key=lambda x:x["score"],reverse=True); sent=0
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
        send_telegram(f"{emoji} <b>{c['side']} {sym} {c['label']} CHOP</b>\nEntry {fmt(c['price'])}\nSL {fmt(c['sl'])} Close Only\nTP1 Gap Fill {fmt(c['tp1'])} Sell ALL\nNext {fmt(c['tp2'])}\nCeiling Bottom {fmt(c['runner'])}\nScore {c['score']}/100 {c['cycle']}\n{c['info']}")
    save_json(ACTIVE_FILE,active); print("done active",len(active),"sent",sent)
if __name__=="__main__":
    run_once()
