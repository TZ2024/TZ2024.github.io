#!/usr/bin/env python3
import csv, json, datetime, pathlib, requests, xml.etree.ElementTree as ET

OUT_DIR = pathlib.Path('/Users/ting/.openclaw/workspace/investment/site')
CFG_DIR = pathlib.Path('/Users/ting/.openclaw/workspace/investment')
OUT_DIR.mkdir(parents=True, exist_ok=True)

CN = {
    '510300':'1.510300','520660':'1.520660','513910':'1.513910','513120':'1.513120',
    '600519':'1.600519','600938':'1.600938','600900':'1.600900','601088':'1.601088','601398':'1.601398','601939':'1.601939',
    '603259':'1.603259','601919':'1.601919','603228':'1.603228','600276':'1.600276','601899':'1.601899','301165':'0.301165',
    '601816':'1.601816','601985':'1.601985','300502':'0.300502','300308':'0.300308','300394':'0.300394','600886':'1.600886',
    '600584':'1.600584','600601':'1.600601','002463':'0.002463','600036':'1.600036','601857':'1.601857','601888':'1.601888'
}

SECTOR_MAP = {
    '510300':'宽基','520660':'红利','513910':'红利','513120':'医药',
    '600519':'消费','600938':'能源','600900':'公用事业','601088':'能源','601398':'银行','601939':'银行',
    '603259':'医药','601919':'航运','603228':'电子','600276':'医药','601899':'有色','301165':'通信设备',
    '601816':'交通','601985':'公用事业','300502':'光模块','300308':'光模块','300394':'光模块',
    '600886':'公用事业','600584':'半导体','600601':'电子','002463':'PCB','600036':'银行','601857':'能源','601888':'消费',
    'SPY':'宽基','MSFT':'科技','COST':'消费','NVDA':'科技','BRK.B':'综合','GOOG':'科技','GOOGL':'科技','VOO':'宽基','AMZN':'消费科技','TSLA':'汽车科技','ARKK':'成长'
}


def load_holdings():
    rows=[]
    fp=CFG_DIR/'holdings.csv'
    if not fp.exists(): return rows
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            r['market_value']=float(r.get('market_value') or 0)
            rows.append(r)
    return rows




def load_private_accounts():
    rows=[]
    fp=CFG_DIR/'private_accounts.csv'
    if not fp.exists():
        return rows
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            try:
                r['market_value']=float(r.get('market_value') or 0)
                r['pnl']=float(r.get('pnl') or 0)
            except Exception:
                r['market_value']=0.0; r['pnl']=0.0
            rows.append(r)
    return rows


def private_summary(rows):
    mv=sum(r.get('market_value',0) for r in rows)
    pnl=sum(r.get('pnl',0) for r in rows)
    cost=mv-pnl
    return {'value':mv,'pnl':pnl,'cost':cost}

def load_positions():
    pos={}
    fp=CFG_DIR/'positions.csv'
    if not fp.exists(): return pos
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f): pos[(r.get('market',''),r.get('code',''))]=r
    return pos




def load_recommendations():
    rows=[]
    fp=CFG_DIR/'recommendations.csv'
    if not fp.exists(): return rows
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f): rows.append(r)
    return rows


def load_cross_market_mapping(holdings):
    fp = CFG_DIR/'cross_market_mapping.json'
    if not fp.exists():
        return {'version':'', 'items':[]}
    try:
        data = json.loads(fp.read_text(encoding='utf-8'))
    except Exception:
        return {'version':'', 'items':[]}
    items = data.get('items', []) if isinstance(data, dict) else []
    held = {(str(h.get('market','')), str(h.get('code',''))) for h in holdings}
    filtered = [x for x in items if (str(x.get('market','')), str(x.get('code',''))) in held]
    return {
        'version': data.get('version','') if isinstance(data, dict) else '',
        'items': filtered
    }


def collect_reference_codes(cross_market_mapping):
    extra_cn=set()
    extra_us=set()
    extra_other=[]
    items=(cross_market_mapping or {}).get('items', [])
    for item in items:
        lead=item.get('primary_lead_indicator') or {}
        if lead.get('code'):
            mkt=str(lead.get('market',''))
            code=str(lead.get('code'))
            if mkt == 'CN':
                extra_cn.add(code)
            elif mkt == 'US':
                extra_us.add(code)
            else:
                extra_other.append({'market':mkt,'code':code,'name':str(lead.get('name') or code)})
        for ref in item.get('references', []) or []:
            mkt=str(ref.get('ref_market',''))
            code=str(ref.get('ref_code',''))
            if not code:
                continue
            if mkt == 'CN':
                extra_cn.add(code)
            elif mkt == 'US':
                extra_us.add(code)
            else:
                extra_other.append({'market':mkt,'code':code,'name':str(ref.get('ref_name') or code)})
    uniq=[]; seen=set()
    for x in extra_other:
        k=(x['market'], x['code'])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    return extra_cn, extra_us, uniq


def load_trades():
    rows=[]
    fp=CFG_DIR/'trades.csv'
    if not fp.exists():
        return rows
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            try:
                r['qty']=float(r.get('qty') or 0)
                r['price']=float(r.get('price') or 0)
                r['fee']=float(r.get('fee') or 0)
            except Exception:
                pass
            rows.append(r)
    return rows


def trades_summary(trades):
    by={}
    for t in trades:
        k=(t.get('market',''),t.get('code',''))
        side=(t.get('side','').upper())
        qty=float(t.get('qty') or 0)
        price=float(t.get('price') or 0)
        fee=float(t.get('fee') or 0)
        if k not in by:
            by[k]={'qty':0.0,'cost':0.0,'buy_amount':0.0,'sell_amount':0.0}
        if side in ['BUY','B']:
            by[k]['qty'] += qty
            by[k]['cost'] += qty*price + fee
            by[k]['buy_amount'] += qty*price
        elif side in ['SELL','S']:
            by[k]['qty'] -= qty
            by[k]['sell_amount'] += qty*price
    return by


def portfolio_health(allocations, signals, market_summary):
    # based on market-normalized allocations
    by_mkt={'CN':[],'US':[]}
    for a in allocations:
        by_mkt.setdefault(a['market'],[]).append(a)

    top5=[]
    for m in ['CN','US']:
        top=sorted(by_mkt.get(m,[]), key=lambda x:x.get('current_weight_market',0), reverse=True)[:5]
        top5.append({'market':m,'top5_pct':round(sum(x.get('current_weight_market',0) for x in top)*100,2)})

    risk_cnt=sum(1 for s in signals if s.get('level')=='RISK')
    over_cnt=sum(1 for a in allocations if a.get('deviation_pct_market',0)>10)

    # simple health score
    score=100
    score -= min(30, risk_cnt*10)
    score -= min(25, over_cnt*5)
    for t in top5:
        if t['top5_pct']>80: score -= 10
    score=max(0,score)
    return {
        'health_score':score,
        'risk_signals':risk_cnt,
        'overweight_count':over_cnt,
        'top5':top5,
        'market_mix':market_summary,
    }


def discipline_overrides(signals, allocations):
    # if overweight >10%, downgrade BUY_ZONE to WAIT_REBALANCE
    amap={(a['market'],a['code']):a for a in allocations}
    out=[]
    for s in signals:
        a=amap.get((s.get('market'),s.get('code')))
        final_action='执行'
        reason=''
        if a and a.get('deviation_pct_market',0)>10 and s.get('level')=='BUY_ZONE':
            final_action='暂缓'
            reason='仓位超配，先再平衡后再考虑加仓'
        out.append({**s,'final_action':final_action,'reason':reason})
    return out



def cn_tencent_symbol(code):
    c=str(code)
    return ('sh'+c) if c.startswith(('5','6','9')) else ('sz'+c)


