import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import agent

HISTORY_TURNS = 6

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Estimate Q&A</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  body{font:15px/1.5 system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px;color:#222}
  h1{font-size:18px;margin:0 0 16px;display:flex;justify-content:space-between;align-items:center}
  .msg{padding:10px 12px;border-radius:8px;margin:10px 0;white-space:pre-wrap}
  .user{background:#eef2ff}
  .bot{background:#f6f6f6}
  details{margin-top:6px;font-size:13px;color:#555}
  pre{white-space:pre-wrap;background:#fff;border:1px solid #ddd;padding:6px;border-radius:4px;margin:4px 0}
  form{display:flex;gap:8px;margin-top:16px}
  textarea{flex:1;font:inherit;padding:8px;border:1px solid #ccc;border-radius:6px;resize:vertical}
  button{font:inherit;padding:8px 14px;border:1px solid #888;border-radius:6px;background:#fff;cursor:pointer}
  button:disabled{opacity:.5}
</style></head><body>
<h1>Ask the estimate <button id="reset" type="button">New chat</button></h1>
<div id="log"></div>
<form id="f"><textarea id="q" rows="2" placeholder="e.g. What is the total cost of the Plumbing trade?"></textarea>
<button id="send">Ask</button></form>
<script>
const log=document.getElementById('log'), q=document.getElementById('q'), send=document.getElementById('send');
let history=[];
function add(cls,text,queries){
  const d=document.createElement('div'); d.className='msg '+cls; d.textContent=text;
  if(queries&&queries.length){
    const det=document.createElement('details'), s=document.createElement('summary');
    s.textContent='Show SQL ('+queries.length+')'; det.appendChild(s);
    queries.forEach(x=>{const p=document.createElement('pre');p.textContent=x;det.appendChild(p);});
    d.appendChild(det);
  }
  log.appendChild(d); d.scrollIntoView({block:'end'}); return d;
}
document.getElementById('reset').onclick=()=>{history=[];log.innerHTML='';q.focus();};
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();document.getElementById('f').requestSubmit();}});
document.getElementById('f').onsubmit=async e=>{
  e.preventDefault(); const text=q.value.trim(); if(!text) return;
  add('user',text); q.value=''; send.disabled=true;
  const wait=add('bot','Thinking…');
  history.push({role:'user',content:text});
  try{
    const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({history})});
    const data=await r.json(); wait.remove();
    if(data.error){add('bot','Error: '+data.error); history.pop();}
    else{add('bot',data.answer,data.queries); history.push({role:'assistant',content:data.answer});}
  }catch(err){wait.remove(); add('bot','Error: '+err); history.pop();}
  send.disabled=false; q.focus();
};
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        if self.path != "/ask":
            return self._send(404, "not found", "text/plain")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            history = body["history"][-HISTORY_TURNS:]
            if history and history[0]["role"] != "user":
                history = history[1:]
            result = agent.ask(history)
            self._send(200, json.dumps(result), "application/json")
        except Exception as e:
            self._send(200, json.dumps({"error": str(e)}), "application/json")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"Open http://localhost:{port}")
    ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), port), Handler).serve_forever()
