"""Read-only V1.6 baseline replay. Python 3.12; MetaTrader5 needed only for data."""
import argparse, bisect, csv, json, math, calendar
from datetime import datetime, timezone, timedelta
from pathlib import Path

STEPS=(900,3600,14400)
def signal(windows,t):
    signs=[]; ready=True
    for rows,k in zip(windows,STEPS):
        if len(rows)!=5 or not 0<=t-rows[-1]['time']-k<=k or any(b['time']-a['time']!=k for a,b in zip(rows,rows[1:])):
            return 0,False
        v=[b['close']-a['close'] for a,b in zip(rows,rows[1:])]
        d=(v[-1]>0)-(v[-1]<0)
        signs.append(d)
        ready &= d!=0 and sum(x*d>0 for x in v)>=3 and d*(v[-1]-v[-2])>0
    d=signs[0] if len(set(signs))==1 else 0
    return d,bool(d and ready)

def diagnostic(rows):
    if len(rows)!=5:return {}
    p=[r['close'] for r in rows]
    v=[b-a for a,b in zip(p,p[1:])]
    V=v[-1]; A=V-v[-2]; d=(V>0)-(V<0)
    peak=max([abs(x) for x in v if x*d>0],default=0)
    lost=100*(1-abs(V)/peak) if peak else 0
    stage='Flat' if not d else 'Potential reversal' if V*v[-2]<0 else 'Expansion' if V*A>0 else 'Constant velocity' if A==0 else 'Potential exhaustion' if lost>=90 else 'Approaching exhaustion' if lost>=75 else 'Advanced deceleration' if lost>=50 else 'Early deceleration' if lost>=20 else 'Initial weakening'
    t=-V/A if V*A<0 else None
    return dict(velocity=V,acceleration=A,stage=stage,momentum_lost=lost,turn_bars=t if t is not None and t<=4 else None,turn_price=p[-1]-V*V/(2*A) if t is not None and t<=4 else None)

def features(rows,side):
    if len(rows)<84:return False
    c=[r['close'] for r in rows]
    ma=lambda n:sum(c[-n:])/n
    ema=c[0]
    for p in c[1:]:ema+=(p-ema)/3
    b=rows[-1]; span=b['high']-b['low']
    return span>0 and side*(b['close']-b['open'])>=.25*span and side*(ema-ma(9))>0 and side*(ma(9)-ma(21))>0 and side*(ma(21)-ma(63))>0 and side*(ma(63)-ma(84))>0

def weakening(rows,side,jerk=False):
    if len(rows)<5:return False
    v=[side*(b['close']-a['close']) for a,b in zip(rows,rows[1:])]
    a=[y-x for x,y in zip(v,v[1:])]
    return v[-1]>0 and a[-1]<0 and v[-1]<=.5*max(v) and (not jerk or a[-1]-a[-2]<0)