def get_cn_fallback_tencent(code):
    try:
        sym=cn_tencent_symbol(code)
        u=f'https://qt.gtimg.cn/q={sym}'
        txt=requests.get(u,timeout=6).text
        # format: v_sh600900="...~name~code~price~...~"
        raw=txt.split('=')[1].strip().strip(';').strip('"')
        arr=raw.split('~')
        name=arr[1] if len(arr)>1 else ''
        px=float(arr[3]) if len(arr)>3 and arr[3] not in ('', '0.000') else 0.0
        chg=float(arr[32]) if len(arr)>32 and arr[32] else None
        return {'market':'CN','code':code,'name':name,'price':(px if px>0 else None),'chg':chg,'ts':0,'source':'tencent'}
    except Exception:
        return {'market':'CN','code':code,'name':'','price':None,'chg':None,'ts':0,'source':'none'}

def get_cn(extra_codes=None):
    rows=[]
    codes=list(CN.keys())
    for code in (extra_codes or []):
        c=str(code)
        if c not in CN and c.isdigit() and len(c)==6:
            codes.append(c)
    seen=[]
    for code in codes:
        if code in seen:
            continue
        seen.append(code)
        secid = CN.get(code) or (('1.'+code) if str(code).startswith(('5','6','9')) else ('0.'+code))
        item=None
        try:
            url=f'https://push2.eastmoney.com/api/qt/stock/get?secid={secid}&fields=f57,f58,f43,f169,f170,f124'
            d=requests.get(url,timeout=8).json().get('data',{})
            px=round((d.get('f43') or 0)/100,3)
            item={'market':'CN','code':code,'name':d.get('f58',''),'price':(px if px>0 else None),'chg':round((d.get('f170') or 0)/100,2),'ts':d.get('f124',0),'source':'eastmoney'}
        except Exception:
            item={'market':'CN','code':code,'name':'','price':None,'chg':None,'ts':0,'source':'eastmoney_err'}
        if not item.get('price'):
            fb=get_cn_fallback_tencent(code)
            # keep eastmoney name if fallback missing
            if fb.get('price'):
                item=fb
            elif not item.get('name') and fb.get('name'):
                item['name']=fb.get('name')
        rows.append(item)
    return rows


def stooq_symbol(code):
    # BRK.B -> brk-b.us
    return code.lower().replace('.', '-') + '.us'


def get_us_fallback_yahoo(code):
    try:
        u=f'https://query1.finance.yahoo.com/v8/finance/chart/{code}'
        r=requests.get(u,timeout=12,headers={'User-Agent':'Mozilla/5.0'},params={'range':'5d','interval':'1d'})
        j=r.json().get('chart', {}).get('result', [])[0]
        meta=j.get('meta', {}) if j else {}
        closes=((j.get('indicators', {}) or {}).get('quote', [{}])[0] or {}).get('close', []) if j else []
        closes=[x for x in closes if x is not None]
        price=meta.get('regularMarketPrice')
        prev=meta.get('chartPreviousClose')
        if price is None and closes:
            price=closes[-1]
        if prev is None and len(closes) >= 2:
            prev=closes[-2]
        chg = ((float(price)-float(prev))/float(prev)*100.0) if (price is not None and prev not in (None,0)) else None
        ts=meta.get('regularMarketTime')
        date=''
        if ts:
            try:
                date=datetime.datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
            except Exception:
                date=''
        return {'market':'US','code':code,'name':meta.get('symbol',code),'price':price,'chg':(round(chg,2) if chg is not None else None),'date':date,'time':'','source':'yahoo'}
    except Exception:
        return {'market':'US','code':code,'name':code,'price':None,'chg':None,'date':'','time':'','source':'yahoo_err'}


def get_us(holdings, extra_codes=None):
    base=['SPY','MSFT','COST','NVDA','BRK.B']
    from_hold=[h['code'] for h in holdings if h.get('market')=='US']
    symbols=sorted(set(base+from_hold+list(extra_codes or [])))
    rows=[]
    for code in symbols:
        item=None
        try:
            u=f'https://stooq.com/q/l/?s={stooq_symbol(code)}&f=sd2t2ohlcv&h&e=csv'
            txt=requests.get(u,timeout=10).text.strip()
            if txt and 'Exceeded the daily hits limit' not in txt and len(txt.splitlines())>1:
                arr=txt.splitlines()[1].split(',')
                price = None
                try:
                    price = float(arr[6])
                except Exception:
                    price = None
                item={'market':'US','code':code,'name':code,'price':price,'chg':None,'date':arr[1],'time':arr[2],'source':'stooq'}
        except Exception:
            item=None
        if not item or item.get('price') is None:
            item=get_us_fallback_yahoo(code)
        rows.append(item)
    return rows


REF_SYMBOLS = {
    ('CMDTY','WTI'): 'CL=F',
    ('CMDTY','BRENT'): 'BZ=F',
    ('CMDTY','GOLD'): 'GC=F',
    ('CMDTY','COPPER'): 'HG=F',
    ('INDEX','DXY'): 'DX-Y.NYB',
    ('INDEX','VIX'): '^VIX',
    ('INDEX','US10Y'): '^TNX',
    ('FX','USDCNY'): 'CNY=X',
    ('FX','USDCNH'): 'CNH=X',
}


def get_ref_quote_yahoo(market, code, name=''):
    symbol = REF_SYMBOLS.get((market, code))
    if not symbol:
        return {'market':market,'code':code,'name':name or code,'price':None,'chg':None,'date':'','time':'','source':'unsupported'}
    try:
        u=f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}'
        r=requests.get(u,timeout=12,headers={'User-Agent':'Mozilla/5.0'},params={'range':'5d','interval':'1d'})
        j=r.json().get('chart', {}).get('result', [])[0]
        meta=j.get('meta', {}) if j else {}
        closes=((j.get('indicators', {}) or {}).get('quote', [{}])[0] or {}).get('close', []) if j else []
        closes=[x for x in closes if x is not None]
        price=meta.get('regularMarketPrice')
        prev=meta.get('chartPreviousClose')
        if price is None and closes:
            price=closes[-1]
        if prev is None and len(closes) >= 2:
            prev=closes[-2]
        chg = ((float(price)-float(prev))/float(prev)*100.0) if (price is not None and prev not in (None,0)) else None
        ts=meta.get('regularMarketTime')
        date=''
        if ts:
            try:
                date=datetime.datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
            except Exception:
                date=''
        return {'market':market,'code':code,'name':name or code,'price':price,'chg':(round(chg,2) if chg is not None else None),'date':date,'time':'','source':'yahoo'}
    except Exception:
        return {'market':market,'code':code,'name':name or code,'price':None,'chg':None,'date':'','time':'','source':'yahoo_err'}


def get_reference_quotes(extra_other):
    rows=[]
    for x in extra_other or []:
        rows.append(get_ref_quote_yahoo(x.get('market',''), x.get('code',''), x.get('name','')))
    return rows


def parse_zone(text):
    try:
        lo,hi=text.split('-'); return float(lo),float(hi)
    except Exception:
        return None,None




def mark_to_market_holdings(holdings, quotes):
    # account-value priority: keep provided market_value, only fill missing with quote*shares
    qmap={(q.get('market'), q.get('code')): float(q.get('price') or 0) for q in quotes}
    out=[]
    for h in holdings:
        x=dict(h)
        qty=float(x.get('shares') or 0)
        mv=float(x.get('market_value') or 0)
        if mv<=0 and qty>0:
            px=float(qmap.get((x.get('market',''),x.get('code','')),0) or 0)
            if px>0:
                x['market_value']=qty*px
        out.append(x)
    return out

