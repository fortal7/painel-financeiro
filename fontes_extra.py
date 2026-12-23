"""Fontes alternativas para IBOV e S&P 500; preserva os outros indicadores."""
import base64
import csv
import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DESTINO = Path(__file__).with_name('dados.json')
LIMITE = datetime.now(ZoneInfo('America/Sao_Paulo')).date() - timedelta(days=1)

def ler(url, timeout=18):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
    with urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8-sig', errors='replace')

def formatar(pontos, fonte):
    validos = sorted({d: float(v) for d, v in pontos if d <= LIMITE and float(v) > 0}.items())
    if len(validos) < 2:
        raise ValueError('Menos de dois fechamentos')
    (d0, v0), (d1, v1) = validos[-2:]
    return {'ok': True, 'data': d1.isoformat(), 'anterior': d0.isoformat(),
            'cotacao': round(v1, 5), 'variacao': round((v1/v0-1)*100, 5), 'fonte': fonte}

def ibov_b3():
    payload = json.dumps({'language': 'pt-br', 'index': 'IBOV', 'year': str(LIMITE.year)})
    token = base64.b64encode(payload.encode()).decode()
    url = 'https://sistemaswebb3-listados.b3.com.br/indexStatisticsProxy/IndexCall/GetPortfolioDay/' + token
    dados = json.loads(ler(url))
    pontos = []
    for linha in dados.get('results', []):
        dia = int(linha['day'])
        for mes in range(1, 13):
            texto = linha.get(f'rateValue{mes}')
            if texto is None or texto == '':
                continue
            try:
                d = date(LIMITE.year, mes, dia)
                pontos.append((d, float(str(texto).replace('.', '').replace(',', '.'))))
            except (ValueError, TypeError):
                continue
    return formatar(pontos, 'B3 / IBOV')

def sp500_cboe():
    url = 'https://cdn.cboe.com/api/global/us_indices/daily_prices/SPX_History.csv'
    linhas = csv.DictReader(io.StringIO(ler(url)))
    pontos = []
    for linha in linhas:
        try:
            d = datetime.strptime(linha['DATE'].strip(), '%m/%d/%Y').date()
            pontos.append((d, float(linha['SPX'].replace(',', ''))))
        except (ValueError, KeyError, TypeError):
            continue
    return formatar(pontos, 'Cboe / SPX')

def sp500_fred():
    linhas = csv.DictReader(io.StringIO(ler('https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500', 12)))
    pontos = []
    for linha in linhas:
        try:
            d = date.fromisoformat(linha.get('DATE') or linha.get('observation_date'))
            v = linha['SP500']
            if v not in ('', '.'):
                pontos.append((d, float(v)))
        except (ValueError, TypeError, KeyError):
            continue
    return formatar(pontos, 'FRED / SP500')

def main():
    if not DESTINO.exists():
        print('Fontes extra: dados.json nao encontrado')
        return
    dados = json.loads(DESTINO.read_text(encoding='utf-8'))
    mudou = False
    for nome, fontes in [('IBOV', [ibov_b3]), ('S&P 500', [sp500_cboe, sp500_fred])]:
        candidatos = []
        for fonte in fontes:
            try:
                novo = fonte()
                candidatos.append(novo)
                print(f"{nome}: {novo['fonte']} OK {novo['data']}")
            except Exception as erro:
                print(f'{nome}: {fonte.__name__} falhou: {erro}')
        atual = dados['indicadores'].get(nome, {})
        data_atual = atual.get('data', '') if atual.get('ok') else ''
        if candidatos:
            melhor = max(candidatos, key=lambda x: x['data'])
            if melhor['data'] > data_atual:
                dados['indicadores'][nome] = melhor
                mudou = True
                print(f"{nome}: atualizado para {melhor['data']}")
            else:
                print(f'{nome}: mantido {data_atual}; alternativa nao mais recente')
        else:
            print(f'{nome}: sem alternativa; mantido {data_atual}')
    if mudou:
        DESTINO.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    try:
        main()
    except Exception as erro:
        print(f'Fontes extra: falha controlada: {erro}')
