"""Painel de fechamento: dados publicados ate o dia anterior (Brasilia)."""
import json
import re
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')
SYMBOLS = {'IBOV': '^BVSP', 'Dólar': 'BRL=X', 'S&P 500': '^GSPC'}
IFIX_INVESTING = 'https://br.investing.com/indices/bm-fbovespa-real-estate-ifix-historical-data'
IFIX_DADOSB3 = 'https://dadosb3.com/indices/IFIX/precos'
IFIX_ADVFN = 'https://br.advfn.com/bolsa-de-valores/bovespa/real-estate-investment-IFIX/historico/mais-dados-historicos'
MONTHS = {'jan':1,'fev':2,'mar':3,'abr':4,'mai':5,'jun':6,'jul':7,'ago':8,'set':9,'out':10,'nov':11,'dez':12}

def get(url, accept='*/*'):
    headers = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36',
               'Accept':accept,'Accept-Language':'pt-BR,pt;q=0.9,en;q=0.8'}
    with urlopen(Request(url,headers=headers),timeout=22) as r:
        return r.read().decode('utf-8',errors='replace')

def result(points):
    points=sorted(points.items())
    if len(points)<2: raise ValueError('menos de dois fechamentos')
    (d0,p0),(d1,p1)=points[-2:]
    if p0<=0 or p1<=0: raise ValueError('fechamento invalido')
    return {'ok':True,'data':d1.isoformat(),'anterior':d0.isoformat(),
            'variacao':round((p1/p0-1)*100,5),'cotacao':round(p1,5)}

def yahoo(symbol, limit, host):
    url=f'https://{host}/v8/finance/chart/{quote(symbol,safe="")}?range=1mo&interval=1d'
    j=json.loads(get(url,'application/json'))['chart']['result'][0]
    zone=ZoneInfo(j['meta'].get('exchangeTimezoneName','America/Sao_Paulo'))
    points={}
    for ts,close in zip(j.get('timestamp',[]),j['indicators']['quote'][0]['close']):
        if close is not None:
            day=datetime.fromtimestamp(ts,zone).date()
            if day<=limit: points[day]=float(close)
    return result(points)

def pt_number(text):
    value=unescape(re.sub(r'<[^>]+>','',text)).strip().replace('\xa0','')
    return float(value.replace('.','').replace(',','.'))

def ifix_investing(limit):
    html=get(IFIX_INVESTING,'text/html')
    points={}
    # Captura linhas de tabela com data brasileira e fechamento, sem depender de classes CSS.
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr\s*>',html,re.I|re.S):
        cells=re.findall(r'<td\b[^>]*>(.*?)</td\s*>',row,re.I|re.S)
        if len(cells)<2: continue
        date_text=unescape(re.sub(r'<[^>]+>',' ',cells[0])).strip()
        m=re.search(r'\b(\d{2})[./](\d{2})[./](\d{4})\b',date_text)
        if not m: continue
        try:
            d=datetime(int(m[3]),int(m[2]),int(m[1])).date()
            if d<=limit: points[d]=pt_number(cells[1])
        except ValueError: continue
    return result(points)

def ifix_dadosb3(limit):
    data=json.loads(get(IFIX_DADOSB3,'application/json'))
    points={}
    def walk(obj):
        if isinstance(obj,list):
            for item in obj: walk(item)
        elif isinstance(obj,dict):
            d=next((obj[k] for k in ('data','date','reference_date','pregao') if k in obj),None)
            v=next((obj[k] for k in ('fechamento','close','valor','value','pontos') if k in obj),None)
            if d is not None and v is not None:
                try:
                    day=datetime.fromisoformat(str(d)[:10]).date()
                    price=pt_number(str(v)) if isinstance(v,str) and ',' in v else float(v)
                    if day<=limit and price>0: points[day]=price
                except (ValueError,TypeError): pass
            for value in obj.values():
                if isinstance(value,(list,dict)):walk(value)
    walk(data)
    return result(points)

def ifix_advfn(limit):
    html=get(IFIX_ADVFN,'text/html')
    points={}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr\s*>',html,re.I|re.S):
        cells=re.findall(r'<td\b[^>]*>(.*?)</td\s*>',row,re.I|re.S)
        if len(cells)<2:continue
        date_text=unescape(re.sub(r'<[^>]+>',' ',cells[0])).strip()
        m=re.search(r'\b(\d{1,2})\s+(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\s+(\d{4})\b',date_text,re.I)
        if not m:continue
        try:
            d=datetime(int(m[3]),MONTHS[m[2].lower()],int(m[1])).date()
            if d<=limit:points[d]=pt_number(cells[1])
        except ValueError:continue
    return result(points)

def cdi_month(limit):
    start=limit.replace(day=1)
    url=('https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json'
         '&dataInicial='+start.strftime('%d/%m/%Y')+'&dataFinal='+limit.strftime('%d/%m/%Y'))
    rows=json.loads(get(url,'application/json'))
    rates=[(datetime.strptime(r['data'],'%d/%m/%Y').date(),float(r['valor'].replace(',','.'))) for r in rows]
    rates=[(d,v) for d,v in rates if start<=d<=limit]
    if not rates:raise ValueError('CDI do mes ainda nao publicado')
    acc=1.0
    for _,v in rates:acc*=1+v/100
    return {'ok':True,'data':max(d for d,_ in rates).isoformat(),'acumulado':round((acc-1)*100,6)}

def try_sources(label, sources, limit, max_age=4):
    errors=[]
    for name,fetch in sources:
        try:
            value=fetch()
            age=(limit-datetime.fromisoformat(value['data']).date()).days
            if age>max_age:raise ValueError(f'dado atrasado {age} dias')
            print(label,'OK',name,value['data'])
            return value
        except Exception as e:
            errors.append(f'{name}: {type(e).__name__}: {e}')
    print(label,'FALHOU',' | '.join(errors))
    return {'ok':False,'erro':' | '.join(errors)[:600]}

def main():
    now=datetime.now(TZ)
    limit=now.date()-timedelta(days=1)
    output={'atualizado':now.isoformat(),'referencia':limit.isoformat(),'indicadores':{}}
    for label,symbol in SYMBOLS.items():
        sources=[(host,lambda h=host:yahoo(symbol,limit,h)) for host in ('query1.finance.yahoo.com','query2.finance.yahoo.com')]
        output['indicadores'][label]=try_sources(label,sources,limit)
    ifix_sources=[('Yahoo query1',lambda:yahoo('IFIX.SA',limit,'query1.finance.yahoo.com')),
                  ('Yahoo query2',lambda:yahoo('IFIX.SA',limit,'query2.finance.yahoo.com')),
                  ('DadosB3',lambda:ifix_dadosb3(limit)),
                  ('Investing',lambda:ifix_investing(limit)),
                  ('ADVFN',lambda:ifix_advfn(limit))]
    output['indicadores']['IFIX']=try_sources('IFIX',ifix_sources,limit)
    try:output['indicadores']['CDI']=cdi_month(limit)
    except Exception as e:output['indicadores']['CDI']={'ok':False,'erro':str(e)}
    Path(__file__).with_name('dados.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Resumo:',[(k,v.get('data','indisponivel')) for k,v in output['indicadores'].items()])

if __name__=='__main__':main()
