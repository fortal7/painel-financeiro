"""Atualiza exclusivamente o CDI acumulado no mes no dados.json."""
import json
import re
import time
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DESTINO = Path(__file__).with_name('dados.json')
HOJE = datetime.now(ZoneInfo('America/Sao_Paulo')).date()
LIMITE = HOJE - timedelta(days=1)

class Tabela(HTMLParser):
    def __init__(self):
        super().__init__()
        self.linhas = []
        self.linha = None
        self.celula = None
    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.linha = []
        elif tag in ('td', 'th') and self.linha is not None:
            self.celula = []
    def handle_data(self, texto):
        if self.celula is not None:
            self.celula.append(texto)
    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.celula is not None:
            self.linha.append(' '.join(''.join(self.celula).split()))
            self.celula = None
        elif tag == 'tr' and self.linha is not None:
            self.linhas.append(self.linha)
            self.linha = None

def ler(url, tentativas=2):
    ultimo = None
    for tentativa in range(tentativas):
        try:
            req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'text/html,application/json,*/*', 'Cache-Control': 'no-cache'})
            with urlopen(req, timeout=18) as resposta:
                return resposta.read().decode('utf-8-sig', errors='replace')
        except Exception as erro:
            ultimo = erro
            if tentativa + 1 < tentativas:
                time.sleep(2)
    raise ultimo

def portal():
    ano = LIMITE.year
    url = f'https://www.portaldefinancas.com/juros/cdi/diaria/{ano}'
    parser = Tabela()
    parser.feed(ler(url))
    pontos = []
    for linha in parser.linhas:
        if len(linha) < 4 or not re.fullmatch(r'\d{2}/\d{2}/\d{4}', linha[0]):
            continue
        try:
            dia = datetime.strptime(linha[0], '%d/%m/%Y').date()
            valor = float(linha[3].replace('.', '').replace(',', '.').replace('%', ''))
            if dia.year == ano and dia.month == LIMITE.month and dia <= LIMITE and 0 <= valor < 10:
                pontos.append((dia, valor))
        except ValueError:
            continue
    if not pontos:
        raise ValueError('Tabela diaria nao retornou acumulado valido')
    dia, valor = max(pontos)
    return dia, valor, 'Portal de Financas'

def bcb():
    inicio = LIMITE.replace(day=1)
    url = 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?' + urlencode({
        'formato': 'json', 'dataInicial': inicio.strftime('%d/%m/%Y'),
        'dataFinal': LIMITE.strftime('%d/%m/%Y')})
    registros = json.loads(ler(url))
    taxas = []
    for item in registros:
        dia = datetime.strptime(item['data'], '%d/%m/%Y').date()
        if inicio <= dia <= LIMITE:
            taxas.append((dia, float(str(item['valor']).replace(',', '.'))))
    if not taxas:
        raise ValueError('BCB nao publicou taxas neste mes')
    acumulado = 1.0
    for _, taxa in sorted(taxas):
        acumulado *= 1 + taxa / 100
    return max(d for d, _ in taxas), round((acumulado - 1) * 100, 6), 'Banco Central SGS 12'

def investidor10():
    """Confere valor arredondado; site nao informa data diaria confiavel."""
    pagina = ler('https://investidor10.com.br/indices/cdi/', 1)
    parser = Tabela()
    parser.feed(pagina)
    for linha in parser.linhas:
        if linha and linha[0].strip() == str(LIMITE.year) and len(linha) >= 13:
            texto = linha[LIMITE.month].strip().replace(',', '.')
            valor = float(texto)
            print(f'CDI Investidor10: acumulado mensal aproximado {valor:.2f}% (sem data diaria)')
            return
    print('CDI Investidor10: tabela nao identificada; nenhuma data presumida')

def main():
    if not DESTINO.exists():
        print('CDI: dados.json ausente; sem alteracoes')
        return
    dados = json.loads(DESTINO.read_text(encoding='utf-8'))
    atual = dados.setdefault('indicadores', {}).get('CDI', {})
    dia_atual = date.min
    if atual.get('ok') and atual.get('data'):
        try:
            dia_atual = date.fromisoformat(atual['data'])
        except ValueError:
            pass
    candidatos = []
    for consulta in (bcb, portal):
        try:
            candidato = consulta()
            candidatos.append(candidato)
            print(f'CDI {candidato[2]}: {candidato[0]} = {candidato[1]:.4f}%')
        except Exception as erro:
            print(f'CDI {consulta.__name__}: falhou: {erro}')
    try:
        investidor10()
    except Exception as erro:
        print(f'CDI Investidor10: consulta indisponivel: {erro}')
    if not candidatos:
        print('CDI: fontes sem dados; valor anterior preservado')
        return
    dia, valor, fonte = max(candidatos, key=lambda x: x[0])
    if dia > dia_atual:
        dados['indicadores']['CDI'] = {'ok': True, 'data': dia.isoformat(),
                                      'acumulado': round(valor, 6), 'fonte': fonte}
        DESTINO.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'CDI ATUALIZADO: {dia} = {valor:.4f}% ({fonte})')
    else:
        print(f'CDI: mantido {dia_atual}; fonte mais recente ate {dia}')

if __name__ == '__main__':
    try:
        main()
    except Exception as erro:
        print(f'CDI: erro controlado: {erro}; dados anteriores preservados')
