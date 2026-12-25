# V900.3 FORECAST TIMELINE + HTF STRICT + FAR TP20 + ACTIVE5 WATCH
import json, os, requests, statistics
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Africa/Nairobi"); UTC=timezone.utc
ACTIVE_FILE="active.json"; WATCH_FILE="watchlist.json"; TRACKER_FILE="tracker.json"
TELEGRAM_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")
MAX_ACTIVE=5; MAX_WATCH=10; MAX_ACTIVE_DAYS=3; SCAN_TOP=120
STABLECOINS={"USDT","USDC","DAI","FDUSD","TUSD","USDE","USDS","USD1","PYUSD","GUSD","FRAX","LUSD","SUSDE","WBTC","CBBTC","EURC","XUSD","AUSD","USDG","USDD"}
def load_json(p,d):
    try:
        with open(p) as f:
            x=json.load(f); return x if type(x)==type(d) else d
    except: return d
def save_json(p,d):
    with open(p,"w") as f: json.dump(d,f,indent=2)
def send_telegram(msg):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID: print("TELEGRAM missing"); return
    try:
        r=requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",json={"chat_id":TELEGRAM_CHAT_ID,"text":msg,"parse_mode":"HTML"},timeout=10); print("TELEGRAM",r.status_code)
    except Exception as e: print(e)
def fmt(p): return f"{p:.8f}".rstrip('0').rstrip('.') if p else "0"
def session_name(h): return "Asian" if 3<=h<11 else "London" if 11<=h<17 else "NewYork" if 17<=h<24 else "Late"
def get_kline(sym,interval,limit=1000):
    try:
        r=requests.get(f"https://contract.mexc.com/api/v1/contract/kline/{sym}_USDT?interval={interval}&limit={limit}",timeout=10,headers={"User-Agent":"Mozilla/5.0"}).json(); d=r.get("data",{})
        if isinstance(d,dict) and "time" in d: return [{"time":d["time"][i],"open":float(d["open"][i]),"high":float(d["high"][i]),"low":float(d["low"][i]),"close":float(d["close"][i])} for i in range(len(d["time"]))]
    except: return []
    return []
def swing_points(daily):
    pts=[]
    for i in range(2,len(daily)-2):
        if daily[i]["high"]>=max(daily[i-2]["high"],daily[i-1]["high"],daily[i+1]["high"],daily[i+2]["high"]): pts.append((i,"P",daily[i]["high"]))
        if daily[i]["low"]<=min(daily[i-2]["low"],daily[i-1]["low"],daily[i+1]["low"],daily[i+2]["low"]): pts.append((i,"T",daily[i]["low"]))
    clean=[]
    for p in sorted(pts):
        if clean and clean[-1][1]==p[1]:
            if p[1]=="P" and p[2]>clean[-1][2]: clean[-1]=p
            if p[1]=="T" and p[2]<clean[-1][2]: clean[-1]=p
        else: clean.append(p)
    return clean
def htf_trend(daily,monthly,price):
    m=monthly[-4:] if len(monthly)>=4 else monthly; total=0
    if len(m)>=3:
        if m[-1]["high"]<m[-2]["high"] and m[-1]["low"]<m[-2]["low"]: total-=2
        if m[-1]["high"]>m[-2]["high"] and m[-1]["low"]>m[-2]["low"]: total+=2
        if m[-1]["close"]<m[-2]["close"]<m[-3]["close"]: total-=2
        if m[-1]["close"]>m[-2]["close"]>m[-3]["close"]: total+=2
        total+= -1 if price<m[-1]["open"] else 1
        if price<m[-2]["low"]: total-=1
        if price>m[-2]["high"]: total+=1
    pts=swing_points(daily[-90:]); peaks=[x[2] for x in pts if x[1]=="P"]; troughs=[x[2] for x in pts if x[1]=="T"]
    if len(peaks)>=2 and len(troughs)>=2:
        if peaks[-1]<peaks[-2] and troughs[-1]<troughs[-2]: total-=2
        if peaks[-1]>peaks[-2] and troughs[-1]>troughs[-2]: total+=2
    ret90=0
    if len(daily)>=90:
        ret90=(price-daily[-90]["close"])/daily[-90]["close"]*100; total+= -3 if ret90<=-25 else -1 if ret90<=-10 else 3 if ret90>=25 else 1 if ret90>=10 else 0
    if len(daily)>=180:
        if price<max(c["high"] for c in daily[-180:])*0.5: total-=2
        if price>min(c["low"] for c in daily[-180:])*2: total+=2
    return ("MonthlyDump" if total<=-3 else "MonthlyPump" if total>=3 else "MonthlySideways"),total,round(ret90)
