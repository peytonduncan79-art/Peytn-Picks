import os, math, sqlite3
from datetime import datetime, timezone
from pathlib import Path
import requests
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; DATA.mkdir(exist_ok=True)
DB=Path(os.getenv('PEYTNPICKS_DB',DATA/'peytn_picks.db'))
BASES=['https://api.elections.kalshi.com/trade-api/v2','https://external-api.kalshi.com/trade-api/v2']
HEADERS={'User-Agent':'PeytnPicks/5.0','Accept':'application/json'}
app=FastAPI(title='PEYTN PICKS API',version='0.1.0')
app.add_middleware(CORSMiddleware,allow_origins=[
    'http://localhost:3000',
    'https://peytn-picks-web.onrender.com',
],allow_credentials=True,allow_methods=['*'],allow_headers=['*'])

def db():
 c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; return c

def init_db():
 with db() as c:
  c.execute('''CREATE TABLE IF NOT EXISTS kalshi_predictions (id INTEGER PRIMARY KEY AUTOINCREMENT,market_ticker TEXT NOT NULL UNIQUE,market_title TEXT,market_url TEXT,open_ts INTEGER NOT NULL,close_ts INTEGER NOT NULL,yes_direction TEXT,prediction TEXT NOT NULL CHECK(prediction IN ('UP','DOWN','HOLD')),btc_price REAL,strike REAL,ema9 REAL,ema21 REAL,rsi REAL,momentum_pct REAL,bullish_votes INTEGER,bearish_votes INTEGER,explanation TEXT,indicator_details TEXT,recorded_at TEXT NOT NULL,actual_outcome TEXT,grade TEXT NOT NULL DEFAULT 'PENDING',resolved_at TEXT,resolution_note TEXT)''')
  c.execute('CREATE INDEX IF NOT EXISTS idx_kalshi_grade ON kalshi_predictions(grade)')
  c.execute('CREATE INDEX IF NOT EXISTS idx_kalshi_close ON kalshi_predictions(close_ts)')
  c.execute('''CREATE TABLE IF NOT EXISTS paper_trade_plans (market_ticker TEXT PRIMARY KEY, side TEXT NOT NULL, entry_price REAL NOT NULL, target_sell_price REAL NOT NULL, entered_at INTEGER NOT NULL, planned_exit_ts INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN', last_update INTEGER NOT NULL)''')

def req(url,params=None):
 r=requests.get(url,params=params,headers=HEADERS,timeout=12); r.raise_for_status(); return r.json()
def kalshi(path,params=None):
 err=None
 for base in BASES:
  try:return req(base+path,params)
  except Exception as e:err=e
 raise RuntimeError(f'Kalshi public market feed unavailable: {err}')
def num(v):
 try:
  n=float(v); return n if math.isfinite(n) else None
 except (TypeError,ValueError):return None
def epoch(v):
 if isinstance(v,(int,float)):return int(v)
 try:
  d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
  if d.tzinfo is None:d=d.replace(tzinfo=timezone.utc)
  return int(d.timestamp())
 except Exception:return None
def direction(s):
 s=str(s or '').lower(); up=any(w in s for w in ('above','higher','up','increase','greater than')); down=any(w in s for w in ('below','lower','down','decrease','less than'))
 return 'UP' if up and not down else 'DOWN' if down and not up else None

def fetch_market():
 payload=kalshi('/markets',{'series_ticker':'KXBTC15M','status':'open','limit':50,'mve_filter':'exclude'}); now=int(datetime.now(timezone.utc).timestamp()); choices=[]
 for m in payload.get('markets',[]):
  close=epoch(m.get('close_time') or m.get('expiration_time')); op=epoch(m.get('open_time'))
  if close is None:continue
  op=op or close-900
  if op<=now<close:choices.append((close,op,m))
 if not choices:return {'found':False}
 close,op,m=sorted(choices,key=lambda z:z[0])[0]; strike=num(m.get('floor_strike'))
 if strike is None:strike=num(m.get('custom_strike'))
 yes=direction(m.get('yes_sub_title')) or direction(' '.join(str(m.get(k) or '') for k in ('title','subtitle')))
 return {'found':bool(m.get('ticker')),'ticker':m.get('ticker'),'title':m.get('title') or m.get('subtitle'),'open_ts':op,'close_ts':close,'strike':strike,'yes_direction':yes,'yes_bid':num(m.get('yes_bid_dollars')),'yes_ask':num(m.get('yes_ask_dollars')),'no_bid':num(m.get('no_bid_dollars')),'no_ask':num(m.get('no_ask_dollars'))}