def build_allocations(quotes, positions, holdings):
    qmap={(q.get('market'),q.get('code')):q for q in quotes}
    mv_by_key={}
    mv_by_mkt={'CN':0.0,'US':0.0}
    for h in holdings:
        k=(h.get('market',''),h.get('code',''))
        mv=float(h.get('market_value') or 0)
        mv_by_key[k]=mv_by_key.get(k,0.0)+mv
        mv_by_mkt[h.get('market','')]=mv_by_mkt.get(h.get('market',''),0.0)+mv

    # target by market normalized from positions target_weight
    target_by_mkt={'CN':0.0,'US':0.0}
    for (m,_),p in positions.items():
        target_by_mkt[m]=target_by_mkt.get(m,0.0)+float(p.get('target_weight') or 0)

    keys=set(list(positions.keys())+list(mv_by_key.keys()))
    rows=[]
    for (m,c) in keys:
        p=positions.get((m,c),{})
        t_raw=float(p.get('target_weight') or 0)
        t_mkt = (t_raw/target_by_mkt[m]) if target_by_mkt.get(m,0)>0 else 0.0
        cur = (mv_by_key.get((m,c),0.0)/mv_by_mkt[m]) if mv_by_mkt.get(m,0)>0 else 0.0
        rows.append({
            'market':m,'code':c,'name':p.get('name') or qmap.get((m,c),{}).get('name',''),
            'target_weight_market':t_mkt,'current_weight_market':cur,
            'deviation_pct_market':(cur-t_mkt)*100,
            'market_value':mv_by_key.get((m,c),0.0)
        })
    rows.sort(key=lambda x: (x['market'], -abs(x['deviation_pct_market'])))
    return rows, mv_by_mkt


def build_signals(quotes,positions):
    signals=[]
    for q in quotes:
        p=positions.get((q.get('market',''),q.get('code','')))
        if not p or q.get('price') is None: continue
        lo,hi=parse_zone(p.get('target_price_zone',''))
        px=float(q['price'])
        nums=''.join(ch if (ch.isdigit() or ch=='.') else ' ' for ch in (p.get('stop_rule',''))).split()
        stop=float(nums[0]) if nums else None
        level,msg='HOLD','观察中'
        if lo and hi:
            if px<lo: level,msg='BUY_ZONE',f'低于买点区间，考虑分批吸纳（{lo}-{hi}）'
            elif lo<=px<=hi: level,msg='BUY_ZONE',f'在计划买点区间内（{lo}-{hi}）'
            elif px>hi*1.08: level,msg='TAKE_PROFIT','偏离买点区间较大，可分批止盈/再平衡'
        if stop and px<=stop: level,msg='RISK',f'触及风控线 {stop}，优先控制回撤'
        signals.append({'market':q.get('market'),'code':q.get('code'),'name':q.get('name'),'price':px,'level':level,'message':msg})
    order={'RISK':0,'BUY_ZONE':1,'TAKE_PROFIT':2,'HOLD':3}
    return sorted(signals,key=lambda x: order.get(x['level'],9))


def build_recommendations(signals, divergence_signals=None):
    cards=[]
    divergence_signals = divergence_signals or []
    risk=[s for s in signals if s['level']=='RISK'][:3]
    buy=[s for s in signals if s['level']=='BUY_ZONE'][:3]
    tp=[s for s in signals if s['level']=='TAKE_PROFIT'][:3]
    bull=[x for x in divergence_signals if x.get('direction')=='Bullish Divergence' and x.get('confidence')=='high'][:3]
    bear=[x for x in divergence_signals if x.get('direction')=='Bearish Divergence' and x.get('confidence')=='high'][:3]
    if risk: cards.append({'title':'风险优先处理','body':'；'.join([f"{x['code']} {x['name']}: {x['message']}" for x in risk]),'priority':'高'})
    if bull: cards.append({'title':'Bullish Divergence / 看涨背离','body':'；'.join([f"{x['code']} {x['name']}: {x.get('summary','') or x.get('message','')}" for x in bull]),'priority':'高'})
    if buy: cards.append({'title':'买点候选','body':'；'.join([f"{x['code']} {x['name']}: {x['message']}" for x in buy]),'priority':'中'})
    if bear: cards.append({'title':'Bearish Divergence / 看跌背离','body':'；'.join([f"{x['code']} {x['name']}: {x.get('summary','') or x.get('message','')}" for x in bear]),'priority':'中'})
    if tp: cards.append({'title':'止盈/再平衡候选','body':'；'.join([f"{x['code']} {x['name']}: {x['message']}" for x in tp]),'priority':'中'})
    if not cards: cards.append({'title':'今日建议','body':'无强触发信号，维持观察与仓位纪律。','priority':'低'})
    return cards


def fetch_news(query,lang='zh-CN',max_items=4):
    url=f'https://news.google.com/rss/search?q={query}&hl={lang}&gl=CN&ceid=CN:{lang.split("-")[0].upper()}'
    items=[]
    try:
        root=ET.fromstring(requests.get(url,timeout=10).text)
        for it in root.findall('./channel/item')[:max_items]:
            items.append({'title':it.findtext('title',''),'link':it.findtext('link',''),'pubDate':it.findtext('pubDate','')})
    except Exception:
        pass
    return items


def sentiment_score(news_groups):
    pos_words=['上调','增持','看好','突破','新高','增长','改善','利好','回购','超预期']
    neg_words=['下调','减持','风险','下滑','裁员','诉讼','亏损','利空','回撤','违约']
    scores={}
    for theme,items in news_groups.items():
        s=50
        for it in items:
            t=(it.get('title') or '')
            s += sum(w in t for w in pos_words)*6
            s -= sum(w in t for w in neg_words)*6
        scores[theme]=max(0,min(100,s))
    return scores


def risk_radar(allocations):
    # computed inside each market and take max
    by={'CN':[],'US':[]}
    for a in allocations: by.setdefault(a['market'],[]).append(a)
    def one(rows):
        single=max([r['current_weight_market'] for r in rows], default=0)
        sec={}
        for r in rows:
            sec_name=SECTOR_MAP.get(r['code'],'其他')
            sec[sec_name]=sec.get(sec_name,0)+r['current_weight_market']
        top_sec=max(sec.values()) if sec else 0
        return single, top_sec
    s_cn, sec_cn = one(by.get('CN',[])); s_us, sec_us = one(by.get('US',[]))
    single=max(s_cn,s_us); sector=max(sec_cn,sec_us)
    return {
        'single_name':'单票超配风险','single':min(100,round(single*100*2,1)),
        'sector_name':'行业集中度风险','sector':min(100,round(sector*100*2,1)),
        'drawdown_name':'回撤预警风险','drawdown':35.0,
        'note':'风险按中美市场分别计算后取较高值。'
    }


def market_summary(holdings, fx_info, pm_value=0.0):
    nav_rate=float((fx_info or {}).get('nav_rate') or 7.2)
    spot_rate=float((fx_info or {}).get('spot_rate') or nav_rate)
    cn=sum(h['market_value'] for h in holdings if h.get('market')=='CN')
    us=sum(h['market_value'] for h in holdings if h.get('market')=='US')
    us_cny=us*nav_rate
    total_cny=cn+pm_value+us_cny
    return {'CN_value':cn,'PM_value':pm_value,'US_value':us,'US_value_cny':us_cny,'total_cny':total_cny,'USDCNY':spot_rate,'CN_pct':((cn+pm_value)/total_cny*100 if total_cny else 0),'US_pct':(us_cny/total_cny*100 if total_cny else 0), 'fx':fx_info}





def get_fx_info():
    # DISPLAY_ONLY fx for cross-currency display conversion; not used in risk calculations
    spot=None
    for u in [
        'https://api.exchangerate.host/latest?base=USD&symbols=CNY',
        'https://open.er-api.com/v6/latest/USD'
    ]:
        try:
            j=requests.get(u,timeout=8).json()
            if 'rates' in j and j['rates'].get('CNY'):
                spot=float(j['rates']['CNY'])
                break
        except Exception:
            pass
    if spot is None:
        spot=7.20
    nav=float(round(spot,2))
    return {
        'pair':'USD/CNY',
        'spot_rate':float(spot),
        'nav_rate':nav,
        'nav_rate_date':datetime.datetime.now().strftime('%Y-%m-%d'),
        'mode':'DISPLAY_ONLY',
        'note':{
            'en':'FX is used for display conversion only.',
            'zh':'汇率仅用于展示换算，不参与风险计算。'
        }
    }