def sr_levels(daily,monthly,price):
    highs=[]; lows=[]
    for _,t,lv in swing_points(daily[-180:]): (highs if t=="P" else lows).append(lv)
    for c in monthly[-6:]: highs.append(c["high"]); lows.append(c["low"])
    def cluster(levels):
        out=[]
        for lv in sorted(levels):
            f=next((o for o in out if abs(lv-o[0])/o[0]<=0.03),None)
            if f: f[1]+=1; f[0]=(f[0]+lv)/2
            else: out.append([lv,1])
        return [(x,n) for x,n in out]
    return sorted([x for x in cluster(lows) if x[0]<price*0.98],reverse=True),sorted([x for x in cluster(highs) if x[0]>price*1.02])
def gap_levels(daily,price):
    below=[]; above=[]
    for i,c in enumerate(daily):
        rng=c["high"]-c["low"]; body=abs(c["close"]-c["open"])
        if rng<=0 or body/rng<=0.7 or body/c["open"]*100<8: continue
        for lv in [c["open"],(c["open"]+c["close"])/2]:
            if any(f["low"]<=lv<=f["high"] for f in daily[i+1:]): continue
            if price*0.4<lv<price: below.append(lv)
            if price<lv<price*1.8: above.append(lv)
    def clean(vals,rev):
        out=[]
        for x in sorted(vals,reverse=rev):
            if not out or abs(x-out[-1])/out[-1]>0.03: out.append(x)
        return out[:8]
    return clean(below,True),clean(above,False)
def session_stats(sym):
    hourly=get_kline(sym,"Min60",720); by_day={}
    for c in hourly:
        dt=datetime.fromtimestamp(c["time"],tz=UTC).astimezone(TZ); by_day.setdefault(dt.date(),[]).append((dt.hour,c))
    def stats(hours):
        if not hours: return -1,"NoClear",0
        s=[session_name(h) for h in hours]; best=max(set(s),key=s.count); pct=int(s.count(best)/len(s)*100)
        if pct<40: return -1,"NoClear",pct
        in_s=[h for h in hours if session_name(h)==best]; return max(set(in_s),key=in_s.count),best,pct
    return stats([max(a,key=lambda x:x[1]["high"])[0] for a in by_day.values()]),stats([min(a,key=lambda x:x[1]["low"])[0] for a in by_day.values()])