def fetch_candles():
 raw=req('https://api.exchange.coinbase.com/products/BTC-USD/candles',{'granularity':900})
 rows=[]
 for item in sorted(raw,key=lambda z:z[0]):
  try:
   ts=int(item[0]); close=float(item[4]); volume=float(item[5])
   if math.isfinite(close) and math.isfinite(volume):
    rows.append({'time':datetime.fromtimestamp(ts,timezone.utc).isoformat(),'close':close,'volume':volume})
  except (TypeError,ValueError,IndexError,OverflowError):continue
 return rows

def ema(values,span):
 alpha=2/(span+1); result=values[0]
 for value in values[1:]:result=alpha*value+(1-alpha)*result
 return result

def analyze(f,m,live):
 closes=[r['close'] for r in f]; volumes=[r['volume'] for r in f]
 ema9=ema(closes,9); ema21=ema(closes,21)
 changes=[closes[i]-closes[i-1] for i in range(1,len(closes))]
 recent=changes[-14:]; gains=[max(v,0) for v in recent]; losses=[max(-v,0) for v in recent]
 avg_gain=sum(gains)/len(gains) if gains else 0.0; avg_loss=sum(losses)/len(losses) if losses else 0.0
 rsi=100.0 if avg_loss==0 and avg_gain>0 else 50.0 if avg_loss==0 else 100-100/(1+avg_gain/avg_loss)
 avg=sum(volumes[-20:])/len(volumes[-20:]) if volumes else 0.0
 price=live if live is not None else closes[-1]; vr=volumes[-1]/avg if avg>0 else 1.0
 momentum=((closes[-1]/closes[-2])-1)*100 if len(closes)>1 else 0.0
 bull=bear=0; readings=[]
 if ema9>ema21:bull+=1; readings.append({'name':'15m EMA trend','status':'Bullish','evidence':'EMA 9 is above EMA 21.'})
 elif ema9<ema21:bear+=1; readings.append({'name':'15m EMA trend','status':'Bearish','evidence':'EMA 9 is below EMA 21.'})
 else:readings.append({'name':'15m EMA trend','status':'Neutral','evidence':'The two EMAs are effectively equal.'})
 if momentum>.10:bull+=1; status='Bullish'
 elif momentum<-.10:bear+=1; status='Bearish'
 else:status='Neutral'
 readings.append({'name':'Latest 15m momentum','status':status,'evidence':f'Latest candle close move: {momentum:+.3f}%.'})
 if 52<=rsi<=68:bull+=1; status='Bullish'
 elif 32<=rsi<=48:bear+=1; status='Bearish'
 else:status='Neutral'
 readings.append({'name':'RSI (14)','status':status,'evidence':f'RSI is {rsi:.1f}.'}); readings.append({'name':'Volume','status':'Elevated' if vr>=1.15 else 'Normal / low','evidence':f'{vr:.2f}x the 20-candle average.'})
 now=int(datetime.now(timezone.utc).timestamp()); left=max(0,m['close_ts']-now) if m.get('found') else 0
 if not m.get('found'):decision='HOLD'; reason='No exact active Kalshi KXBTC15M market was verified.'
 elif m.get('strike') is None:decision='HOLD'; reason='Kalshi numeric strike unavailable; no target is guessed.'
 elif m.get('yes_direction') is None:decision='HOLD'; reason='YES contract wording is ambiguous; the model will not guess.'
 elif left<=45:decision='HOLD'; reason='Fewer than 45 seconds remain; late paper calls are skipped.'
 elif bull>=2 and bear==0:decision='UP'; reason='At least two indicators agree bullishly, with no bearish vote.'
 elif bear>=2 and bull==0:decision='DOWN'; reason='At least two indicators agree bearishly, with no bullish vote.'
 else:decision='HOLD'; reason='Indicators are weak or conflicting; no direction is forced.'
 # Paper-only timing gate: a directional read is not automatically an entry.
 # Require a verified contract, a usable ask quote, a reasonable spread, and
 # a middle portion of the 15-minute window. These thresholds are experimental.
 entry_status='WAIT'; entry_side=None; entry_price=None
 if not m.get('found') or m.get('strike') is None or m.get('yes_direction') not in ('UP','DOWN'):
  entry_status='SKIP'; entry_reason='No fully verified active contract and direction are available.'
 elif left<=90:
  entry_status='SKIP'; entry_reason='Too little time remains; late paper entries are skipped.'
 elif left>780:
  entry_reason='The market is still early. Wait for the entry window to develop.'
 elif decision=='HOLD':
  entry_reason='The model has no confirmed direction. Wait for the indicators to align.'
 else:
  entry_side='YES' if decision==m['yes_direction'] else 'NO'
  entry_price=m.get('yes_ask') if entry_side=='YES' else m.get('no_ask')
  bid=m.get('yes_bid') if entry_side=='YES' else m.get('no_bid')
  if entry_price is None or bid is None or entry_price<=0 or bid<=0:
   entry_reason=f'{entry_side} quote is unavailable. Wait for a valid market quote.'
  elif entry_price-bid>0.10:
   entry_reason=f'{entry_side} bid/ask spread is too wide for this paper-entry rule.'
  else:
   entry_status='ENTRY WINDOW'; entry_reason=f'Directional model agrees with the {entry_side} contract and the quote spread passes the paper filter.'
 # Confidence is a transparent rule-based label, not a probability. It is based
 # only on the number of aligned directional votes and the absence of opposing votes.
 aligned=max(bull,bear); opposing=min(bull,bear)
 confidence_level='HIGH' if aligned>=3 and opposing==0 else 'MODERATE' if aligned>=2 and opposing==0 else 'LOW'
 confidence_basis=f'{aligned} aligned indicator votes and {opposing} opposing votes; heuristic only, not a calibrated probability.'
 # Freeze a paper entry plan once per market so the target cannot move every refresh.
 target_sell_price=None; estimated_hold_seconds=None; paper_exit_status='NO PAPER POSITION'; current_sell_bid=None
 exit_plan_note='No paper entry has been recorded for this market.'
 if m.get('found') and m.get('ticker'):
  with db() as c:
   plan=c.execute('SELECT * FROM paper_trade_plans WHERE market_ticker=?',(m['ticker'],)).fetchone()
   if plan is None and entry_status=='ENTRY WINDOW' and entry_price is not None:
    planned_exit=min(now+180,m['close_ts']-60)
    target=round(min(0.99,entry_price+0.05),2)
    c.execute('INSERT OR IGNORE INTO paper_trade_plans(market_ticker,side,entry_price,target_sell_price,entered_at,planned_exit_ts,status,last_update) VALUES(?,?,?,?,?,?,?,?)',(m['ticker'],entry_side,entry_price,target,now,planned_exit,'OPEN',now))
    plan=c.execute('SELECT * FROM paper_trade_plans WHERE market_ticker=?',(m['ticker'],)).fetchone()
   if plan is not None:
    target_sell_price=plan['target_sell_price']; estimated_hold_seconds=max(0,plan['planned_exit_ts']-now)
    current_sell_bid=m.get('yes_bid') if plan['side']=='YES' else m.get('no_bid')
    paper_exit_status=plan['status']
    if paper_exit_status=='OPEN':
     expected_direction=m.get('yes_direction') if plan['side']=='YES' else ('DOWN' if m.get('yes_direction')=='UP' else 'UP')
     if current_sell_bid is not None and current_sell_bid>=target_sell_price:paper_exit_status='TARGET HIT'
     elif decision!=expected_direction:paper_exit_status='SIGNAL EXIT'
     elif now>=plan['planned_exit_ts']:paper_exit_status='TIME EXIT'
     if paper_exit_status!='OPEN':c.execute('UPDATE paper_trade_plans SET status=?,last_update=? WHERE market_ticker=?',(paper_exit_status,now,m['ticker']))
    entry_label=f'${plan["entry_price"]:.2f}'; target_label=f'${target_sell_price:.2f}'; bid_label=f'${current_sell_bid:.2f}' if current_sell_bid is not None else 'unavailable'
    exit_plan_note=f'Paper entry {plan["side"]} at {entry_label}; fixed target {target_label}. Current sell-side bid: {bid_label}. Close the paper position at target, on signal reversal, or by the planned hold limit—whichever comes first. This is an unvalidated simulation rule.'
 return {'btc_price':price,'ema9':ema9,'ema21':ema21,'rsi':rsi,'momentum_pct':momentum,'volume_ratio':vr,'bullish_votes':bull,'bearish_votes':bear,'decision':decision,'reason':reason,'entry_status':entry_status,'entry_side':entry_side,'entry_price':entry_price,'entry_reason':entry_reason,'confidence_level':confidence_level,'confidence_basis':confidence_basis,'target_sell_price':target_sell_price,'estimated_hold_seconds':estimated_hold_seconds,'paper_exit_status':paper_exit_status,'current_sell_bid':current_sell_bid,'exit_plan_note':exit_plan_note,'readings':readings,'seconds_left':left}

