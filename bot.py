# V900.3 SIMPLE TELEGRAM BEST3 FORECAST
# Monthly face + Shape + Liquidity Sweep entry + Volatile coins
import json, os, requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Africa/Nairobi"); UTC=timezone.utc
ACTIVE_FILE="active.json"; WATCH_FILE="watchlist.json"; TRACKER_FILE="tracker.json"
TELEGRAM_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_BOT_CHAT_ID") or os.getenv("CHAT_ID")
MAX_ACTIVE=3; MAX_WATCH=10; MAX_ACTIVE_DAYS=3; SCAN_TOP=200
STABLECOINS={"USDT","USDC","DAI","FDUSD","TUSD","USDE","USDS","USD1","PYUSD","GUSD","FRAX","LUSD","SUSDE","WBTC","CBBTC","EURC","XUSD","AUSD","USDG","USDD"}
DEBUG={"scanned":0,"volatile":0,"face":0,"shape":0,"near":0,"rr":0,"ok":0}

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
        if isinstance(d,dict) and "time" in d:
            return [{"time":d["time"][i],"open":float(d["open"][i]),"high":float(d["high"][i]),"low":float(d["low"][i]),"close":float(d["close"][i])} for i in range(len(d["time"]))]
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

def liquidity_levels(daily,monthly,hourly):
    lv=[]
    if len(daily)>=2: lv += [("PDH",daily[-2]["high"]),("PDL",daily[-2]["low"])]
    if len(daily)>=8:
        wk=daily[-8:-1]; lv += [("PWH",max(c["high"] for c in wk)),("PWL",min(c["low"] for c in wk))]
    if len(monthly)>=2: lv += [("Monthly High",monthly[-2]["high"]),("Monthly Low",monthly[-2]["low"])]
    for c in hourly[-48:]:
        h=datetime.fromtimestamp(c["time"],UTC).astimezone(TZ).hour; s=session_name(h)
        lv.append((s+" High",c["high"])); lv.append((s+" Low",c["low"]))
    pts=swing_points(daily[-60:])
    for typ,name in [("P","Equal Highs"),("T","Equal Lows")]:
        vals=[x[2] for x in pts if x[1]==typ]
        for v in vals:
            if sum(1 for x in vals if abs(x-v)/v<=0.01)>=2: lv.append((name,v))
    return lv

def sweep_check(hourly,levels,side):
    buckets={}
    for c in hourly:
        k=int(c["time"])//14400
        if k not in buckets: buckets[k]={"time":k*14400,"open":c["open"],"high":c["high"],"low":c["low"],"close":c["close"]}
        else:
            b=buckets[k]; b["high"]=max(b["high"],c["high"]); b["low"]=min(b["low"],c["low"]); b["close"]=c["close"]
    h4=[buckets[k] for k in sorted(buckets)]
    if len(h4)<3: return ""
    for idx in [-1,-2,-3]:
        c1,c2=h4[idx-1],h4[idx]
        if side=="LONG" and c2["low"]<c1["low"] and c2["close"]>c1["low"]:
            hit=[n for n,lv in levels if c2["low"]<lv<c2["close"] and ("Low" in n or n in ("PDL","PWL"))]
            return "4H C2 swept C1 low"+(f" + {hit[0]}" if hit else "")+", closed inside"
        if side=="SHORT" and c2["high"]>c1["high"] and c2["close"]<c1["high"]:
            hit=[n for n,lv in levels if c2["close"]<lv<c2["high"] and ("High" in n or n in ("PDH","PWH"))]
            return "4H C2 swept C1 high"+(f" + {hit[0]}" if hit else "")+", closed inside"
    return ""

