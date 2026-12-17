import os,time,json,math
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import MetaTrader5 as mt5
SYMBOL=os.getenv("MT5_SYMBOL","GOLD")
FRAMES={"15":mt5.TIMEFRAME_M15,"60":mt5.TIMEFRAME_H1,"240":mt5.TIMEFRAME_H4}
def snapshot():
 if not mt5.initialize(): raise RuntimeError(str(mt5.last_error()))
 try:
  if not mt5.symbol_select(SYMBOL,True): raise RuntimeError("Set MT5_SYMBOL to broker gold symbol")
  frames={}; history={}
  for key,tf in FRAMES.items():
   rates=mt5.copy_rates_from_pos(SYMBOL,tf,1,300)
   if rates is None or len(rates)<5: raise RuntimeError("Waiting for "+key+" candle history")
   rows=[{"time":int(r["time"]),**{k:float(r[k]) for k in ("open","high","low","close")}} for r in rates]
   if any(not math.isfinite(r["close"]) or r["close"]<=0 for r in rows): raise RuntimeError("Invalid price")
   frames[key]=rows[-5:]; history[key]=rows
  return {"received":int(time.time()),"symbol":SYMBOL,"frames":frames,"history":history}
 finally: mt5.shutdown()
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=="/":
   data=(Path(__file__).resolve().parent.parent/"app/src/main/assets/index.html").read_bytes();status=200;kind="text/html; charset=utf-8"
  elif self.path=="/candles":
   kind="application/json"
   try: data=json.dumps(snapshot()).encode();status=200
   except Exception as e: data=json.dumps({"error":str(e)}).encode();status=503
  else: data=b"Not found";status=404;kind="text/plain"
  self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(data)
HTTPServer(("0.0.0.0",8765),Handler).serve_forever()