def build_execute_list(signals, allocations, thresholds=None):
    items=[]
    thresholds = thresholds or []
    tmap={(t.get("market"),t.get("code")):t for t in thresholds if t.get("metric")=="Single"}
    # risk and rebalance first
    risk=[s for s in signals if s['level']=='RISK'][:5]
    for r in risk:
        items.append({'priority':'P1','action':'减仓/风控','market':r['market'],'code':r['code'],'name':r['name'],'note':r['message'],'done_when':'风险信号消失并回到非RED'})

    # largest over/under weights by market
    by_mkt={'CN':[],'US':[]}
    for a in allocations: by_mkt.setdefault(a['market'],[]).append(a)
    for m in ['CN','US']:
        over=sorted(by_mkt.get(m,[]), key=lambda x:x['deviation_pct_market'], reverse=True)[:3]
        under=sorted(by_mkt.get(m,[]), key=lambda x:x['deviation_pct_market'])[:3]
        for x in over:
            if x['deviation_pct_market']>5:
                t=tmap.get((m,x['code']),{}); note=f"偏离 +{x['deviation_pct_market']:.1f}%" + (f"，建议先卖 {t.get('needed_sell_shares',0):.0f} 股" if t.get('needed_sell_shares') else ''); items.append({'priority':'P1','action':'降超配','market':m,'code':x['code'],'name':x['name'],'note':note,'done_when':'偏离<=+30%（第一阶段）'})
        for x in under:
            if x['deviation_pct_market']<-5:
                items.append({'priority':'P2','action':'补低配','market':m,'code':x['code'],'name':x['name'],'note':f"偏离 {x['deviation_pct_market']:.1f}%",'done_when':'进入目标区间下沿以上'})

    # buy-zone ideas
    for s in [x for x in signals if x['level']=='BUY_ZONE'][:5]:
        items.append({'priority':'P2','action':'候选买入','market':s['market'],'code':s['code'],'name':s['name'],'note':s['message']})

    # dedup keep order
    seen=set(); out=[]
    for it in items:
        k=(it['action'],it['market'],it['code'])
        if k in seen: continue
        seen.add(k); out.append(it)
    pr={'P1':0,'P2':1,'P3':2}
    out.sort(key=lambda x: pr.get(x['priority'],9))
    return out[:20]



def build_policy_board(news):
    # A-share policy-driven mapping
    themes = [
        {'name':'央企红利/高股息','horizon':'中长','keys':['央企','红利','分红','国企'],'etf':[('520660','港股通央企红利ETF'),('513910','港股央企红利ETF')],'stocks':[('600900','长江电力'),('601088','中国神华'),('601398','工商银行'),('601939','建设银行')]},
        {'name':'科技算力/数字经济','horizon':'中','keys':['算力','AI','半导体','数据中心','信创'],'etf':[('510300','沪深300ETF')],'stocks':[('002463','沪电股份'),('600584','长电科技'),('300502','新易盛'),('300308','中际旭创'),('300394','天孚通信')]},
        {'name':'创新药/医疗','horizon':'中长','keys':['创新药','医药','医疗','集采'],'etf':[('513120','港股创新药ETF')],'stocks':[('600276','恒瑞医药'),('603259','药明康德')]},
        {'name':'能源资源安全','horizon':'中长','keys':['原油','煤炭','电力','黄金','资源'],'etf':[('510300','沪深300ETF')],'stocks':[('600938','中国海油'),('601088','中国神华'),('601899','紫金矿业'),('601985','中国核电'),('600028','中国石化'),('601006','大秦铁路')]},
        {'name':'消费与内需','horizon':'中长','keys':['消费','补贴','内需','免税'],'etf':[('510300','沪深300ETF')],'stocks':[('600519','贵州茅台'),('601888','中国中免'),('000858','五粮液'),('600309','万华化学')]},
    ]
    all_titles=[]
    for grp in news.values():
        for it in grp:
            all_titles.append((it.get('title') or '').lower())

    board=[]
    for t in themes:
        score=40
        hit=[]
        for k in t['keys']:
            cnt=sum(k.lower() in title for title in all_titles)
            if cnt:
                score += cnt*8
                hit.append(k)
        score=max(0,min(100,score))
        stance='中性'
        if score>=70: stance='偏多'
        elif score<=35: stance='偏谨慎'
        board.append({
            'theme':t['name'],
            'score':score,
            'stance':stance,
            'horizon':t.get('horizon','中'),
            'horizon':t.get('horizon','中'),
            'keywords':'/'.join(hit) if hit else '无明显触发',
            'etf':'、'.join([f"{c} {n}" for c,n in t['etf']]),
            'stocks':'、'.join([f"{c} {n}" for c,n in t['stocks']])
        })
    board.sort(key=lambda x:x['score'], reverse=True)
    return board


def build_us_policy_board(news):
    themes = [
        {'name':'AI算力与半导体','horizon':'中','keys':['ai','nvidia','semiconductor','datacenter'],'etf':[('QQQ','Invesco QQQ'),('SOXX','iShares Semiconductor ETF')],'stocks':[('NVDA','NVIDIA'),('AVGO','Broadcom'),('AMD','AMD')]},
        {'name':'美股核心指数/大盘','horizon':'长','keys':['s&p','fed','rates','inflation'],'etf':[('SPY','SPDR S&P 500 ETF'),('VOO','Vanguard S&P 500 ETF')],'stocks':[('BRK.B','Berkshire Hathaway B')]},
        {'name':'云与平台科技','horizon':'中长','keys':['cloud','microsoft','meta','google'],'etf':[('QQQ','Invesco QQQ')],'stocks':[('MSFT','Microsoft'),('META','Meta Platforms'),('GOOG','Alphabet C')]},
        {'name':'防守与红利成长','horizon':'长','keys':['recession','defensive','healthcare','dividend'],'etf':[('VIG','Vanguard Dividend Appreciation'),('XLU','Utilities Select Sector SPDR')],'stocks':[('JNJ','Johnson & Johnson'),('PG','Procter & Gamble')]},
        {'name':'消费与可选','horizon':'中','keys':['consumer','retail','amazon','tesla'],'etf':[('XLY','Consumer Discretionary Select')],'stocks':[('AMZN','Amazon'),('COST','Costco'),('TSLA','Tesla')]},
    ]
    all_titles=[]
    for grp in news.values():
        for it in grp:
            all_titles.append((it.get('title') or '').lower())

    board=[]
    for t in themes:
        score=40
        hit=[]
        for k in t['keys']:
            cnt=sum(k in title for title in all_titles)
            if cnt:
                score += cnt*7
                hit.append(k)
        score=max(0,min(100,score))
        stance='中性'
        if score>=70: stance='偏多'
        elif score<=35: stance='偏谨慎'
        board.append({
            'theme':t['name'],
            'score':score,
            'stance':stance,
            'horizon':t.get('horizon','中'),
            'horizon':t.get('horizon','中'),
            'keywords':'/'.join(hit) if hit else '无明显触发',
            'etf':'、'.join([f"{c} {n}" for c,n in t['etf']]),
            'stocks':'、'.join([f"{c} {n}" for c,n in t['stocks']])
        })
    board.sort(key=lambda x:x['score'], reverse=True)
    return board

def us_freshness(us_rows):
    # stooq is EOD source; on weekends/holidays last close remains previous session
    from datetime import datetime
    now=datetime.now()
    latest=''
    for r in us_rows:
        d=(r.get('date') or '').strip()
        if d and (latest=='' or d>latest):
            latest=d
    weekday=now.weekday()  # Mon=0
    if weekday>=5:
        note='美股休市时段（周末），时间停留在上个交易日收盘属正常。'
    else:
        note='数据源为日线收盘价（EOD），盘中不会逐秒更新。'
    return {'latest_us_date':latest,'note':note}



