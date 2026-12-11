import ccxt, time, json, os, threading, math, gc
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit
EX=['mexc','binance','bybit','gate','okx','htx','kucoin','bitget']
state={'rows':[],'status':{},'updated':0}; lock=threading.Lock()
def num(x):
 try:
  v=float(x);return v if math.isfinite(v) else 0
 except: return 0
def fetch(job):
 name,kind=job
 try:
  cls=getattr(ccxt,'kucoinfutures' if name=='kucoin' and kind=='swap' else name)
  e=cls({'timeout':12000,'enableRateLimit':True,'options':{'defaultType':kind}})
  e.options['fetchCurrencies']=False
  e.load_markets()
  tick=e.fetch_tickers()
  out={}
  for sym,t in tick.items():
   m=e.markets.get(sym,{})
   if m.get('quote')!='USDT' or m.get('active') is False or not m.get(kind) or (kind=='swap' and not m.get('linear')):continue
   b,a=num(t.get('bid')),num(t.get('ask'))
   if b>0 and a>=b:out[m['base']]={'bid':b,'ask':a,'symbol':sym}
  rates={}
  if kind=='swap' and e.has.get('fetchFundingRates'):
   try:
    for sym,r in e.fetch_funding_rates().items():
     m=e.markets.get(sym,{})
     interval=r.get('interval')
     if m.get('linear') and m.get('quote')=='USDT' and interval=='8h' and r.get('fundingRate') is not None:rates[m['base']]=num(r['fundingRate'])
   except Exception:pass
  return name,kind,out,rates,'OK: '+str(len(out))
 except Exception as ex:return name,kind,{}, {},str(ex)[:160]
def scan():
 global state
 while True:
  results=[]
  for n in EX:
   for k in ['spot','swap']:
    result=fetch((n,k));results.append(result)
    with lock:state['status'][n+' '+k]=result[4]
    print(n,k,result[4],flush=True)
    gc.collect()
  rows=[]; status={}
  for n,k,t,r,s in results:status[n+' '+k]=s
  for n,k,t,r,s in results:
   for n2,k2,t2,r2,s2 in results:
    if n==n2 and k==k2 or (k=='swap' and k2=='spot'):continue
    for coin in t.keys() & t2.keys():
     a,b=t[coin]['ask'],t2[coin]['bid']; gross=(b/a-1)*100
     if gross>0:rows.append(dict(coin=coin,kind='spot-futures' if k!=k2 else k,buy=n+' '+k,sell=n2+' '+k,a=a,b=b,gross=gross))
    if k==k2=='swap' and n!=n2:
     for coin in r.keys() & r2.keys():
      gross=(r2[coin]-r[coin])*100
      if gross>0:rows.append(dict(coin=coin,kind='funding 8h',buy=n+' LONG',sell=n2+' SHORT',a=r[coin]*100,b=r2[coin]*100,gross=gross))
  rows.sort(key=lambda x:x['gross'],reverse=True)
  with lock:state={'rows':rows[:3000],'status':status,'updated':time.time()}
  time.sleep(90)