def analyze(sym,daily,monthly,ml,mh,price):
    hist=daily[-180:]; pts=swing_points(hist)
    if len(pts)<4: return None
    pump_days=[]; dump_days=[]; pump_total=[]; dump_total=[]
    for a,b in zip(pts,pts[1:]):
        d=b[0]-a[0]
        if d<=0 or d>10: continue
        if a[1]=="T" and b[1]=="P": pump_days.append(d); pump_total.append((b[2]-a[2])/a[2]*100)
        if a[1]=="P" and b[1]=="T": dump_days.append(d); dump_total.append((a[2]-b[2])/a[2]*100)
    if not pump_days or not dump_days: return None
    pump_days=pump_days[-6:]; dump_days=dump_days[-6:]; pump_total=pump_total[-6:]; dump_total=dump_total[-6:]
    med_pump=statistics.median(pump_days); med_dump=statistics.median(dump_days)
    med_pump_move=statistics.median(pump_total) if pump_total else 20; med_dump_move=statistics.median(dump_total) if dump_total else 20
    days_in=len(hist)-1-pts[-1][0]; now_state="Pump" if pts[-1][1]=="T" else "Dump"; expected=med_pump if now_state=="Pump" else med_dump
    remain=max(0,round(expected-days_in,1)); overdue=max(0,round(days_in-expected,1)); side="SHORT" if now_state=="Pump" else "LONG"
    trend,trend_score,ret90=htf_trend(daily,monthly,price)
    if side=="LONG" and trend!="MonthlyPump": return None
    if side=="SHORT" and trend!="MonthlyDump": return None
    support,resistance=sr_levels(daily,monthly,price); gaps_below,gaps_above=gap_levels(hist,price)
    if side=="LONG":
        cand=sorted(set([x for x in gaps_above if x>price*1.05]+[x for x,n in resistance if x>price*1.05])); near=cand[0] if cand else price*1.10; far=[x for x in cand if price*1.20<=x<=price*1.60]; tp1=far[0] if far else price*1.25
        level=support[0][0] if support else ml; level_dist=(price-level)/price*100 if level else 999; level_name="Support"; exp_move=med_pump_move
    else:
        cand=sorted(set([x for x in gaps_below if x<price*0.95]+[x for x,n in support if x<price*0.95]),reverse=True); near=cand[0] if cand else price*0.90; far=[x for x in cand if price*0.40<=x<=price*0.80]; tp1=far[0] if far else price*0.75
        level=resistance[0][0] if resistance else mh; level_dist=(level-price)/price*100 if level else 999; level_name="Resistance"; exp_move=med_dump_move
    tp_pct=abs(tp1-price)/price*100; near_pct=abs(near-price)/price*100; score=15
    score+=30 if level_dist<=8 else 20 if level_dist<=15 else 8 if level_dist<=25 else 0
    score+=25 if overdue<=1 and remain<=1 else 15 if remain<=2 and overdue==0 else 0
    score-=20 if overdue>2 else 10 if overdue>1 else 0
    score+=20 if exp_move>=20 else 10 if exp_move>=15 else -10 if exp_move<10 else 0
    tight=max(pump_days)-min(pump_days)<=3 and max(dump_days)-min(dump_days)<=3
    if tight: score+=5
    sess=(-1,"NoClear",0)
    if score>=40:
        peak_info,trough_info=session_stats(sym); sess=peak_info if side=="SHORT" else trough_info
        if sess[1]!="NoClear": score+=10
    score=max(0,min(100,score)); now=datetime.now(TZ)
    turn_date=now+timedelta(days=remain)
    if now_state=="Pump":
        dump_start=turn_date; pump_start=dump_start+timedelta(days=med_dump)
        forecast=f"Now Pump day{days_in}, expect dump in {remain}d start {dump_start.strftime('%m-%d')} {sess[1]} {sess[0]}:00, dump leg {med_dump}d target -{tp_pct:.0f}% to {fmt(tp1)}, then pump start {pump_start.strftime('%m-%d')} leg {med_pump}d target +{med_pump_move:.0f}%"
    else:
        pump_start=turn_date; dump_start=pump_start+timedelta(days=med_pump)
        forecast=f"Now Dump day{days_in}, expect pump in {remain}d start {pump_start.strftime('%m-%d')} {sess[1]} {sess[0]}:00, pump leg {med_pump}d target +{tp_pct:.0f}% to {fmt(tp1)}, then dump start {dump_start.strftime('%m-%d')} leg {med_dump}d target -{med_dump_move:.0f}%"
    concise=f"{side} {sym} {fmt(price)} Score {score} | {trend} {trend_score} 90d {ret90}% | {level_name} {fmt(level)} {level_dist:.1f}% | Checkpoint {fmt(near)} {near_pct:.1f}% FarTP {fmt(tp1)} {tp_pct:.1f}% | Pump {pump_days} med{med_pump}d move{med_pump_move:.0f}% Dump {dump_days} med{med_dump}d move{med_dump_move:.0f}% | {'Tight rhythm' if tight else 'Wide rhythm'} | {forecast}"
    return {"sym":sym,"side":side,"price":price,"tp1":tp1,"tp_pct":tp_pct,"checkpoint":near,"score":score,"concise":concise,"forecast":forecast,"sl":price*1.10 if side=="SHORT" else price*0.90}