def event_calendar():
    # lightweight rolling calendar templates (can be replaced with API later)
    today=datetime.datetime.now().date()
    items=[
        {'date':str(today),'market':'CN','type':'政策','event':'国常会/监管口径跟踪窗口','importance':'高'},
        {'date':str(today + datetime.timedelta(days=1)),'market':'US','type':'宏观','event':'美联储官员讲话与利率预期跟踪','importance':'中'},
        {'date':str(today + datetime.timedelta(days=2)),'market':'US','type':'数据','event':'通胀/就业相关数据窗口','importance':'高'},
        {'date':str(today + datetime.timedelta(days=3)),'market':'CN','type':'产业','event':'行业政策与央企分红预期跟踪','importance':'中'},
        {'date':str(today + datetime.timedelta(days=4)),'market':'US','type':'财报','event':'科技龙头财报窗口（关注指引）','importance':'高'},
    ]
    return items


def scenario_playbook():
    return [
        {'scenario':'组合回撤 3%','action':'暂停追涨，新增仓位仅在买点区间内执行；检查是否出现纪律冲突。'},
        {'scenario':'组合回撤 5%','action':'启动防守：减高波动卫星仓 20%-30%，优先保留核心ETF/现金流资产。'},
        {'scenario':'组合回撤 8%','action':'进入风险模式：进一步降杠杆与集中度，冻结新开仓，执行硬止损清单。'},
    ]


def stock_scoring(quotes, news, recommendations_pool, holdings):
    # 100-point model: trend(30)+news(25)+risk(25)+income(20)
    pos_words=['上调','增持','突破','利好','超预期','回购']
    neg_words=['下调','减持','诉讼','亏损','利空','回撤']
    all_titles=' '.join([(it.get('title') or '') for g in news.values() for it in g]).lower()

    # A层：全市场宽筛（在当前可抓取范围内扩展）
    universe=[
        # CN
        ('CN','510300','沪深300ETF'),('CN','520660','港股通央企红利ETF'),('CN','513910','港股央企红利ETF'),('CN','513120','港股创新药ETF'),
        ('CN','600900','长江电力'),('CN','601088','中国神华'),('CN','600938','中国海油'),('CN','601398','工商银行'),('CN','601939','建设银行'),('CN','600036','招商银行'),
        ('CN','600519','贵州茅台'),('CN','600309','万华化学'),('CN','000858','五粮液'),('CN','600028','中国石化'),('CN','601006','大秦铁路'),
        ('CN','601899','紫金矿业'),('CN','600276','恒瑞医药'),('CN','603259','药明康德'),('CN','601919','中远海控'),('CN','601985','中国核电'),('CN','600886','国投电力'),
        ('CN','300308','中际旭创'),('CN','300502','新易盛'),('CN','300394','天孚通信'),('CN','002463','沪电股份'),('CN','600584','长电科技'),
        # US
        ('US','SPY','SPDR S&P 500 ETF'),('US','VOO','Vanguard S&P 500 ETF'),('US','QQQ','Invesco QQQ'),('US','VIG','Vanguard Dividend Appreciation'),
        ('US','BRK.B','Berkshire Hathaway B'),('US','MSFT','Microsoft'),('US','NVDA','NVIDIA'),('US','GOOG','Alphabet C'),('US','GOOGL','Alphabet A'),
        ('US','AMZN','Amazon'),('US','META','Meta Platforms'),('US','AVGO','Broadcom'),('US','COST','Costco'),('US','TSLA','Tesla'),('US','ARKK','ARK Innovation ETF')
    ]

    qmap={(q.get('market'),q.get('code')):q for q in quotes}
    # include holdings and rec pool names
    hset={(h.get('market'),h.get('code')) for h in holdings}
    rset={(r.get('market'),r.get('code')) for r in recommendations_pool}

    def score_one(m,code,name):
        q=qmap.get((m,code),{})
        px=q.get('price')
        if px is None:
            return None
        chg=float(q.get('chg') or 0)
        trend=max(0,min(30,15+chg*3))
        news_score=12
        cl=code.lower().replace('.','')
        if cl and cl in all_titles.replace('.',''):
            news_score += 6
        news_score += sum(w in all_titles for w in pos_words)*1.2
        news_score -= sum(w in all_titles for w in neg_words)*1.0
        news_score=max(0,min(25,news_score))
        risk=max(0,min(25,25-abs(chg)*2.2))
        income=10
        if m=='CN' and code in ['600900','601088','601398','601939','600938','601857','601006','600028']:
            income=18
        if m=='US' and code in ['VIG','BRK.B','SPY','VOO']:
            income=16
        total=round(trend+news_score+risk+income,1)
        tier='长' if income>=16 else '中'
        return {'market':m,'code':code,'name':name,'score':total,'tag':tier}

    wide=[]
    for m,c,n in universe:
        row=score_one(m,c,n)
        if row: wide.append(row)
    wide.sort(key=lambda x:x['score'], reverse=True)

    # B层：你的可执行池（持仓+推荐池）
    exe=[]
    seen=set()
    for m,c,n in universe:
        if (m,c) in hset or (m,c) in rset:
            row=score_one(m,c,n)
            if row and (m,c) not in seen:
                seen.add((m,c)); exe.append(row)
    exe.sort(key=lambda x:x['score'], reverse=True)

    return wide[:50], exe[:20]

def mobile_cards(execute_list, recommendations):
    cards=[]
    for x in execute_list[:3]:
        cards.append({'title':f"{x['priority']} {x['action']} | {x['market']} {x['code']} {x.get('name','')}", 'body':x.get('note','')})
    if not cards:
        for c in recommendations[:3]:
            cards.append({'title':c.get('title','建议'), 'body':c.get('body','')})
    return cards


def nightly_report(data):
    top_exec='；'.join([f"{x['priority']} {x['market']} {x['code']} {x.get('name','')} {x['action']}" for x in data.get('execute_list',[])[:5]])
    top_news='；'.join([it.get('title','') for g in data.get('news',{}).values() for it in g[:1]])
    return {
        'title': f"投资日报 {datetime.datetime.now().strftime('%Y-%m-%d')}",
        'summary': f"健康分 {data.get('portfolio_health',{}).get('health_score','-')}，风险信号 {data.get('portfolio_health',{}).get('risk_signals','-')}。",
        'today_actions': top_exec,
        'tomorrow_focus': '重点关注政策/宏观事件窗口与执行纪律冲突（先组合后价格）。',
        'news_digest': top_news
    }



def drawdown_state(cn_total_cny, us_total_usd):
    # Separate drawdown tracks by currency/system; no cross-currency drawdown
    fp=CFG_DIR/'risk_state.json'
    state={'peak_cn_cny':cn_total_cny,'last_cn_cny':cn_total_cny,'peak_us_usd':us_total_usd,'last_us_usd':us_total_usd}
    if fp.exists():
        try:
            import json as _json
            state.update(_json.loads(fp.read_text()))
        except Exception:
            pass
    peak_cn=max(float(state.get('peak_cn_cny',cn_total_cny) or cn_total_cny), float(cn_total_cny or 0))
    peak_us=max(float(state.get('peak_us_usd',us_total_usd) or us_total_usd), float(us_total_usd or 0))
    dd_cn=(peak_cn-cn_total_cny)/peak_cn*100 if peak_cn>0 else 0
    dd_us=(peak_us-us_total_usd)/peak_us*100 if peak_us>0 else 0
    state.update({'peak_cn_cny':peak_cn,'last_cn_cny':cn_total_cny,'peak_us_usd':peak_us,'last_us_usd':us_total_usd})
    fp.write_text(json.dumps(state,ensure_ascii=False,indent=2))
    return {
        'cn': {'current_drawdown_pct':round(dd_cn,2),'peak_nav':peak_cn,'current_nav':cn_total_cny,'currency':'CNY'},
        'us': {'current_drawdown_pct':round(dd_us,2),'peak_nav':peak_us,'current_nav':us_total_usd,'currency':'USD'}
    }



