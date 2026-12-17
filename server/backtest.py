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

def replay(data,start,end,capital,qty,spread,slip,commission,swap,stop_distance,hold,model='A',activation=3.0,giveback_fraction=.35):
    times=[[r['time']+k for r in rows] for rows,k in zip(data,STEPS)]
    balance=capital; peak=capital; dd=0; trades=[]; pos=None; diag=[]; mfe=0; mae=0; observed_peak=0
    def windows(t):
        return [rows[max(0,i-5):i] for rows,ts in zip(data,times) for i in [bisect.bisect_right(ts,t)]]
    def close(price,t,reason):
        nonlocal pos,balance
        d,entry,opened,idx=pos
        exit_price=price-d*(spread/2+slip)
        fees=commission+swap*math.ceil(max(0,t-opened)/86400)
        pnl=(exit_price-entry)*d*qty-fees
        balance+=pnl
        trades.append(dict(entry_time=opened,exit_time=t,side=d,entry=entry,exit=exit_price,pnl=pnl,fees=fees,reason=reason,mfe=max(mfe,pnl,0),mae=min(mae,pnl,0),giveback=max(mfe,pnl,0)-pnl,entry_diagnostics=json.dumps(diag),exit_diagnostics=json.dumps([diagnostic(w) for w in windows(t)])))
        pos=None
    for i,r in enumerate(data[0]):
        t=r['time']
        if not start<=t<end: continue
        d,ready=signal(windows(t),t)
        protected=False
        if pos and model!='A':
            side,entry,opened,idx=pos
            w=windows(t)[0]
            fees=commission+swap*math.ceil(max(0,t-opened)/86400)
            current=(r['open']-side*(spread/2+slip)-entry)*side*qty-fees
            if w and w[-1]['time']>=opened and w[-1]['time']+900==t:
                previous=(w[-1]['close']-side*(spread/2+slip)-entry)*side*qty-fees
                observed_peak=max(observed_peak,previous)
            observed_peak=max(observed_peak,current)
            x=diagnostic(w)
            valid=len(w)==5 and w[-1]['time']+900==t and all(b['time']-a['time']==900 for a,b in zip(w,w[1:]))
            weak=valid and x['velocity']*side>0 and x['acceleration']*side<0 and x['momentum_lost']>=50
            active=observed_peak>=activation
            reason=None
            if model=='B' and active and current<=0:reason='break-even warning'
            if model in ('C','E') and active and current<=observed_peak*(1-giveback_fraction):reason='profit retention'
            if model in ('D','E') and weak:reason='calculus deceleration'
            if reason:
                close(r['open'],t,reason);protected=True
        if pos and (d!=pos[0] or i-pos[3]>=hold):
            close(r['open'],t,'bias lost' if d!=pos[0] else 'time limit')
        if not pos and ready and balance>0 and not protected:
            pos=(d,r['open']+d*(spread/2+slip),t,i)
            diag=[diagnostic(w) for w in windows(t)]; mfe=0; mae=0; observed_peak=0
        if pos:
            side,entry,opened,idx=pos
            # Bid/ask approximation: trigger on executable exit price.
            stop=entry-side*stop_distance
            trigger=stop+side*spread/2
            if (side>0 and r['low']<=trigger) or (side<0 and r['high']>=trigger):
                fill=min(r['open'],trigger) if side>0 else max(r['open'],trigger)
                close(fill,t,'stop')
            else:
                fees=commission+swap*math.ceil(max(0,t+900-opened)/86400)
                vals=[(r[x]-side*(spread/2+slip)-entry)*side*qty-fees for x in ('high','low')]
                mfe=max(mfe,*vals);mae=min(mae,*vals)
        equity=balance
        if pos:
            side,entry,opened,idx=pos
            equity+=(r['close']-side*(spread/2+slip)-entry)*side*qty-commission-swap*math.ceil(max(0,t+900-opened)/86400)
        peak=max(peak,equity);dd=max(dd,peak-equity)
        last=r
    if pos: close(last['close'],last['time']+900,'segment end')
    dd=max(dd,peak-balance)
    wins=[x['pnl'] for x in trades if x['pnl']>0]; losses=[x['pnl'] for x in trades if x['pnl']<0]
    return dict(trades=len(trades),net_profit=balance-capital,ending_balance=balance,win_rate=len(wins)/len(trades) if trades else None,profit_factor=sum(wins)/-sum(losses) if losses else None,max_drawdown_usd=dd,mean_mfe=sum(x['mfe'] for x in trades)/len(trades) if trades else None,mean_mae=sum(x['mae'] for x in trades)/len(trades) if trades else None,total_giveback=sum(x['giveback'] for x in trades),profitable_then_lost=sum(x['mfe']>0 and x['pnl']<0 for x in trades)),trades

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
    p.add_argument('--out',default='backtest_adaptive');a=p.parse_args()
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
    finally:mt5.shutdown()
    lo=int(start.timestamp());hi=int(end.timestamp());bounds=[lo,lo+int((hi-lo)*.6),lo+int((hi-lo)*.8),hi]
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    report={'configuration':vars(a),'contract_quantity':qty,'history_counts':[len(x) for x in data],'adaptive':'Experimental bar-open exit models A-E; no guaranteed break-even','limitations':['Experimental entry/exit rules; no tuning performed','Fixed spread and slippage; commission and swap user estimates default zero','OHLC midpoint approximation; no tick sequence, margin or liquidation model','Drawdown sampled at candle closes and exits','Excursions exclude unknown intrabar movement on stop candle; lower bounds on excursion magnitude','Exhaustion projections logged at trade entry/exit only; independent forecast scoring pending'],'segments':{},'models':{},'research_note':'All original periods previously inspected; fresh unseen data required. Thresholds fixed for exploratory comparison.'}
    for model in ('A','B','C','D','E'):
        report['models'][model]={}
        for name,l,h in zip(('development','validation','final_test'),bounds,bounds[1:]):
            subset=[[r for r in rows if r['time']+k<=h] for rows,k in zip(data,STEPS)]
            metrics,trades=replay(subset,l,h,a.capital,qty,a.spread,a.slippage,a.commission,a.swap,a.stop,a.hold,model,a.activation,a.giveback)
            metrics['protective_exits']=sum(x['reason'] in ('break-even warning','profit retention','calculus deceleration') for x in trades)
            result={'start_utc':datetime.fromtimestamp(l,timezone.utc).isoformat(),'end_utc':datetime.fromtimestamp(h,timezone.utc).isoformat(),**metrics}
            report['models'][model][name]=result
            if model=='A':report['segments'][name]=result
            with (out/(model+'_'+name+'_trades.csv')).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['entry_time','exit_time','side','entry','exit','pnl','fees','reason','mfe','mae','giveback','entry_diagnostics','exit_diagnostics']);w.writeheader();w.writerows(trades)
    with (out/'comparison.csv').open('w',newline='') as f:
        fields=['model','segment','trades','net_profit','profit_factor','win_rate','max_drawdown_usd','total_giveback','profitable_then_lost','protective_exits']
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for model,segments in report['models'].items():
            for name,result in segments.items():w.writerow(dict(model=model,segment=name,**result))
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2,allow_nan=False))
if __name__=='__main__':main()
