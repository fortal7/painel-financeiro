import json
import re
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')
SYMBOLS = {'IBOV': '^BVSP', 'IFIX': 'IFIX.SA', 'Dólar': 'BRL=X', 'S&P 500': '^GSPC'}
ADVFN = 'https://br.advfn.com/bolsa-de-valores/bovespa/real-estate-investment-IFIX/historico/mais-dados-historicos'
MONTHS = {'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12}

def get(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
    with urlopen(req, timeout=25) as r:
        return r.read().decode('utf-8', errors='replace')

def calculate(points):
    values = sorted(points.items())
    if len(values) < 2:
        raise ValueError('Menos de dois fechamentos')
    (before, old), (day, new) = values[-2:]
    return {'ok': True, 'data': day.isoformat(), 'anterior': before.isoformat(),
            'variacao': round((new / old - 1) * 100, 5), 'cotacao': round(new, 5)}

def yahoo(symbol, limit, host):
    url = 'https://' + host + '/v8/finance/chart/' + quote(symbol, safe='') + '?range=1mo&interval=1d'
    j = json.loads(get(url))['chart']['result'][0]
    zone = ZoneInfo(j['meta'].get('exchangeTimezoneName', 'America/Sao_Paulo'))
    points = {}
    for ts, close in zip(j.get('timestamp', []), j['indicators']['quote'][0]['close']):
        if close is not None:
            day = datetime.fromtimestamp(ts, zone).date()
            if day <= limit:
                points[day] = float(close)
    return calculate(points)

def ifix_advfn(limit):
    html = get(ADVFN)
    points = {}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.I | re.S):
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.I | re.S)
        cells = [unescape(re.sub(r'<[^>]+>', ' ', c)).strip() for c in cells]
        if len(cells) < 2:
            continue
        match = re.search(r'(\d{1,2})\s+(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\s+(\d{4})', cells[0], re.I)
        if not match:
            continue
        try:
            day = datetime(int(match[3]), MONTHS[match[2].lower()], int(match[1])).date()
            close = float(cells[1].replace('.', '').replace(',', '.'))
            if day <= limit and close > 0:
                points[day] = close
        except ValueError:
            continue
    return calculate(points)

def cdi(limit):
    start = limit.replace(day=1)
    url = ('https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json'
           '&dataInicial=' + start.strftime('%d/%m/%Y') + '&dataFinal=' + limit.strftime('%d/%m/%Y'))
    rates = [(datetime.strptime(x['data'], '%d/%m/%Y').date(), float(x['valor'].replace(',', '.')))
             for x in json.loads(get(url))]
    rates = [(d, v) for d, v in rates if start <= d <= limit]
    if not rates:
        raise ValueError('CDI do mes indisponivel')
    total = 1.0
    for _, rate in rates:
        total *= 1 + rate / 100
    return {'ok': True, 'data': max(d for d, _ in rates).isoformat(), 'acumulado': round((total - 1) * 100, 6)}

def main():
    now = datetime.now(TZ)
    limit = now.date() - timedelta(days=1)
    output = {'atualizado': now.isoformat(), 'referencia': limit.isoformat(), 'indicadores': {}}
    for name, symbol in SYMBOLS.items():
        result = None
        errors = []
        for host in ('query1.finance.yahoo.com', 'query2.finance.yahoo.com'):
            try:
                result = yahoo(symbol, limit, host)
                break
            except Exception as exc:
                errors.append(str(exc))
        if name == 'IFIX' and result is None:
            try:
                result = ifix_advfn(limit)
            except Exception as exc:
                errors.append(str(exc))
        output['indicadores'][name] = result or {'ok': False, 'erro': '; '.join(errors)[:200]}
    try:
        output['indicadores']['CDI'] = cdi(limit)
    except Exception as exc:
        output['indicadores']['CDI'] = {'ok': False, 'erro': str(exc)[:200]}
    Path(__file__).with_name('dados.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Atualizacao concluida:', [(k, v.get('data', 'indisponivel')) for k, v in output['indicadores'].items()])

if __name__ == '__main__':
    main()