def holdings_snapshot(holdings, quotes):
    qmap={(q.get('market'),q.get('code')):q for q in quotes}
    rows=[]
    for h in holdings:
        m=h.get('market','')
        c=h.get('code','')
        name=h.get('name','')
        qty=float(h.get('shares') or 0)
        cost=float(h.get('cost_price') or 0)
        q=qmap.get((m,c),{})
        quote_px=float(q.get('price') or 0)
        mv_account=float(h.get('market_value') or 0)
        # valuation policy:
        # CN: live quote priority (user wants intraday moving prices)
        # US: account value priority
        if m=='CN' and quote_px>0 and qty>0:
            px=quote_px
            mv=qty*px
            valuation_source='LIVE_QUOTE'
        else:
            mv=mv_account
            px=float((mv/qty) if (qty>0 and mv>0) else quote_px)
            valuation_source='ACCOUNT_VALUE_PRIORITY'
        cost_amt=qty*cost
        pnl=mv-cost_amt
        rows.append({
            'market':m,'code':c,'name':name,
            'quantity':qty,'price':px,'cost_price':cost,
            'market_value':mv,'cost_amount':cost_amt,'unrealized_pnl':pnl,
            'valuation_source':valuation_source
        })
    return rows



def load_cash_cfg():
    fp=CFG_DIR/'cash.json'
    d={'CN':0.0,'US':0.0,'risk_budget_pct':2.0}
    if fp.exists():
        try:
            d.update(json.loads(fp.read_text()))
        except Exception:
            pass
    return d


def build_important_holdings(holdings, positions, allocations_zone=None, top_n_each_market=3):
    # Curated priority list: strategic core holdings + largest real exposures.
    priority_seed = {
        ('CN','510300'), ('CN','520660'), ('CN','513910'), ('CN','600900'), ('CN','600938'), ('CN','601088'), ('CN','300308'),
        ('US','SPY'), ('US','BRK.B'), ('US','MSFT'), ('US','COST'), ('US','NVDA')
    }
    important=set(priority_seed)

    by_market={}
    for h in holdings:
        m=str(h.get('market',''))
        by_market.setdefault(m, []).append(h)
    for m, rows in by_market.items():
        ranked=sorted(rows, key=lambda x: float(x.get('market_value') or 0), reverse=True)
        for x in ranked[:top_n_each_market]:
            if float(x.get('market_value') or 0) > 0:
                important.add((str(x.get('market','')), str(x.get('code',''))))

    for (m,c),p in positions.items():
        try:
            if float(p.get('target_weight') or 0) >= 0.12:
                important.add((str(m), str(c)))
        except Exception:
            pass

    for a in (allocations_zone or []):
        try:
            if abs(float(a.get('deviation_pct_market') or 0)) >= 15:
                important.add((str(a.get('market','')), str(a.get('code',''))))
        except Exception:
            pass

    return important


def build_divergence_signals(all_quotes, cross_market_mapping, signals_disc, allocations_zone, important_keys):
    qmap={(str(q.get('market','')), str(q.get('code',''))):q for q in all_quotes}
    smap={(str(s.get('market','')), str(s.get('code',''))):s for s in signals_disc}
    amap={(str(a.get('market','')), str(a.get('code',''))):a for a in allocations_zone}
    out=[]
    for item in (cross_market_mapping or {}).get('items', []):
        key=(str(item.get('market','')), str(item.get('code','')))
        target=qmap.get(key)
        if not target or target.get('chg') is None:
            continue
        refs=[]
        lead=item.get('primary_lead_indicator') or {}
        if lead.get('market') and lead.get('code'):
            refs.append({'market':str(lead.get('market','')),'code':str(lead.get('code','')),'name':str(lead.get('name') or lead.get('code')),'weight':1.15,'kind':'lead'})
        for r in item.get('references', []) or []:
            refs.append({'market':str(r.get('ref_market','')),'code':str(r.get('ref_code','')),'name':str(r.get('ref_name') or r.get('ref_code')),'weight':float(r.get('weight') or 0.3),'kind':str(r.get('relation_type') or 'ref')})

        usable=[]
        for r in refs:
            q=qmap.get((r['market'], r['code']))
            if q and q.get('chg') is not None:
                usable.append({**r, 'chg':float(q.get('chg') or 0)})
        if len(usable) < 2:
            continue

        total_w=sum(max(0.1, float(x.get('weight') or 0.1)) for x in usable)
        ref_avg=sum(float(x['chg'])*max(0.1, float(x.get('weight') or 0.1)) for x in usable)/total_w if total_w else 0.0
        tgt_chg=float(target.get('chg') or 0)
        gap=round(ref_avg - tgt_chg, 2)
        signal=smap.get(key, {})
        alloc=amap.get(key, {})
        underweight = float(alloc.get('deviation_pct_market') or 0) < -5
        overweight = float(alloc.get('deviation_pct_market') or 0) > 10
        important = key in (important_keys or set())
        lead_support=sum(1 for x in usable if x['chg'] > 0.8)
        lead_pressure=sum(1 for x in usable if x['chg'] < -0.8)

        direction=None
        confidence='low'
        buy_candidate=False
        message=''
        if important and tgt_chg <= 0.5 and ref_avg >= 1.2 and gap >= 2.5 and lead_support >= 2 and not overweight:
            direction='Bullish Divergence'
            confidence='high' if (gap >= 3.5 and (underweight or signal.get('level') == 'BUY_ZONE')) else 'medium'
            buy_candidate = confidence == 'high' and (underweight or signal.get('level') == 'BUY_ZONE') and signal.get('final_action','执行') != '暂缓'
            message=f"自身涨跌幅 {tgt_chg:.2f}% 落后于参考组均值 {ref_avg:.2f}%（差 {gap:.2f}%）"
        elif important and tgt_chg >= -0.5 and ref_avg <= -1.2 and gap <= -2.5 and lead_pressure >= 2:
            direction='Bearish Divergence'
            confidence='high' if gap <= -3.5 else 'medium'
            message=f"自身涨跌幅 {tgt_chg:.2f}% 强于参考组均值 {ref_avg:.2f}%（差 {gap:.2f}%）"

        if not direction:
            continue

        top_refs=sorted(usable, key=lambda x: abs(float(x['chg'])), reverse=True)[:3]
        summary_refs='；'.join([f"{x['code']} {x['chg']:.2f}%" for x in top_refs])
        out.append({
            'market': key[0],
            'code': key[1],
            'name': str(item.get('name') or target.get('name') or key[1]),
            'direction': direction,
            'confidence': confidence,
            'buy_candidate': buy_candidate,
            'important_holding': important,
            'target_chg': round(tgt_chg,2),
            'reference_avg_chg': round(ref_avg,2),
            'gap_chg': gap,
            'support_count': lead_support,
            'pressure_count': lead_pressure,
            'summary': message,
            'references_summary': summary_refs,
            'message': f"{direction}: {message}；参考组：{summary_refs}"
        })
    order={'high':0,'medium':1,'low':2}
    return sorted(out, key=lambda x:(order.get(x.get('confidence','low'),9), -abs(float(x.get('gap_chg') or 0))))


def enrich_signals_with_divergence(signals_disc, divergence_signals):
    dmap={(str(x.get('market','')), str(x.get('code',''))):x for x in (divergence_signals or [])}
    out=[]
    for s in signals_disc:
        k=(str(s.get('market','')), str(s.get('code','')))
        div=dmap.get(k)
        x=dict(s)
        if div:
            tags=[]
            if div.get('direction'):
                tags.append(div.get('direction'))
            if div.get('buy_candidate'):
                tags.append('Buy Candidate')
            x['divergence']=div.get('direction')
            x['divergence_confidence']=div.get('confidence')
            x['buy_candidate']=bool(div.get('buy_candidate'))
            x['signal_tags']=tags
            extra=[]
            if tags:
                extra.append(' / '.join(tags))
            if div.get('summary'):
                extra.append(div.get('summary'))
            if extra:
                x['message']=f"{x.get('message','观察中')}｜{'；'.join(extra)}"
        out.append(x)
    return out


