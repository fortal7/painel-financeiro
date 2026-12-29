"""CDI mensal: SGS 12 (diaria), SGS 4389 (anualizada) e Portal de Financas."""
import json
import math
import time
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DESTINO = Path(__file__).with_name('dados.json')
LIMITE = datetime.now(ZoneInfo('America/Sao_Paulo')).date() - timedelta(days=1)

class Tabela(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.row=None; self.cell=None
    def handle_starttag(self, tag, attrs):
        if tag == 'tr': self.row=[]
        elif tag in ('td','th') and self.row is not None: self.cell=[]
    def handle_data(self, text):
        if self.cell is not None: self.cell.append(text)
    def handle_endtag(self, tag):
        if tag in ('td','th') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split())); self.cell=None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row); self.row=None

def baixar(url):
    erro=None
    for i in range(2):
        try:
            req=Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html,application/json,*/*','Cache-Control':'no-cache'})
            with urlopen(req,timeout=18) as r: return r.read().decode('utf-8-sig',errors='replace')
        except Exception as e:
            erro=e
            if i==0: time.sleep(1)
    raise erro

def sgs(serie):
    inicio=LIMITE.replace(day=1)
    params=urlencode({'formato':'json','dataInicial':inicio.strftime('%d/%m/%Y'),'dataFinal':LIMITE.strftime('%d/%m/%Y')})
    url=f'https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados?{params}'
    dados=json.loads(baixar(url)); pontos={}
    for item in dados:
        d=datetime.strptime(item['data'],'%d/%m/%Y').date()
        if inicio<=d<=LIMITE:
            pontos[d]=float(str(item['valor']).replace(',','.'))
    if not pontos: raise ValueError('Sem observacoes no mes')
    return pontos

def compor(pontos):
    fator=1.0
    for taxa in pontos.values(): fator*=1+taxa/100
    return round((fator-1)*100,6)

def fonte_bcb12():
    pontos=sgs(12)
    return max(pontos),compor(pontos),'BCB SGS 12'

def fonte_bcb4389():
    anuais=sgs(4389)
    # Taxa anualizada na base de 252 dias uteis -> taxa efetiva diaria.
    diarias={d:((1+v/100)**(1/252)-1)*100 for d,v in anuais.items() if v>0}
    if not diarias: raise ValueError('Sem taxa anualizada valida')
    return max(diarias),compor(diarias),'BCB SGS 4389 (calculado, aproximado)'

def fonte_portal():
    p=Tabela();p.feed(baixar(f'https://www.portaldefinancas.com/juros/cdi/diaria/{LIMITE.year}'))
    candidatos=[]
    for row in p.rows:
        if len(row)<4:continue
        try:
            d=datetime.strptime(row[0],'%d/%m/%Y').date()
            v=float(row[3].replace('.','').replace(',','.').replace('%',''))
            if d.year==LIMITE.year and d.month==LIMITE.month and d<=LIMITE and 0<=v<10:
                candidatos.append((d,v,'Portal de Financas'))
        except ValueError: continue
    if not candidatos:raise ValueError('Sem dados diarios')
    return max(candidatos)

def main():
    if not DESTINO.exists():
        print('CDI: dados.json nao encontrado');return
    dados=json.loads(DESTINO.read_text(encoding='utf-8'))
    atual=dados.setdefault('indicadores',{}).get('CDI',{})
    dia_antigo=date.min
    if atual.get('ok') and atual.get('data'):
        try:dia_antigo=date.fromisoformat(atual['data'])
        except ValueError:pass
    candidatos=[]
    for fonte in (fonte_bcb12,fonte_portal,fonte_bcb4389):
        try:
            item=fonte();candidatos.append(item)
            print(f'CDI {item[2]}: {item[0]} {item[1]:.6f}%')
        except Exception as e:print(f'CDI {fonte.__name__}: falhou: {e}')
    if not candidatos:
        print('CDI: fontes indisponiveis, mantido anterior');return
    # Data mais recente; na mesma data, preferir taxa diaria publicada.
    dia,valor,origem=max(candidatos,key=lambda c:(c[0],int('calculado' not in c[2])))
    if dia>dia_antigo:
        dados['indicadores']['CDI']={'ok':True,'data':dia.isoformat(),'acumulado':valor,'fonte':origem}
        DESTINO.write_text(json.dumps(dados,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'CDI atualizado: {dia} {valor:.6f}% ({origem})')
    else:print(f'CDI mantido: {dia_antigo}; fontes ate {dia}')

if __name__=='__main__':
    try:main()
    except Exception as e:print(f'CDI: falha controlada {e}; sem modificar outros indicadores')
