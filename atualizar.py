"""Gera dados.json para site estatico. Executado pelo GitHub Actions."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
from zoneinfo import ZoneInfo

TZ=ZoneInfo('America/Sao_Paulo')
SYMBOLS={'IBOV':'^BVSP','IFIX':'IFIX.SA','Dólar':'BRL=X','S&P 500':'^GSPC'}

def read(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
    with urlopen(req,timeout=25) as r:return json.load(r)

def quote_daily(symbol,limit):
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(symbol,safe='')+'?range=1mo&interval=1d'
    j=read(url)['chart']['result'][0]
    zone=ZoneInfo(j['meta'].get('exchangeTimezoneName','America/Sao_Paulo'))
    points={}
    for ts,close in zip(j['timestamp'],j['indicators']['quote'][0]['close']):
        if close is None:continue
        d=datetime.fromtimestamp(ts,zone).date()
        if d<=limit:points[d]=float(close)
    points=sorted(points.items())
    if len(points)<2:raise ValueError('Sem dois fechamentos')
    (d0,p0),(d1,p1)=points[-2:]
    if p0<=0:raise ValueError('Fechamento anterior invalido')
    return {'ok':True,'data':d1.isoformat(),'anterior':d0.isoformat(),'variacao':round((p1/p0-1)*100,5),'cotacao':round(p1,5)}

def cdi_month(limit):
    start=limit.replace(day=1)
    url='https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json&dataInicial='+start.strftime('%d/%m/%Y')+'&dataFinal='+limit.strftime('%d/%m/%Y')
    rates=[(datetime.strptime(r['data'],'%d/%m/%Y').date(),float(r['valor'].replace(',','.'))) for r in read(url)]
    rates=[(d,v) for d,v in rates if start<=d<=limit]
    if not rates:raise ValueError('CDI do mes ainda nao publicado')
    acc=1
    for _,rate in rates:acc*=1+rate/100
    return {'ok':True,'data':max(d for d,_ in rates).isoformat(),'acumulado':round((acc-1)*100,6)}

def main():
    now=datetime.now(TZ)
    limit=now.date()-timedelta(days=1)
    out={'atualizado':now.isoformat(),'referencia':limit.isoformat(),'indicadores':{}}
    for name,sym in SYMBOLS.items():
        try:out['indicadores'][name]=quote_daily(sym,limit)
        except Exception as e:out['indicadores'][name]={'ok':False,'erro':str(e)[:100]}
    try:out['indicadores']['CDI']=cdi_month(limit)
    except Exception as e:out['indicadores']['CDI']={'ok':False,'erro':str(e)[:100]}
    Path(__file__).with_name('dados.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Atualizado',now,'|',[(k,v.get('data','indisponivel')) for k,v in out['indicadores'].items()])

if __name__=='__main__':main()
