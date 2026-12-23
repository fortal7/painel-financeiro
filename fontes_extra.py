"""Complementa IBOV e S&P 500 sem tocar IFIX, dolar ou CDI."""
import csv
import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ARQUIVO = Path(__file__).with_name('dados.json')
LIMITE = datetime.now(ZoneInfo('America/Sao_Paulo')).date() - timedelta(days=1)

def baixar(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
    with urlopen(req, timeout=25) as r:
        return r.read().decode('utf-8-sig', errors='replace')

def resultado(pontos, fonte):
    validos = sorted((d, float(v)) for d, v in pontos if d <= LIMITE and float(v) > 0)
    validos = list(dict(validos).items())
    if len(validos) < 2:
        raise ValueError('Menos de dois fechamentos validos')
    (anterior, p0), (dia, p1) = validos[-2:]
    return {'ok': True, 'data': dia.isoformat(), 'anterior': anterior.isoformat(),
            'cotacao': round(p1, 5), 'variacao': round((p1 / p0 - 1) * 100, 5),
            'fonte': fonte}

def sp500_fred():
    url = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500'
    linhas = csv.DictReader(io.StringIO(baixar(url)))
    pontos = []
    for linha in linhas:
        try:
            d = date.fromisoformat(linha.get('DATE') or linha.get('observation_date'))
            v = linha['SP500']
            if v not in ('.', ''):
                pontos.append((d, float(v)))
        except (ValueError, KeyError, TypeError):
            continue
    return resultado(pontos, 'FRED / S&P Dow Jones Indices')

def ibov_brapi():
    url = 'https://brapi.dev/api/quote/%5EBVSP?range=1mo&interval=1d'
    dados = json.loads(baixar(url))
    serie = dados['results'][0]['historicalDataPrice']
    pontos = []
    for item in serie:
        try:
            stamp = item.get('date')
            if isinstance(stamp, (int, float)):
                d = datetime.fromtimestamp(stamp, ZoneInfo('America/Sao_Paulo')).date()
            else:
                d = date.fromisoformat(str(stamp)[:10])
            v = item.get('close')
            if v is not None:
                pontos.append((d, float(v)))
        except (ValueError, TypeError, OverflowError):
            continue
    return resultado(pontos, 'brapi / IBOV')

def main():
    if not ARQUIVO.exists():
        print('Fontes extra: dados.json ausente, sem alteracoes')
        return
    dados = json.loads(ARQUIVO.read_text(encoding='utf-8'))
    indicadores = dados.setdefault('indicadores', {})
    mudou = False
    for nome, consulta in [('IBOV', ibov_brapi), ('S&P 500', sp500_fred)]:
        try:
            novo = consulta()
            antigo = indicadores.get(nome, {})
            dia_antigo = antigo.get('data', '') if antigo.get('ok') else ''
            if novo['data'] > dia_antigo:
                indicadores[nome] = novo
                mudou = True
                print(f"{nome}: atualizado para {novo['data']} via {novo['fonte']}")
            else:
                print(f"{nome}: mantido {dia_antigo}; alternativa ate {novo['data']}")
        except Exception as erro:
            print(f'{nome}: alternativa falhou ({erro}); dado anterior preservado')
    if mudou:
        ARQUIVO.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    try:
        main()
    except Exception as erro:
        print(f'Fontes extra: {erro}; dados anteriores preservados')