def decision_three_cards(allocations, signals):
    # 1 risk
    risk_item=None
    by=sorted(allocations, key=lambda x: x.get('current_weight_market',0), reverse=True)
    if by:
        a=by[0]
        risk_item=f"{a['market']} 单票集中度过高：{a['code']} {a['name']} 当前{a['current_weight_market']*100:.1f}%"
    # 2 action
    action_item='无'
    overs=[x for x in allocations if x.get('deviation_pct_market',0)>10]
    if overs:
        x=sorted(overs,key=lambda z:z['deviation_pct_market'],reverse=True)[0]
        action_item=f"P1：降超配 {x['market']} {x['code']} {x['name']}；完成标准：偏离 +{x['deviation_pct_market']:.1f}% → +30%以内"
    # 3 forbidden
    forbid='BUY_ZONE 且超配标的，禁止加仓'
    bz=[x for x in signals if x.get('level')=='BUY_ZONE' and x.get('final_action')=='暂缓']
    if bz:
        names='、'.join([f"{x['market']} {x['code']}" for x in bz[:3]])
        forbid=f"BUY_ZONE 但超配标的禁止加仓：{names}"
    return {'top_risk':risk_item or '无显著风险','top_action':action_item,'forbidden':forbid}




def quantity_map(holdings):
    q={}
    for h in holdings:
        k=(h.get('market',''),h.get('code',''))
        try:
            q[k]=float(h.get('shares') or 0)
        except Exception:
            q[k]=0.0
    return q

def hard_thresholds(allocations, qty_map=None):
    rows=[]
    qty_map = qty_map or {}
    by_m={'CN':[],'US':[]}
    for a in allocations: by_m.setdefault(a['market'],[]).append(a)
    for m,arr in by_m.items():
        arr=sorted(arr,key=lambda x:x.get('current_weight_market',0), reverse=True)
        top3=sum(x.get('current_weight_market',0) for x in arr[:3])*100
        top5=sum(x.get('current_weight_market',0) for x in arr[:5])*100
        top3_names='、'.join([f"{x.get('code','')} {x.get('name','')}" for x in arr[:3]])
        top5_names='、'.join([f"{x.get('code','')} {x.get('name','')}" for x in arr[:5]])
        rows.append({'market':m,'metric':'Top3','code':'TOP3','name':top3_names,'value':round(top3,2),'threshold':'60','status':'YELLOW' if top3>60 else 'OK','deadline':('本周五' if top3>60 else '-')})
        rows.append({'market':m,'metric':'Top5','code':'TOP5','name':top5_names,'value':round(top5,2),'threshold':'80','status':'RED' if top5>80 else 'OK','deadline':('T+1启动' if top5>80 else '-')})
        for x in arr[:5]:
            w=x.get('current_weight_market',0)*100
            if w>25:
                status='RED' if w>35 else 'YELLOW'
                target=30 if w>35 else 25
                excess=max(0,(w-target))/100
                sell_amt=excess*x.get('market_value',0)/(x.get('current_weight_market',1e-6)) if x.get('current_weight_market',0)>0 else 0
                qty=qty_map.get((m,x.get('code','')),0); need_shares=round(qty*max(0,(w-target))/w,2) if w>0 else 0; rows.append({'market':m,'metric':'Single','code':x.get('code',''),'name':x.get('name',''),'value':round(w,2),'threshold':'35/25','status':status,'deadline':('T+1启动' if status=='RED' else '本周五'),'needed_sell':round(sell_amt,2),'needed_sell_shares':need_shares})
    return rows


def target_zone_view(allocations):
    out=[]
    for a in allocations:
        t=a.get('target_weight_market',0)*100
        c=a.get('current_weight_market',0)*100
        if t>=10:
            tier='Core'; lo=max(0,t-5); hi=t+5
        elif t>0:
            tier='Satellite'; lo=0; hi=5
        else:
            tier='Experimental'; lo=0; hi=1
        status='IN_RANGE' if lo<=c<=hi else ('OVER' if c>hi else 'UNDER')
        out.append({**a,'tier':tier,'zone_low':round(lo,2),'zone_high':round(hi,2),'zone_status':status})
    return out


def buy_allocator(signals, cash_cfg):
    budget_cn=float(cash_cfg.get('CN',0))*float(cash_cfg.get('risk_budget_pct',2))/100
    budget_us=float(cash_cfg.get('US',0))*float(cash_cfg.get('risk_budget_pct',2))/100
    cand=[s for s in signals if s.get('level')=='BUY_ZONE' and s.get('final_action')!='暂缓']
    def pr(x):
        code=x.get('code','')
        if code in ['510300','520660','513910','SPY','VOO','VIG','QQQ']: return 0
        return 1
    cand=sorted(cand,key=pr)
    out=[]
    for m,b in [('CN',budget_cn),('US',budget_us)]:
        mlist=[x for x in cand if x.get('market')==m][:3]
        if not mlist or b<=0: continue
        per=b/len(mlist)
        for x in mlist:
            out.append({'market':m,'code':x['code'],'name':x['name'],'budget':round(per,2),'rule':'40/30/30 分批'})
    return {'risk_budget_pct':cash_cfg.get('risk_budget_pct',2),'CN_budget':round(budget_cn,2),'US_budget':round(budget_us,2),'plans':out}


def health_breakdown(allocations, signals, market_summary):
    # 5x20
    by={'CN':[],'US':[]}
    for a in allocations: by.setdefault(a['market'],[]).append(a)
    top5=max([sum(sorted([x.get('current_weight_market',0) for x in by[m]], reverse=True)[:5])*100 for m in by], default=0)
    concentration=max(0,20 - max(0,top5-70)/2)
    dd=0
    drift=max(0,20 - min(20, sum(abs(a.get('deviation_pct_market',0)) for a in allocations)/40))
    diversification=max(0,20 - max(0,top5-60)/3)
    conflicts=sum(1 for s in signals if s.get('final_action')=='暂缓')
    discipline=max(0,20-conflicts*2)
    total=round(concentration+20-dd+drift+diversification+discipline,1)
    return {'total':total,'items':[{'name':'Concentration','score':round(concentration,1),'reason':f'Top5最高{top5:.1f}%'},
                                   {'name':'Drawdown/Volatility','score':20,'reason':'按回撤模式卡控'},
                                   {'name':'Drift','score':round(drift,1),'reason':'目标偏离累计'},
                                   {'name':'Diversification','score':round(diversification,1),'reason':'行业/标的分散度'},
                                   {'name':'Discipline','score':round(discipline,1),'reason':f'纪律冲突{conflicts}条'}]}



def event_impact_mapping(events):
    # map events to impacted holdings/themes
    maps=[]
    for e in events:
        txt=e.get('event','')
        impact=[]
        plan=[]
        if '美联储' in txt or '通胀' in txt or '就业' in txt:
            impact=['SPY SPDR S&P 500 ETF','QQQ Invesco QQQ','MSFT Microsoft','NVDA NVIDIA']
            plan=['保守：先降高波动卫星仓','中性：不动仓位，仅设警戒线','进攻：事件后确认再加仓']
        elif '国常会' in txt or '监管' in txt or '产业政策' in txt:
            impact=['520660 港股通央企红利ETF','513910 港股央企红利ETF','600900 长江电力','601398 工商银行']
            plan=['保守：保持红利/央企底仓','中性：按目标区间再平衡','进攻：政策确认后加仓受益板块']
        elif '财报' in txt:
            impact=['MSFT Microsoft','GOOG Alphabet','AMZN Amazon','NVDA NVIDIA']
            plan=['保守：财报前降仓位波动','中性：持仓不动看指引','进攻：超预期后分批跟随']
        else:
            impact=['510300 沪深300ETF','SPY SPDR S&P 500 ETF']
            plan=['保守：降低波动','中性：维持','进攻：确认后加仓']
        maps.append({'date':e.get('date'),'market':e.get('market'),'event':e.get('event'),'impact':'；'.join(impact),'plans':'；'.join(plan)})
    return maps