def analyze(sym,daily,monthly,hourly,price,vol24):
    DEBUG["scanned"]+=1
    face=daily[-35:]
    if len(face)<35: return None
    base=min(c["low"] for c in face); top=max(c["high"] for c in face)
    start=face[0]["close"]; month_ret=(price-start)/start*100
    range_pct=(top-base)/base*100
    from_top=(price-top)/top*100; from_base=(price-base)/base*100
    avg_day=sum((c["high"]-c["low"])/c["close"]*100 for c in daily[-14:])/14
    if range_pct<40 or avg_day<3 or vol24<4: return None
    DEBUG["volatile"]+=1
    pumped = month_ret>=25 and from_base>=40
    dumped = month_ret<=-20 and from_top<=-30
    if not pumped and not dumped: return None
    DEBUG["face"]+=1
    pts=swing_points(face)
    peaks=[x for x in pts if x[1]=="P"]; troughs=[x for x in pts if x[1]=="T"]
    if len(peaks)<2 or len(troughs)<2: return None
    support,resistance=sr_levels(daily,monthly,price)
    levels=liquidity_levels(daily,monthly,hourly)

    if pumped and not dumped:
        A=peaks[-2][2]; C=peaks[-1][2]
        between=[t[2] for t in troughs if peaks[-2][0]<t[0]<peaks[-1][0]]
        if not between: return None
        B=min(between)
        hh=C>A*1.01; hl=troughs[-1][2]>troughs[-2][2]
        lower_high=C<A*0.99; equal_top=abs(C-A)/A<=0.03
        if hh and hl: return None
        if equal_top: shape="M double top"; prediction="Dump if neckline breaks"
        elif lower_high and from_top<=-15: shape="Blow-off top"; prediction="Dump leg to base"
        elif lower_high: shape="Lower-high top"; prediction="Dump if support breaks"
        else: return None
        DEBUG["shape"]+=1
        structure=price<B
        if not structure and price>B*1.15: return None
        DEBUG["near"]+=1
        sweep=sweep_check(hourly,levels,"SHORT")
        chase=structure and price<B*0.92
        confirmed=structure and bool(sweep) and not chase
        cand=[x for x,n in support if x<price*0.85]
        tp1=cand[0] if cand else max(base,price*0.75)
        sl=max(min(C*1.02,price*1.12),price*1.04); risk=abs(sl-price)/price*100; reward=abs(tp1-price)/price*100
        if reward<15 or reward<risk*1.2: return None
        DEBUG["rr"]+=1; DEBUG["ok"]+=1
        checkpoint=(price+tp1)/2
        return {"sym":sym,"side":"SHORT","price":price,"tp1":tp1,"tp_pct":reward,"checkpoint":checkpoint,"sl":sl,"confirmed":confirmed,"trigger":B,"shape":shape,"prediction":prediction,"month_ret":month_ret,
                "forecast":f"Monthly {month_ret:+.0f}% | Vol {vol24:.0f}% | Shape: {shape}\nPrediction: {prediction}\nSweep: {sweep or 'none yet'}{' | Chase, wait retest' if chase else ''}\nTrigger break {fmt(B)} | Invalid above {fmt(C)}",
                "concise":f"{'SIGNAL' if confirmed else 'WATCH'} SHORT {sym} {fmt(price)} | Monthly {month_ret:+.0f}% | {shape} | Sweep:{bool(sweep)} | Trigger {fmt(B)} SL {fmt(sl)} TP {fmt(tp1)}"}

    if dumped and not pumped:
        A=troughs[-2][2]; C=troughs[-1][2]
        between=[p[2] for p in peaks if troughs[-2][0]<p[0]<troughs[-1][0]]
        if not between: return None
        B=max(between)
        lh=peaks[-1][2]<peaks[-2][2]; ll=C<A*0.99
        higher_low=C>A*1.01; equal_bottom=abs(C-A)/A<=0.03
        if lh and ll: return None
        if equal_bottom: shape="W double bottom"; prediction="Pump if neckline breaks"
        elif higher_low and from_base>=25: shape="V bottom"; prediction="Pump leg to top zone"
        elif higher_low: shape="Higher-low bottom"; prediction="Pump if resistance breaks"
        else: return None
        DEBUG["shape"]+=1
        structure=price>B
        if not structure and price<B*0.85: return None
        DEBUG["near"]+=1
        sweep=sweep_check(hourly,levels,"LONG")
        chase=structure and price>B*1.08
        confirmed=structure and bool(sweep) and not chase
        cand=[x for x,n in resistance if x>price*1.15]
        tp1=cand[0] if cand else min(top,price*1.25)
        sl=min(max(C*0.98,price*0.88),price*0.96); risk=abs(price-sl)/price*100; reward=abs(tp1-price)/price*100
        if reward<15 or reward<risk*1.2: return None
        DEBUG["rr"]+=1; DEBUG["ok"]+=1
        checkpoint=(price+tp1)/2
        return {"sym":sym,"side":"LONG","price":price,"tp1":tp1,"tp_pct":reward,"checkpoint":checkpoint,"sl":sl,"confirmed":confirmed,"trigger":B,"shape":shape,"prediction":prediction,"month_ret":month_ret,
                "forecast":f"Monthly {month_ret:+.0f}% | Vol {vol24:.0f}% | Shape: {shape}\nPrediction: {prediction}\nSweep: {sweep or 'none yet'}{' | Chase, wait retest' if chase else ''}\nTrigger break {fmt(B)} | Invalid below {fmt(C)}",
                "concise":f"{'SIGNAL' if confirmed else 'WATCH'} LONG {sym} {fmt(price)} | Monthly {month_ret:+.0f}% | {shape} | Sweep:{bool(sweep)} | Trigger {fmt(B)} SL {fmt(sl)} TP {fmt(tp1)}"}
    return None

