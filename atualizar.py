import json, re
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
from zoneinfo import ZoneInfo

TZ=ZoneInfo('America/Sao_Paulo')
ROOT='https://fortal7.github.io/painel-financeiro/dados.json'
IFIX_URLS=['https://br.investing.com/indices/bm-fbovespa-real-estate-ifix-historical-data', 'https://pt.investing.com/indices/bm-fbovespa-real-estate-ifix-historical-data', 'https://br.advfn.com/bolsa-de-valores/bovespa/real-estate-investment-IFIX/historico/mais-dados-historicos']
CDI_URL='https://www.portaldefinancas.com/juros/cdi/diaria/2026'
SYMBOLS={'IBOV':'^BVSP','Dólar':'BRL=X','S&P 500':'^GSPC'}
MONTHS={'jan':1,'fev':2,'mar':3,'abr':4,'mai':5,'jun':6,'jul':7,'ago':8,'set':9,'out':10,'nov':11,'dez':12}

def read(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36','Accept':'text/html,application/json,*/*','Accept-Language':'pt-BR,pt;q=0.9'})
    with urlopen(req,timeout=18) as r:return r.read().decode('utf-8',errors='replace')

def number(s):
    s=unescape(re.sub(r'<[^>]*>',' ',s)).replace('\xa0',' ').strip()
    s=re.sub(r'\s+','',s)
    if ',' in s:return float(s.replace('.','').replace(',','.'))
    return float(s)

def result(points):
    pairs=sorted(points.items())
    if len(pairs)<2:raise ValueError('menos de dois fechamentos')
    (d0,v0),(d1,v1)=pairs[-2:]
    if min(v0,v1)<=0:raise ValueError('cotacao invalida')
    return {'ok':True,'data':d1.isoformat(),'anterior':d0.isoformat(),'cotacao':round(v1,5),'variacao':round((v1/v0-1)*100,5)}

def yahoo(symbol,limit,host):
    url=f'https://{host}/v8/finance/chart/{quote(symbol,safe="")}?range=1mo&interval=1d'
    j=json.loads(read(url))['chart']['result'][0]
    zone=ZoneInfo(j['meta'].get('exchangeTimezoneName','America/Sao_Paulo'))
    pts={}
    for t,v in zip(j.get('timestamp',[]),j['indicators']['quote'][0]['close']):
        if v is not None:
            d=datetime.fromtimestamp(t,zone).date()
            if d<=limit:pts[d]=float(v)
    return result(pts)

def rows(html):
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr\s*>',html,re.I|re.S):
        cells=re.findall(r'<td\b[^>]*>(.*?)</td\s*>',row,re.I|re.S)
        if cells:yield [unescape(re.sub(r'<[^>]*>',' ',c)).strip() for c in cells]

def ifix(url,limit):
    pts={}
    for cells in rows(read(url)):
        if len(cells)<2:continue
        text=cells[0]
        m=re.search(r'\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b',text)
        if m:
            try:d=datetime(int(m[3]),int(m[2]),int(m[1])).date()
            except ValueError:continue
        else:
            m=re.search(r'\b(\d{1,2})\s+(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\s+(\d{4})\b',text,re.I)
            if not m:continue
            d=datetime(int(m[3]),MONTHS[m[2].lower()],int(m[1])).date()
        try:
            if d<=limit:pts[d]=number(cells[1])
        except ValueError:continue
    return result(pts)

def cdi_bcb(limit):
    first=limit.replace(day=1)
    url=('https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json&dataInicial='+first.strftime('%d/%m/%Y')+'&dataFinal='+limit.strftime('%d/%m/%Y'))
    pts={}
    for x in json.loads(read(url)):
        d=datetime.strptime(x['data'],'%d/%m/%Y').date()
        if first<=d<=limit:pts[d]=float(x['valor'].replace(',','.'))
    if not pts:raise ValueError('sem CDI no mes')
    total=1.0
    for rate in pts.values():total*=1+rate/100
    return {'ok':True,'data':max(pts).isoformat(),'acumulado':round((total-1)*100,6)}

def cdi_portal(limit):
    pts={}
    for cells in rows(read(CDI_URL)):
        if len(cells)<4:continue
        m=re.search(r'\b(\d{2})/(\d{2})/(\d{4})\b',cells[0])
        if not m:continue
        try:
            d=datetime(int(m[3]),int(m[2]),int(m[1])).date()
            if d<=limit and d.year==limit.year and d.month==limit.month:pts[d]=number(cells[3])
        except ValueError:continue
    if not pts:raise ValueError('tabela CDI nao encontrada')
    d=max(pts)
    return {'ok':True,'data':d.isoformat(),'acumulado':round(pts[d],6)}

def choose(name,fetches,limit,old):
    errors=[]
    candidates=[]
    for label,fetch in fetches:
        try:
            v=fetch()
            if datetime.fromisoformat(v['data']).date()>limit:raise ValueError('data futura')
            candidates.append((v['data'],v,label))
            print(name,label,'OK',v['data'])
        except Exception as e:
            errors.append(f'{label}: {type(e).__name__}: {e}')
            print(name,label,'ERRO',str(e))
    if candidates:
        _,best,source=max(candidates,key=lambda x:x[0])
        if old.get('ok') and old.get('data','')>best['data']:
            print(name,'preservado mais recente',old['data'])
            return old
        return best
    if old.get('ok'):
        print(name,'mantendo ultimo valor valido de',old.get('data'))
        return old
    return {'ok':False,'erro':' | '.join(errors)[:500]}

def main():
    now=datetime.now(TZ)
    limit=now.date()-timedelta(days=1)
    try:previous=json.loads(read(ROOT+'?t='+str(int(now.timestamp())))).get('indicadores',{})
    except Exception:previous={}
    output={'atualizado':now.isoformat(),'referencia':limit.isoformat(),'indicadores':{}}
    for name,symbol in SYMBOLS.items():
        fetches=[(host,lambda h=host,s=symbol:yahoo(s,limit,h)) for host in ('query1.finance.yahoo.com','query2.finance.yahoo.com')]
        output['indicadores'][name]=choose(name,fetches,limit,previous.get(name,{}))
    fetches=[('Yahoo1',lambda:yahoo('IFIX.SA',limit,'query1.finance.yahoo.com')),('Yahoo2',lambda:yahoo('IFIX.SA',limit,'query2.finance.yahoo.com'))]
    fetches.extend((url.split('/')[2],lambda u=url:ifix(u,limit)) for url in IFIX_URLS)
    output['indicadores']['IFIX']=choose('IFIX',fetches,limit,previous.get('IFIX',{}))
    output['indicadores']['CDI']=choose('CDI',[('Banco Central',lambda:cdi_bcb(limit)),('Portal de Financas',lambda:cdi_portal(limit))],limit,previous.get('CDI',{}))
    Path(__file__).with_name('dados.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Resumo:',[(k,v.get('data','indisponivel')) for k,v in output['indicadores'].items()])

if __name__=='__main__':main()