def get_mexc():
    try:
        r=requests.get("https://contract.mexc.com/api/v1/contract/ticker",timeout=20).json(); out={}
        for t in r.get("data",[]):
            raw=t.get("symbol","")
            if "_USDT" not in raw: continue
            sym=raw.replace("_USDT","")
            if sym in ["BTC","ETH"] or sym in STABLECOINS or "STOCK" in sym: continue
            try: price=float(t.get("lastPrice",0) or 0); change=float(t.get("riseFallRate",0) or 0)*100
            except: continue
            if price: out[sym]={"price":price,"change":change}
        return out
    except Exception as e: print("MEXC fail",e); return {}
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
        except Exception as e: print("CoinGecko fail",e); break
    return out
def monthly_data(sym):
    m=get_kline(sym,"Month1",12); return (m,m[-2]["low"],m[-2]["high"]) if len(m)>=2 else (m,m[-1]["low"],m[-1]["high"]) if m else ([],0,0)
def tracker_update(key,pct):
    t=load_json(TRACKER_FILE,{"active_wins":0,"active_losses":0,"watch_wins":0,"watch_losses":0,"total_pnl_pct":0.0}); k=key+"_wins" if pct>=0 else key+"_losses"; t[k]=t.get(k,0)+1
    if key=="active": t["total_pnl_pct"]=round(t.get("total_pnl_pct",0)+pct,2)
    save_json(TRACKER_FILE,t); return t
def check_book(book,prices,label,send_close):
    now=datetime.now(TZ); remove=[]; closed=[]
    for sym,sig in list(book.items()):
        if sym not in prices: continue
        cur=prices[sym]["price"]; entry=sig["price"]; side=sig["side"]; cp=sig.get("checkpoint",0)
        if cp and not sig.get("breakeven"):
            fav=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100
            if (cur<=cp if side=="SHORT" else cur>=cp) or fav>=12:
                sig["breakeven"]=True; sig["sl"]=entry*0.99 if side=="SHORT" else entry*1.01; print(label.upper(),"CHECKPOINT",sym)
                if send_close: send_telegram(f"🛡️ <b>{sym} CHECKPOINT HIT</b>\nNow {fmt(cur)} Fav {fav:+.1f}%\nSL breakeven {fmt(sig['sl'])}\nFar TP {fmt(sig['tp1'])} letting run")
        try:
            t=datetime.fromisoformat(str(sig["time"]).replace("Z","+00:00")); days=(now-(t.replace(tzinfo=TZ) if t.tzinfo is None else t)).total_seconds()/86400
        except: days=0
        sl_hit=cur>=sig["sl"] if side=="SHORT" else cur<=sig["sl"]
        if sl_hit and not sig.get("breakeven"):
            sig["sl_count"]=sig.get("sl_count",0)+1
            if sig["sl_count"]<2: continue
        else: sig["sl_count"]=0
        tp_hit=cur<=sig["tp1"] if side=="SHORT" else cur>=sig["tp1"]
        hit="TP" if tp_hit else "SL" if sl_hit else "EXPIRED" if days>=MAX_ACTIVE_DAYS else None
        if hit:
            pct=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100; t=tracker_update(label,pct); print(label.upper(),"CLOSE",sym,hit,round(pct,1)); closed.append((sym,hit,pct))
            if send_close: send_telegram(f"{'✅' if hit=='TP' else '🛑' if hit=='SL' else '⏰'} <b>{sym} {hit} CLOSE ALL</b>\nEntry {fmt(entry)} Now {fmt(cur)} Result {pct:+.1f}%\nActive {t.get('active_wins',0)}W {t.get('active_losses',0)}L Watch {t.get('watch_wins',0)}W {t.get('watch_losses',0)}L")
            remove.append(sym)
    for s in remove: book.pop(s,None)
    return book,closed