HTML="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HUMMINGBOT ARBITRAGE PRO</title><style>body{background:#101827;color:#eee;font:15px system-ui;padding:14px;max-width:800px;margin:auto}section,article{background:#202d40;padding:12px;margin:10px 0;border-radius:12px}input,select,button{font:inherit;padding:8px;max-width:100%;box-sizing:border-box}label{display:block;margin:8px 0}strong{color:#65e0a8}small{color:#b9c5d6}</style><h2>HUMMINGBOT ARBITRAGE PRO</h2><small>Публичные котировки · независимый сканер CCXT, не официальный Hummingbot</small><section><label>Общий капитал USDT <input id="cap" type="number" value="1000" min="0"></label><label>Расходы полного цикла, % от номинала одной стороны <input id="fee" type="text" inputmode="decimal" value="0.5" step=".01" min="0"></label><label>Минимальный остаточный спред % <input id="min" type="text" inputmode="decimal" value=".5" step=".01"></label><select id="kind"><option value="">Все режимы</option><option>spot</option><option>swap</option><option>spot-futures</option><option>funding 8h</option></select><label><input id="mexc" type="checkbox" checked> Только маршруты MEXC</label><button id="refresh">Обновить</button></section><p id="stamp"></p><div id="out"></div><details><summary>Состояние источников</summary><pre id="status"></pre></details><details><summary>Виртуальный журнал наблюдений</summary><div id="journal"></div><button id="clear">Очистить</button></details><p>Спред по лучшим bid/ask, не гарантия исполнения. Глубина, переводы, идентичность активов, базис при закрытии и фактические комиссии требуют проверки. Funding только при подтверждённом интервале 8h. Журнал фиксирует наблюдения, не исполненные сделки.</p><script>
const $=s=>document.getElementById(s);let data={rows:[]},journal=[];try{journal=JSON.parse(localStorage.getItem('arbjournal')||'[]')}catch(e){}
function log(){ $('journal').textContent=journal.map(x=>x).join(' | ')}log();$('clear').onclick=()=>{journal=[];localStorage.removeItem('arbjournal');log()};
function render(){let out=$('out');out.replaceChildren();let fee=Math.max(0,Number($('fee').value.replace(',','.'))),cap=Math.max(0,+$('cap').value)/2;let rows=data.rows.filter(x=>(!$('kind').value||x.kind===$('kind').value)&&(!$('mexc').checked||(x.buy+' '+x.sell).includes('mexc'))&&x.gross-fee>=Number($('min').value.replace(',','.')));if(!rows.length)out.textContent='Нет кандидатов по фильтру или данные ещё не получены.';for(let x of rows.slice(0,100)){let el=document.createElement('article'),p=document.createElement('p'),b=document.createElement('button');p.textContent=x.coin+' · '+x.kind+' | '+x.buy+' → '+x.sell+' | '+x.a+' / '+x.b+' | валовой '+x.gross.toFixed(3)+'% | остаток '+(x.gross-fee).toFixed(3)+'% | условно $'+(cap*(x.gross-fee)/100).toFixed(2);b.textContent='В журнал';b.onclick=()=>{journal.unshift(new Date().toLocaleString()+' '+p.textContent);journal=journal.slice(0,100);localStorage.setItem('arbjournal',JSON.stringify(journal));log()};el.append(p,b);out.append(el)}}
async function load(){try{let r=await fetch('/api');if(!r.ok)throw Error(r.status);data=await r.json();$('stamp').textContent=data.updated?'Снимок: '+new Date(data.updated*1000).toLocaleString():'Первое сканирование…';$('status').textContent=JSON.stringify(data.status,null,2);render()}catch(e){$('stamp').textContent='Ошибка обновления: '+e.message}}$('refresh').onclick=load;for(let id of ['cap','fee','min','kind','mexc'])$(id).onchange=render;load();setInterval(load,15000)
</script></html>"""
class H(BaseHTTPRequestHandler):
 def do_HEAD(self):self.respond(False)
 def do_GET(self):self.respond(True)
 def respond(self,body):
  p=urlsplit(self.path).path
  if p=='/':d=HTML.encode();m='text/html; charset=utf-8'
  elif p=='/api':
   with lock:d=json.dumps(state).encode()
   m='application/json'
  elif p=='/health':d=b'ok';m='text/plain'
  elif p=='/favicon.ico':self.send_response(204);self.end_headers();return
  else:self.send_error(404);return
  self.send_response(200);self.send_header('Content-Type',m);self.send_header('Content-Length',str(len(d)));self.send_header('Cache-Control','no-store');self.end_headers()
  if body:self.wfile.write(d)
if __name__=='__main__':
 threading.Thread(target=scan,daemon=True).start()
 ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','10000'))),H).serve_forever()