def news_relevance(news):
    hold_keys=['长江电力','工商银行','招商银行','贵州茅台','中远海控','中国神华','中国海油','SPY','NVDA','MSFT','COST','BRK','GOOG','AMZN','TSLA']
    out=[]
    for theme,items in news.items():
        for it in items:
            title=it.get('title','')
            rel='宏观观察'
            if any(k.lower() in title.lower() for k in hold_keys):
                rel='直接影响持仓'
            elif any(k in title for k in ['政策','监管','利率','通胀','财报']):
                rel='影响仓位规则'
            out.append({'theme':theme,'title':title,'link':it.get('link',''),'relevance':rel})
    return out[:30]



def load_risk_prices():
    fp=CFG_DIR/'risk_prices.csv'
    if not fp.exists():
        # default seed for major US names
        seed='''market,code,risk_price
US,NVDA,165
US,MSFT,360
US,SPY,650
US,GOOG,260
US,AMZN,170
US,TSLA,300
US,COST,900
US,BRK.B,460
'''
        fp.write_text(seed)
    out={}
    with fp.open('r',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            try:
                out[(r.get('market',''),r.get('code',''))]=float(r.get('risk_price') or 0)
            except Exception:
                pass
    return out


def build_risk_tanks(market_summary, drawdown_status):
    def one(system,target,dd_item):
        dd=float((dd_item or {}).get('current_drawdown_pct') or 0)
        used=(dd/target*100) if target>0 else 0
        remaining=max(0,target-dd)
        level='GREEN'
        if used>=70: level='RED'
        elif used>=40: level='YELLOW'
        return {
            'system':system,
            'dd_target_pct':target,
            'dd_current_pct':round(dd,2),
            'dd_used_pct':round(used,2),
            'dd_remaining_pct':round(remaining,2),
            'risk_level':level,
            'peak_nav':(dd_item or {}).get('peak_nav',0),
            'current_nav':(dd_item or {}).get('current_nav',0),
            'currency':(dd_item or {}).get('currency','')
        }
    return [one('CN',15, drawdown_status.get('cn',{})), one('US',20, drawdown_status.get('us',{}))]


def open_risk_us(holdings_view, risk_prices):
    us=[x for x in holdings_view if x.get('market')=='US']
    us_value=sum(float(x.get('market_value') or 0) for x in us)
    rows=[]
    total_amt=0.0
    for x in us:
        code=x.get('code')
        qty=float(x.get('quantity') or 0)
        cost=float(x.get('cost_price') or 0)
        rp=float(risk_prices.get(('US',code),0) or 0)
        if rp<=0 or qty<=0:
            continue
        amt=max(0,(cost-rp)*qty)
        total_amt+=amt
        rows.append({'code':code,'name':x.get('name',''),'qty':qty,'cost_price':cost,'risk_price':rp,'open_risk_amt':round(amt,2)})
    rows.sort(key=lambda z:z['open_risk_amt'], reverse=True)
    pct=(total_amt/us_value*100) if us_value>0 else 0
    status='IN_RANGE'
    if pct>10: status='OVERLOAD'
    elif pct>8: status='HIGH'
    return {
        'target_low':8,
        'target_high':10,
        'open_risk_amt':round(total_amt,2),
        'open_risk_pct':round(pct,2),
        'status':status,
        'us_portfolio_value':round(us_value,2),
        'contributors':rows[:12]
    }

def main():
    holdings=load_holdings(); positions=load_positions(); recs=load_recommendations(); trades=load_trades(); cash_cfg=load_cash_cfg(); pm_rows=load_private_accounts(); pm_sum=private_summary(pm_rows); risk_prices=load_risk_prices()
    cross_market_mapping=load_cross_market_mapping(holdings)
    extra_cn_codes, extra_us_codes, extra_other_refs = collect_reference_codes(cross_market_mapping)
    cn=get_cn(extra_cn_codes); us=get_us(holdings, extra_us_codes); reference_quotes=get_reference_quotes(extra_other_refs)
    all_quotes=cn+us
    holdings=mark_to_market_holdings(holdings, all_quotes)

    allocations, mv_by_mkt = build_allocations(all_quotes,positions,holdings)
    allocations_zone=target_zone_view(allocations)
    qty_map=quantity_map(holdings)
    signals=build_signals(all_quotes,positions)
    important_holdings=build_important_holdings(holdings, positions, allocations_zone)

    news={'A股高股息':fetch_news('A股 高股息 央企 红利'),'A股科技':fetch_news('A股 科技 算力 光模块'),'A股医药':fetch_news('A股 医药 创新药'),'美股科技':fetch_news('US stocks AI Nvidia Microsoft'),'美股宏观':fetch_news('Federal Reserve inflation rates'),'中国宏观':fetch_news('中国 宏观 经济 政策'),'原油与黄金':fetch_news('oil gold macro market')}
    policy_board=build_policy_board(news)
    us_policy_board=build_us_policy_board(news)
    us_meta=us_freshness(us)
    sentiment=sentiment_score(news)
    radar=risk_radar(allocations)
    fx_info=get_fx_info()
    msum=market_summary(holdings,fx_info,pm_sum.get("value",0.0))
    dd=drawdown_state(msum.get("CN_value",0)+pm_sum.get("value",0.0), msum.get("US_value",0))
    signals_disc=discipline_overrides(signals,allocations)
    divergence_signals=build_divergence_signals(all_quotes + reference_quotes, cross_market_mapping, signals_disc, allocations_zone, important_holdings)
    signals_disc=enrich_signals_with_divergence(signals_disc, divergence_signals)
    recommendations=build_recommendations(signals_disc, divergence_signals)
    thresholds=hard_thresholds(allocations_zone, qty_map)
    execute_list=build_execute_list(signals_disc,allocations,thresholds)
    tsummary=trades_summary(trades)
    health=portfolio_health(allocations,signals_disc,msum)
    health_detail=health_breakdown(allocations_zone,signals_disc,msum)
    cards3=decision_three_cards(allocations_zone,signals_disc)
    allocator=buy_allocator(signals_disc,cash_cfg)
    cal=event_calendar()
    playbook=scenario_playbook()
    event_impact=event_impact_mapping(cal)
    scores_wide, scores_exec=stock_scoring(all_quotes,news,recs,holdings)
    cards_mobile=mobile_cards(execute_list,recommendations)
    news_rel=news_relevance(news)
    holdings_view=holdings_snapshot(holdings, all_quotes)
    risk_tanks=build_risk_tanks(msum, dd)
    us_open_risk=open_risk_us(holdings_view, risk_prices)

    data={
        'updated_at':datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'valuation_mode':'CN_LIVE_QUOTE_US_ACCOUNT',
        'fx':fx_info,
        'cn':cn,'us':us,'signals':signals_disc,
        'divergence_signals':divergence_signals,
        'important_holdings':[{'market':m,'code':c} for (m,c) in sorted(important_holdings)],
        'allocations':allocations_zone,'recommendations':recommendations,
        'news':news,'sentiment':sentiment,'risk_radar':radar,
        'market_summary':msum,
        'drawdown_status':dd,
        'risk_tanks':risk_tanks,
        'us_open_risk':us_open_risk,
        'execute_list':execute_list,
        'policy_board':policy_board,
        'us_policy_board':us_policy_board,
        'us_meta':us_meta,
        'recommendations_pool':recs,
        'trades_summary':tsummary,
        'portfolio_health':health,
        'health_breakdown':health_detail,
        'decision_cards':cards3,
        'hard_thresholds':thresholds,
        'buy_allocator':allocator,
        'event_calendar':cal,
        'scenario_playbook':playbook,
        'event_impact':event_impact,
        'stock_scores_wide':scores_wide,
        'stock_scores_exec':scores_exec,
        'mobile_cards':cards_mobile,
        'news_relevance':news_rel,
        'holdings_view':holdings_view,
        'cross_market_mapping':cross_market_mapping,
        'reference_quotes':reference_quotes,
        'private_accounts':pm_rows,
        'private_summary':pm_sum,
    }
    data['nightly_report']=nightly_report(data)
    (OUT_DIR/'dashboard.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
