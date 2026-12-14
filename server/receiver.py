import os,json,time,hmac,threading,math
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
TOKEN=os.environ["BRIDGE_TOKEN"]
if len(TOKEN)<24: raise RuntimeError("BRIDGE_TOKEN too short")
snapshot=None
lock=threading.Lock()
class Handler(BaseHTTPRequestHandler):
 def reply(self,status,data):
  b=json.dumps(data,allow_nan=False).encode()
  self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(b)
 def do_GET(self):
  if self.path=="/health": return self.reply(200,{"ok":True})
  if self.path!="/candles": return self.reply(404,{"error":"not found"})
  with lock: s=snapshot
  self.reply(200,s) if s else self.reply(503,{"error":"Waiting for MT5"})
 def do_POST(self):
  global snapshot
  if self.path!="/candles": return self.reply(404,{"error":"not found"})
  if not hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+TOKEN): return self.reply(401,{"error":"unauthorized"})
  try:
   n=int(self.headers.get("Content-Length","0"))
   if not 0<n<=16000: raise ValueError()
   d=json.loads(self.rfile.read(n))
   if set(d)!={"15","60","240"}: raise ValueError()
   for rows in d.values():
    if len(rows)!=5: raise ValueError()
    prev=0
    for row in rows:
     t=row["time"];p=row["close"]
     if type(t)!=int or t<=prev or type(p) not in (int,float) or not math.isfinite(p) or p<=0: raise ValueError()
     prev=t
   with lock: snapshot={"received":int(time.time()),"frames":d}
   self.reply(200,{"ok":True})
  except (ValueError,TypeError,KeyError,OverflowError): self.reply(400,{"error":"invalid candles"})
ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler).serve_forever()