def record(m,r):
 if not m.get('found') or not m.get('ticker'):return
 import json
 with db() as c:c.execute('''INSERT OR IGNORE INTO kalshi_predictions(market_ticker,market_title,market_url,open_ts,close_ts,yes_direction,prediction,btc_price,strike,ema9,ema21,rsi,momentum_pct,bullish_votes,bearish_votes,explanation,indicator_details,recorded_at,grade) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(m['ticker'],m.get('title'),'https://kalshi.com/markets',m['open_ts'],m['close_ts'],m.get('yes_direction'),r['decision'],r['btc_price'],m.get('strike'),r['ema9'],r['ema21'],r['rsi'],r['momentum_pct'],r['bullish_votes'],r['bearish_votes'],r['reason'],json.dumps(r['readings']),datetime.now(timezone.utc).isoformat(),'NO TRADE' if r['decision']=='HOLD' else 'PENDING'))
def grade_pending():
 now=int(datetime.now(timezone.utc).timestamp())
 with db() as c:rows=c.execute("SELECT market_ticker,yes_direction,prediction FROM kalshi_predictions WHERE grade='PENDING' AND close_ts<=? LIMIT 30",(now,)).fetchall()
 for row in rows:
  try:
   payload=kalshi('/markets/'+row['market_ticker']); result=str(payload.get('market',payload).get('result') or '').lower()
   if result not in ('yes','no') or row['yes_direction'] not in ('UP','DOWN'):continue
   actual=row['yes_direction'] if result=='yes' else ('DOWN' if row['yes_direction']=='UP' else 'UP'); grade='WIN' if row['prediction']==actual else 'LOSS'
   with db() as c:c.execute("UPDATE kalshi_predictions SET actual_outcome=?,grade=?,resolved_at=?,resolution_note=? WHERE market_ticker=? AND grade='PENDING'",(actual,grade,datetime.now(timezone.utc).isoformat(),'Explicit YES/NO result from exact Kalshi market endpoint.',row['market_ticker']))
  except Exception:pass

@app.on_event('startup')
def startup():init_db()
@app.get('/health')
def health():return {'ok':True,'service':'PEYTN PICKS API'}
@app.get('/market')
def market():
 try:
  ticker=req('https://api.exchange.coinbase.com/products/BTC-USD/ticker'); live=num(ticker.get('price')); m=fetch_market(); candles=fetch_candles()
  if len(candles)<30:raise RuntimeError('Not enough 15-minute Coinbase candles.')
  result=analyze(candles,m,live); record(m,result); grade_pending(); result.update({k:m.get(k) for k in ('ticker','title','strike','yes_bid','yes_ask','no_bid','no_ask')}); result['candles']=[{'time':r['time'],'close':r['close']} for r in candles[-48:]]; return result
 except Exception as e:return {'error':str(e),'decision':'HOLD','readings':[]}
@app.get('/history')
def history():
 init_db()
 with db() as c:rows=[dict(r) for r in c.execute('SELECT market_ticker,prediction,actual_outcome,grade,recorded_at FROM kalshi_predictions ORDER BY recorded_at DESC LIMIT 100').fetchall()]
 wins=sum(r['grade']=='WIN' for r in rows); losses=sum(r['grade']=='LOSS' for r in rows); pending=sum(r['grade']=='PENDING' for r in rows); no_trade=sum(r['grade']=='NO TRADE' for r in rows); resolved=wins+losses
 return {'wins':wins,'losses':losses,'pending':pending,'no_trade':no_trade,'total':len(rows),'accuracy':wins/resolved*100 if resolved else None,'rows':rows}
