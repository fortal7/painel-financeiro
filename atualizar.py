"""Painel de fechamento: dados publicados ate ontem, horario de Brasilia."""
import base64
import json
import re
import ssl
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')
PREVIOUS = 'https://fortal7.github.io/painel-financeiro/dados.json'
IFIX_PAGES = [
    'https://br.investing.com/indices/bm-fbovespa-real-estate-ifix-historical-data',
    'https://pt.investing.com/indices/bm-fbovespa-real-estate-ifix-historical-data',
    'https://br.advfn.com/bolsa-de-valores/bovespa/real-estate-investment-IFIX/historico/mais-dados-historicos',
]
SYMBOLS = {'IBOV': '^BVSP', 'Dólar': 'BRL=X', 'S&P 500': '^GSPC'}
MONTHS = {'jan':1,'fev':2,'mar':3,'abr':4,'mai':5,'jun':6,'jul':7,'ago':8,'set':9,'out':10,'nov':11,'dez':12}

def get(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json,text/html,*/*'})
    with urlopen(req, timeout=20) as r:
        return r.read().decode('utf-8', 'replace')

def br_number(s):
    s = unescape(re.sub(r'<[^>]+>', '', str(s))).strip().replace('\xa0','')
    return float(s.replace('.', '').replace(',', '.')) if ',' in s else float(s)

def result(points):
    points = sorted(points.items())
    if len(points) < 2: raise ValueError('menos de dois fechamentos')
    (d0,p0),(d1,p1) = points[-2:]
    if p0 <= 0 or p1 <= 0: raise ValueError('fechamento invalido')
    return {'ok': True, 'data': d1.isoformat(), 'anterior': d0.isoformat(),
            'cotacao': round(p1,5), 'variacao': round((p1/p0-1)*100,5)}

def yahoo(symbol, limit, host):
    url = f'https://{host}/v8/finance/chart/{quote(symbol,safe="")}?range=1mo&interval=1d'
    j = json.loads(get(url))['chart']['result'][0]
    zone = ZoneInfo(j['meta'].get('exchangeTimezoneName','America/Sao_Paulo'))
    points = {}
    for ts,close in zip(j.get('timestamp',[]),j['indicators']['quote'][0]['close']):
        if close is None: continue
        d = datetime.fromtimestamp(ts,zone).date()
        if d <= limit: points[d] = float(close)
    return result(points)

def ifix_b3(limit):
    # Serie historica oficial do indice, por dia e mes, via IndexStatisticsProxy.
    points = {}
    for year in sorted({limit.year, (limit-timedelta(days=10)).year}):
        payload = base64.b64encode(json.dumps({'language':'pt-br','index':'IFIX','year':str(year)}).encode()).decode()
        url = 'https://sistemaswebb3-listados.b3.com.br/indexStatisticsProxy/IndexCall/GetPortfolioDay/' + payload
        j = json.loads(get(url))
        for row in j.get('results',[]):
            for month in range(1,13):
                value = row.get(f'rateValue{month}')
                if not value: continue
                try:
                    d = date(year,month,int(row['day']))
                    if d <= limit: points[d] = br_number(value)
                except (ValueError,KeyError,TypeError): continue
    return result(points)

def ifix_page(url,limit):
    html = get(url)
    points = {}
    for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr\s*>',html,re.I|re.S):
        cells = re.findall(r'<td\b[^>]*>(.*?)</td\s*>',tr,re.I|re.S)
        if len(cells)<2: continue
        text = unescape(re.sub(r'<[^>]+>',' ',cells[0])).strip()
        m = re.search(r'\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b',text)
        if m:
            try: d=date(int(m[3]),int(m[2]),int(m[1]))
            except ValueError:continue
        else:
            m = re.search(r'\b(\d{1,2})\s+(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\s+(\d{4})\b',text,re.I)
            if not m:continue
            d = date(int(m[3]),MONTHS[m[2].lower()],int(m[1]))
        try:
            if d <= limit:points[d] = br_number(cells[1])
        except ValueError:continue
    return result(points)

def cdi(limit):
    start=limit.replace(day=1)
    url=('https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json'
         '&dataInicial='+start.strftime('%d/%m/%Y')+'&dataFinal='+limit.strftime('%d/%m/%Y'))
    points={}
    for row in json.loads(get(url)):
        d=datetime.strptime(row['data'],'%d/%m/%Y').date()
        if start<=d<=limit:points[d]=float(row['valor'].replace(',','.'))
    if not points:raise ValueError('CDI ainda nao publicado')
    total=1
    for rate in points.values():total*=1+rate/100
    return {'ok':True,'data':max(points).isoformat(),'acumulado':round((total-1)*100,6)}

def best(name, sources, old, limit):
    choices=[]; errors=[]
    for label, fn in sources:
        try:
            value=fn()
            if date.fromisoformat(value['data'])>limit:raise ValueError('data futura')
            choices.append(value)
            print(name,label,'OK',value['data'])
        except Exception as e:
            errors.append(f'{label}: {type(e).__name__}: {e}')
            print(name,label,'ERRO',str(e))
    if old.get('ok') and old.get('data'):choices.append(old)
    if choices:return max(choices,key=lambda x:x['data'])
    return {'ok':False,'erro':' | '.join(errors)[:600]}

def main():
    now=datetime.now(TZ)
    limit=now.date()-timedelta(days=1)
    try:previous=json.loads(get(PREVIOUS+'?t='+str(int(now.timestamp())))).get('indicadores',{})
    except Exception:previous={}
    output={'atualizado':now.isoformat(),'referencia':limit.isoformat(),'indicadores':{}}
    for name,symbol in SYMBOLS.items():
        sources=[(h,lambda h=h,s=symbol:yahoo(s,limit,h)) for h in ('query1.finance.yahoo.com','query2.finance.yahoo.com')]
        output['indicadores'][name]=best(name,sources,previous.get(name,{}),limit)
    sources=[('B3',lambda:ifix_b3(limit))]
    sources += [(h,lambda h=h:yahoo('IFIX.SA',limit,h)) for h in ('query1.finance.yahoo.com','query2.finance.yahoo.com')]
    sources += [(u.split('/')[2],lambda u=u:ifix_page(u,limit)) for u in IFIX_PAGES]
    output['indicadores']['IFIX']=best('IFIX',sources,previous.get('IFIX',{}),limit)
    output['indicadores']['CDI']=best('CDI',[('BCB',lambda:cdi(limit))],previous.get('CDI',{}),limit)
    Path(__file__).with_name('dados.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Resumo:',[(k,v.get('data','indisponivel')) for k,v in output['indicadores'].items()])

if __name__=='__main__':main()