def get_mexc():
    try:
        r=requests.get("https://contract.mexc.com/api/v1/contract/ticker",timeout=20).json(); out={}
        for t in r.get("data",[]):
            raw=t.get("symbol","")
            if "_USDT" not in raw: continue
            sym=raw.replace("_USDT","")
            if sym in ["BTC","ETH"] or sym in STABLECOINS or "STOCK" in sym: continue
            try:
                price=float(t.get("lastPrice",0) or 0); change=float(t.get("riseFallRate",0) or 0)*100
                hi=float(t.get("high24Price",0) or 0); lo=float(t.get("lower24Price",0) or t.get("low24Price",0) or 0)
                vol24=(hi-lo)/lo*100 if lo else abs(change)
            except: continue
            if price: out[sym]={"price":price,"change":change,"vol24":vol24}
        return out
    except Exception as e: print("MEXC fail",e); return {}

def tracker_update(key,pct):
    t=load_json(TRACKER_FILE,{"active_wins":0,"active_losses":0,"watch_wins":0,"watch_losses":0,"total_pnl_pct":0.0})
    k=key+"_wins" if pct>=0 else key+"_losses"; t[k]=t.get(k,0)+1
    if key=="active": t["total_pnl_pct"]=round(t.get("total_pnl_pct",0)+pct,2)
    save_json(TRACKER_FILE,t); return t

def check_book(book,prices,label,send_close):
    now=datetime.now(TZ); remove=[]; closed=[]
    for sym,sig in list(book.items()):
        if sym not in prices: continue
        cur=prices[sym]["price"]; entry=sig["price"]; side=sig["side"]; cp=sig.get("checkpoint",0)
        if label=="active" and cp and not sig.get("breakeven"):
            fav=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100
            if (cur<=cp if side=="SHORT" else cur>=cp) or fav>=12:
                sig["breakeven"]=True; sig["sl"]=entry*0.99 if side=="SHORT" else entry*1.01
                if send_close: send_telegram(f"🛡️ <b>{sym} CHECKPOINT</b>\nNow {fmt(cur)} ({fav:+.1f}%)\nSL moved to breakeven\nTP {fmt(sig['tp1'])}")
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
            pct=(entry-cur)/entry*100 if side=="SHORT" else (cur-entry)/entry*100
            tracker_update(label,pct); closed.append((sym,hit,pct))
            if send_close: send_telegram(f"{'✅' if hit=='TP' else '🛑' if hit=='SL' else '⏰'} <b>{sym} {hit}</b>\nEntry {fmt(entry)}\nNow {fmt(cur)}\nResult {pct:+.1f}%")
            remove.append(sym)
    for s in remove: book.pop(s,None)
    return book,closed