def replay_recovery(data,fast,start,end,capital,qty,spread,slip,commission,swap,stop_distance,hold,model,activation,giveback):
    from backtest import replay
    if model=='A':return replay(data,start,end,capital,qty,spread,slip,commission,swap,stop_distance,hold)
    times=[[r['time']+k for r in rows] for rows,k in zip(data,STEPS)]
    ft=[[r['time']+k for r in rows] for rows,k in zip(fast,(60,300))]
    def window(rows,ts,t,n):
        i=bisect.bisect_right(ts,t);return rows[max(0,i-n):i]
    def windows(t,n=5):return [window(r,ts,t,n) for r,ts in zip(data,times)]
    def fresh(w,t,k):
        return len(w)>=5 and w[-1]['time']+k==t and all(b['time']-a['time']==k for a,b in zip(w,w[1:]))
    balance=peak=capital;dd=0;pos=None;trades=[];cool=0
    cost=spread/2+slip
    def pnl(price,t):
        side,entry,opened,idx,hi,lo=pos
        return (price-side*cost-entry)*side*qty-commission-swap*math.ceil(max(0,t-opened)/86400)
    def close(price,t,reason):
        nonlocal pos,balance,cool
        side,entry,opened,idx,hi,lo=pos
        p=pnl(price,t);balance+=p
        trades.append(dict(entry_time=opened,exit_time=t,side=side,entry=entry,exit=price-side*cost,pnl=p,reason=reason,mfe=max(hi,p,0),mae=min(lo,p,0),giveback=max(hi,p,0)-p))
        pos=None
        if model in ('I','K'):cool=t+1800
    last=None
    for i,r in enumerate(data[0]):
        t=r['time']
        if not start<=t or t+900>end:continue
        last=r;w=windows(t);d,ready=signal(w,t)
        exited=False
        if pos:
            side=pos[0]
            weak=weakening(w[0],side)
            broken=len(w[0])==5 and (w[0][-1]['close']<min(x['low'] for x in w[0][:-1]) if side>0 else w[0][-1]['close']>max(x['high'] for x in w[0][:-1]))
            reason=None
            if d!=side or i-pos[3]>=hold:reason='baseline exit'
            elif model in ('G','K') and weak and broken:reason='structure confirmed'
            elif model=='H' and weakening(w[0],side,True):reason='jerk confirmed'
            if reason:close(r['open'],t,reason);exited=True
        if not pos and ready and balance>0 and t>=cool and not exited:
            if model not in ('J','K') or features(windows(t,100)[0],d):
                pos=[d,r['open']+d*cost,t,i,0,0]
        if pos:
            # Fine data only used for F/K; other models retain M15 stop resolution.
            bars=fast[0][bisect.bisect_left(ft[0],t+60):bisect.bisect_right(ft[0],t+900)] if model in ('F','K') else [r]
            if model in ('F','K') and (len(bars)!=15 or any(b['time']!=t+60*j for j,b in enumerate(bars))):
                raise RuntimeError('Incomplete M1 coverage during open trade at '+str(t))
            for b in bars:
                u=b['time'];side,entry,opened,idx,hi,lo=pos
                current=pnl(b['open'],u)
                if model in ('F','K'):
                    m5=window(fast[1],ft[1],u,5)
                    # Peak is updated only from observed opens and completed closes.
                    if hi>=activation and current<=hi*(1-giveback) and (model=='F' or (len(m5)==5 and 0<=u-ft[1][bisect.bisect_right(ft[1],u)-1]<300 and weakening(m5,side,True))):
                        close(b['open'],u,'precision protection');break
                trigger=entry-side*stop_distance+side*spread/2
                if (side>0 and b['low']<=trigger) or (side<0 and b['high']>=trigger):
                    close(min(b['open'],trigger) if side>0 else max(b['open'],trigger),u,'stop');break
                p=pnl(b['close'],u+(60 if model in ('F','K') else 900))
                pos[4]=max(hi,current,p);pos[5]=min(lo,current,p)
        equity=balance+(pnl(r['close'],t+900) if pos else 0)
        peak=max(peak,equity);dd=max(dd,peak-equity)
    if pos:close(last['close'],last['time']+900,'segment end')
    dd=max(dd,peak-balance)
    wins=[x['pnl'] for x in trades if x['pnl']>0];loss=[x['pnl'] for x in trades if x['pnl']<0]
    return dict(trades=len(trades),net_profit=balance-capital,win_rate=len(wins)/len(trades) if trades else None,profit_factor=sum(wins)/-sum(loss) if loss else None,max_drawdown_usd=dd,total_giveback=sum(x['giveback'] for x in trades)),trades

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--symbol',default='XAUUSD');p.add_argument('--months',type=int,default=24)
    p.add_argument('--capital',type=float,default=10000);p.add_argument('--lot',type=float,default=.01)
    p.add_argument('--spread',type=float,default=.30);p.add_argument('--slippage',type=float,default=.10)
    p.add_argument('--commission',type=float,default=0,help='USD round trip per position')
    p.add_argument('--swap',type=float,default=0,help='USD estimated cost per started holding day')
    p.add_argument('--stop',type=float,default=10,help='USD/oz stop distance');p.add_argument('--hold',type=int,default=16)
    p.add_argument('--end',default='2026-12-17T03:37:05+00:00',help='Fixed UTC end for original baseline comparison')
    p.add_argument('--activation',type=float,default=3.0)
    p.add_argument('--giveback',type=float,default=.35)
    p.add_argument('--out',default='backtest_recovery');a=p.parse_args()
    if not math.isfinite(a.activation) or a.activation<=0 or not 0<a.giveback<1:p.error('Invalid protection thresholds')
    if a.months<1 or a.hold<1 or any(not math.isfinite(x) or x<=0 for x in (a.capital,a.lot,a.stop)) or any(not math.isfinite(x) or x<0 for x in (a.spread,a.slippage,a.commission,a.swap)):p.error('Invalid configuration')
    import MetaTrader5 as mt5
    if not mt5.initialize():raise RuntimeError(mt5.last_error())
    try:
        if not mt5.symbol_select(a.symbol,True):raise RuntimeError('Symbol unavailable')
        info=mt5.symbol_info(a.symbol);account=mt5.account_info()
        if not info or not account or account.currency!='USD' or info.currency_profit!='USD':raise RuntimeError('USD account and USD profit currency required')
        if not info.volume_min<=a.lot<=info.volume_max or abs(a.lot/info.volume_step-round(a.lot/info.volume_step))>1e-7:raise RuntimeError('Invalid broker lot size')
        end=datetime.fromisoformat(a.end).astimezone(timezone.utc); m=end.year*12+end.month-1-a.months;y,m=divmod(m,12);start=end.replace(year=y,month=m+1,day=min(end.day,calendar.monthrange(y,m+1)[1]))
        data=[]
        for tf,k in zip((mt5.TIMEFRAME_M15,mt5.TIMEFRAME_H1,mt5.TIMEFRAME_H4),STEPS):
            rates=mt5.copy_rates_range(a.symbol,tf,start-timedelta(days=14),end)
            if rates is None or len(rates)<5:raise RuntimeError('Missing history; increase MT5 Max bars in chart')
            rows=[{key:int(r[key]) if key=='time' else float(r[key]) for key in ('time','open','high','low','close')} for r in rates if r['time']+k<=end.timestamp()]
            if not rows or rows[0]['time']>start.timestamp() or rows[-1]['time']+k<end.timestamp()-4*86400:raise RuntimeError('Incomplete requested history; load more MT5 history')
            if any(b['time']<=a['time'] for a,b in zip(rows,rows[1:])) or any(not all(math.isfinite(r[x]) and r[x]>0 for x in ('open','high','low','close')) or r['low']>min(r['open'],r['close']) or r['high']<max(r['open'],r['close']) for r in rows):raise RuntimeError('Invalid OHLC history')
            data.append(rows)
        qty=a.lot*info.trade_contract_size
        if not math.isfinite(qty) or qty<=0:raise RuntimeError('Invalid contract size')
        fast=[]
        for tf,k in ((mt5.TIMEFRAME_M1,60),(mt5.TIMEFRAME_M5,300)):
            rates=mt5.copy_rates_range(a.symbol,tf,start-timedelta(days=14),end)
            if rates is None or len(rates)<5:raise RuntimeError('Missing M1/M5 history; increase Max bars in chart and reload history')
            rows=[{key:int(r[key]) if key=='time' else float(r[key]) for key in ('time','open','high','low','close')} for r in rates if r['time']+k<=end.timestamp()]
            if rows[0]['time']>start.timestamp() or rows[-1]['time']+k<end.timestamp()-4*86400:raise RuntimeError('Incomplete M1/M5 history; load full 24 months')
            fast.append(rows)
    finally:mt5.shutdown()
    lo=int(start.timestamp());hi=int(end.timestamp());bounds=[lo,lo+int((hi-lo)*.6),lo+int((hi-lo)*.8),hi]
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    report={'fast_history_counts':[len(x) for x in fast],'configuration':vars(a),'contract_quantity':qty,'history_counts':[len(x) for x in data],'adaptive':'Recovery A,F-K; exploratory','limitations':['Experimental entry/exit rules; no tuning performed','Fixed spread and slippage; commission and swap user estimates default zero','OHLC midpoint approximation; no tick sequence, margin or liquidation model','Drawdown sampled at candle closes and exits','Excursions exclude unknown intrabar movement on stop candle; lower bounds on excursion magnitude','Exhaustion projections logged at trade entry/exit only; independent forecast scoring pending'],'segments':{},'models':{},'research_note':'All original periods previously inspected; fresh unseen data required. Thresholds fixed for exploratory comparison.'}
    report['limitations']+=['Recovery excursions use observed opens/closes, unlike baseline OHLC excursions; giveback not directly comparable','F/K stops use M1 resolution; other models M15','No same-bar re-entry in recovery models; I/K additionally use 30-minute cooldown','G requires structure break in addition to weakening; H tests jerk exit; J tests candle and MA entry filter','K is experimental, not validated']
    comparisons=[]
    for name,l,h in zip(('development','validation','final_test'),bounds,bounds[1:]):
        subset=[[r for r in rows if r['time']+k<=h] for rows,k in zip(data,STEPS)]
        baseline={}
        for model in ('A','F','G','H','I','J','K'):
            metrics,trades=replay_recovery(subset,fast,l,h,a.capital,qty,a.spread,a.slippage,a.commission,a.swap,a.stop,a.hold,model,a.activation,a.giveback)
            report['models'].setdefault(model,{})[name]=metrics
            fields=['entry_time','exit_time','side','entry','exit','pnl','reason','mfe','mae','giveback']
            with (out/(model+'_'+name+'_trades.csv')).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(trades)
            keyed={(x['entry_time'],x['side']):x for x in trades}
            if model=='A':baseline=keyed;continue
            for key in sorted(baseline.keys()|keyed.keys()):
                b=baseline.get(key);c=keyed.get(key)
                comparisons.append(dict(model=model,segment=name,entry_time=key[0],side=key[1],status='matched' if b and c else 'baseline only' if b else 'candidate only',baseline_pnl=b['pnl'] if b else None,candidate_pnl=c['pnl'] if c else None,delta=(c['pnl'] if c else 0)-(b['pnl'] if b else 0),baseline_exit=b['exit_time'] if b else None,candidate_exit=c['exit_time'] if c else None))
    for filename,rows in [('trade_comparison.csv',comparisons),('comparison.csv',[dict(model=m,segment=n,**v) for m,ss in report['models'].items() for n,v in ss.items()])]:
        fields=list(dict.fromkeys(k for row in rows for k in row))
        with (out/filename).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2,allow_nan=False))
if __name__=='__main__':main()
