"""Complementa apenas o CDI de dados.json, sem alterar os demais indicadores."""
import json
import re
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = 'https://www.portaldefinancas.com/juros/cdi/diaria/{ano}'
ARQUIVO = Path(__file__).with_name('dados.json')

class Tabelas(HTMLParser):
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
    def handle_data(self, data):
        if self.celula is not None:
            self.celula.append(data)
    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.celula is not None:
            self.linha.append(' '.join(''.join(self.celula).split()))
            self.celula = None
        elif tag == 'tr' and self.linha is not None:
            self.linhas.append(self.linha)
            self.linha = None

def buscar(ano, limite):
    req = Request(URL.format(ano=ano), headers={
        'User-Agent': 'Mozilla/5.0 (compatible; PainelFinanceiro/1.0)',
        'Accept': 'text/html,application/xhtml+xml',
    })
    with urlopen(req, timeout=25) as resposta:
        pagina = resposta.read().decode('utf-8', errors='replace')
    parser = Tabelas()
    parser.feed(pagina)
    resultados = []
    for linha in parser.linhas:
        if len(linha) < 4 or not re.fullmatch(r'\d{2}/\d{2}/\d{4}', linha[0]):
            continue
        try:
            dia = datetime.strptime(linha[0], '%d/%m/%Y').date()
            acumulado = float(linha[3].replace('.', '').replace(',', '.').replace('%', ''))
            if dia.year == ano and dia <= limite and 0 <= acumulado < 10:
                resultados.append((dia, acumulado))
        except ValueError:
            continue
    if not resultados:
        raise ValueError('Nenhuma linha diaria valida na tabela do Portal de Financas')
    return max(resultados)

def main():
    if not ARQUIVO.exists():
        print('CDI extra: dados.json nao encontrado; nada alterado')
        return
    dados = json.loads(ARQUIVO.read_text(encoding='utf-8'))
    hoje = datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    limite = hoje - timedelta(days=1)
    atual = dados.setdefault('indicadores', {}).get('CDI', {})
    atual_dia = date.min
    if atual.get('ok') and atual.get('data'):
        try:
            atual_dia = date.fromisoformat(atual['data'])
        except ValueError:
            pass
    candidatos = []
    for ano in {limite.year, hoje.year}:
        try:
            candidatos.append(buscar(ano, limite))
        except Exception as erro:
            print(f'CDI extra: falha ao consultar {ano}: {erro}')
    if not candidatos:
        print('CDI extra: fonte alternativa indisponivel; CDI original preservado')
        return
    dia, valor = max(candidatos)
    if dia > atual_dia:
        dados['indicadores']['CDI'] = {
            'ok': True, 'data': dia.isoformat(),
            'acumulado': round(valor, 6), 'fonte': 'Portal de Financas',
        }
        ARQUIVO.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'CDI extra: atualizado para {dia}: {valor:.4f}%')
    else:
        print(f'CDI extra: mantido dado existente de {atual_dia}; Portal ate {dia}')

if __name__ == '__main__':
    try:
        main()
    except Exception as erro:
        print(f'CDI extra: erro inesperado: {erro}; dados originais preservados')