def run_once():
    active=load_json(ACTIVE_FILE,{}); watch=load_json(WATCH_FILE,{}); now=datetime.now(TZ)
    print("Now",now.strftime("%Y-%m-%d %H:%M"),session_name(now.hour))
    prices=get_mexc(); print("source MEXC coins",len(prices),"active",list(active.keys()),"watch",list(watch.keys()))
    if not prices: return
    active,closed_active=check_book(active,prices,"active",True)
    watch,closed_watch=check_book(watch,prices,"watch",False)
    ranked=sorted(prices.items(),key=lambda x:x[1]["vol24"]+abs(x[1]["change"]),reverse=True)[:SCAN_TOP]; results=[]
    for sym,m in ranked:
        if m["vol24"]<4: continue
        monthly=get_kline(sym,"Month1",12); daily=get_kline(sym,"Day1",365); hourly=get_kline(sym,"Min60",200)
        if len(daily)<60: continue
        r=analyze(sym,daily,monthly,hourly,m["price"],m["vol24"])
        if r: results.append(r)
    print("DEBUG",DEBUG)
    results=sorted(results,key=lambda x:not x["confirmed"])
    print("TOP10")
    for r in results[:10]: print(r["concise"])
    if now.hour==10 and results:
        msg="📅 <b>V900.3 FORECAST BEST 3</b>\n\n"+"\n\n".join([f"{'🟢' if r['side']=='LONG' else '🔴'} <b>{'SIGNAL' if r['confirmed'] else 'WATCH'} {r['side']} {r['sym']} {fmt(r['price'])}</b>\n{r['forecast']}\nTP {fmt(r['tp1'])} ({r['tp_pct']:.0f}%)" for r in results[:3]])
        send_telegram(msg)
    for r in results:
        if r["confirmed"]: continue
        if len(watch)>=MAX_WATCH: break
        if r["sym"] in active or r["sym"] in watch: continue
        watch[r["sym"]]={"sym":r["sym"],"side":r["side"],"price":r["price"],"tp1":r["tp1"],"checkpoint":r["checkpoint"],"sl":r["sl"],"trigger":r["trigger"],"shape":r["shape"],"time":now.isoformat(),"sl_count":0,"breakeven":False}
        print("WATCH ADD",r["concise"])
    sent=0
    while len(active)<MAX_ACTIVE:
        candidate=next((r for r in results if r["confirmed"] and r["sym"] not in active),None)
        if not candidate: break
        sym=candidate["sym"]; watch.pop(sym,None)
        active[sym]={"sym":sym,"side":candidate["side"],"price":candidate["price"],"tp1":candidate["tp1"],"checkpoint":candidate["checkpoint"],"sl":candidate["sl"],"trigger":candidate["trigger"],"shape":candidate["shape"],"time":now.isoformat(),"sl_count":0,"breakeven":False}; sent+=1
        send_telegram(f"{'🟢' if candidate['side']=='LONG' else '🔴'} <b>{candidate['side']} {sym}</b>\nEntry {fmt(candidate['price'])}\nSL {fmt(candidate['sl'])}\nCheckpoint {fmt(candidate['checkpoint'])}\nTP {fmt(candidate['tp1'])} ({candidate['tp_pct']:.0f}%)\n\n{candidate['forecast']}\nActive {len(active)}/3")
        results=[r for r in results if r["sym"]!=sym]
    save_json(ACTIVE_FILE,active); save_json(WATCH_FILE,watch)
    print("done active",len(active),list(active.keys()),"watch",len(watch),list(watch.keys()),"sent",sent,"closed",closed_active,closed_watch)

if __name__=="__main__": run_once()