def run_once():
    active=load_json(ACTIVE_FILE,{}); watch=load_json(WATCH_FILE,{}); now=datetime.now(TZ); print("Now",now.strftime("%Y-%m-%d %H:%M"),session_name(now.hour))
    prices=get_mexc(); source="MEXC"
    if not prices: prices=get_coingecko_backup(); source="CoinGeckoBackup"
    print("source",source,"coins",len(prices),"active",list(active.keys()),"watch",list(watch.keys()))
    active,closed_active=check_book(active,prices,"active",True); watch,closed_watch=check_book(watch,prices,"watch",False)
    ranked=sorted(prices.items(),key=lambda x:abs(x[1]["change"]),reverse=True)[:SCAN_TOP]; results=[]
    for sym,m in ranked:
        monthly,ml,mh=monthly_data(sym)
        if not ml or not mh: continue
        daily=get_kline(sym,"Day1",365)
        if len(daily)<60: continue
        r=analyze(sym,daily,monthly,ml,mh,m["price"])
        if r and r["score"]>=60: results.append(r)
    results=sorted(results,key=lambda x:x["score"],reverse=True); print("TOP10")
    for r in results[:10]: print(r["concise"])
    # Daily forecast Top5 at 10 EAT scan
    if now.hour==10 and results:
        msg="📅 <b>V900.3 DAILY FORECAST TOP5</b>\n\n"+"\n\n".join([f"{'🟢' if r['side']=='LONG' else '🔴'} <b>{r['side']} {r['sym']} {fmt(r['price'])} Score {r['score']}</b>\n{r['forecast']}\nCheckpoint {fmt(r['checkpoint'])} FarTP {fmt(r['tp1'])} {r['tp_pct']:.1f}%" for r in results[:5]])
        send_telegram(msg)
    for r in results:
        if len(watch)>=MAX_WATCH: break
        if r["sym"] in active or r["sym"] in watch: continue
        watch[r["sym"]]={"sym":r["sym"],"side":r["side"],"price":r["price"],"tp1":r["tp1"],"checkpoint":r["checkpoint"],"sl":r["sl"],"score":r["score"],"concise":r["concise"],"time":now.isoformat(),"sl_count":0,"breakeven":False}; print("WATCH ADD",r["sym"])
    sent=0
    while len(active)<MAX_ACTIVE:
        candidate=next((r for r in results if r["score"]>=70 and r["sym"] not in active),None)
        if not candidate: break
        sym=candidate["sym"]
        if sym in watch: watch.pop(sym,None)
        active[sym]={"sym":sym,"side":candidate["side"],"price":candidate["price"],"tp1":candidate["tp1"],"checkpoint":candidate["checkpoint"],"sl":candidate["sl"],"time":now.isoformat(),"sl_count":0,"breakeven":False}; sent+=1
        send_telegram(f"{'🟢' if candidate['side']=='LONG' else '🔴'} <b>{candidate['side']} {sym} CHOP</b>\nEntry {fmt(candidate['price'])} SL {fmt(candidate['sl'])}\nCheckpoint {fmt(candidate['checkpoint'])} then breakeven\nFar TP {fmt(candidate['tp1'])} {candidate['tp_pct']:.1f}% Sell ALL\n{candidate['forecast']}\n{candidate['concise']}\nActive {len(active)}/5 Watch {len(watch)}")
    save_json(ACTIVE_FILE,active); save_json(WATCH_FILE,watch)
    print("done active",len(active),list(active.keys()),"watch",len(watch),list(watch.keys()),"sent",sent,"closed",closed_active,closed_watch)
if __name__=="__main__": run_once()
