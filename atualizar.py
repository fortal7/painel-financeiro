"""Atualizacao automatica dos indicadores financeiros."""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")

SYMBOLS = {
    "IBOV": "^BVSP",
    "IFIX": "IFIX.SA",
    "Dólar": "BRL=X",
    "S&P 500": "^GSPC"
}

ADVFN_URL = (
    "https://br.advfn.com/bolsa-de-valores/"
    "bovespa/real-estate-investment-IFIX/"
    "historico/mais-dados-historicos"
)

MONTHS = {
    "jan": 1, "fev": 2, "mar": 3,
    "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9,
    "out": 10, "nov": 11, "dez": 12
}


def request(url):

    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/json,*/*"
        }
    )

    with urlopen(req, timeout=25) as response:
        return response.read().decode(
            "utf-8", errors="replace"
        )


def calculate(points):

    points = sorted(points.items())

    if len(points) < 2:
        raise ValueError(
            "Historico insuficiente"
        )

    (d0, p0), (d1, p1) = points[-2:]

    if p0 <= 0:
        raise ValueError(
            "Fechamento anterior invalido"
        )

    variation = (p1 / p0 - 1) * 100

    return {
        "ok": True,
        "data": d1.isoformat(),
        "anterior": d0.isoformat(),
        "variacao": round(variation, 5),
        "cotacao": round(p1, 5)
    }


def yahoo(symbol, limit, host):

    url = (
        "https://" + host
        + "/v8/finance/chart/"
        + quote(symbol, safe="")
        + "?range=1mo&interval=1d"
    )

    data = json.loads(request(url))

    result = data["chart"]["result"][0]

    zone = ZoneInfo(
        result["meta"].get(
            "exchangeTimezoneName",
            "America/Sao_Paulo"
        )
    )

    points = {}

    timestamps = result.get("timestamp", [])

    closes = result[
        "indicators"
    ]["quote"][0]["close"]

    for ts, close in zip(timestamps, closes):

        if close is None:
            continue

        day = datetime.fromtimestamp(
            ts, zone
        ).date()

        if day <= limit:
            points[day] = float(close)

    return calculate(points)


class TableParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):

        if tag == "tr":
            self.row = []

        elif tag in ("td", "th"):
            if self.row is not None:
                self.cell = []

    def handle_data(self, data):

        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):

        if tag in ("td", "th"):
            if self.cell is not None:
                self.row.append(
                    " ".join(
                        "".join(self.cell).split()
                    )
                )
                self.cell = None

        elif tag == "tr":
            if self.row is not None:
                self.rows.append(self.row)
                self.row = None


def ifix_advfn(limit):

    html = request(ADVFN_URL)

    parser = TableParser()
    parser.feed(html)

    points = {}

    for row in parser.rows:

        if len(row) < 2:
            continue

        match = re.fullmatch(
            r"(\d{1,2})\s+"
            r"([A-Za-zçÇ]{3})\s+"
            r"(\d{4})",
            row[0].strip(),
            re.I
        )

        if not match:
            continue

        month = MONTHS.get(
            match.group(2).lower()
        )

        if not month:
            continue

        try:

            day = datetime(
                int(match.group(3)),
                month,
                int(match.group(1))
            ).date()

            price = float(
                row[1]
                .replace(".", "")
                .replace(",", ".")
            )

            if day <= limit and price > 0:
                points[day] = price

        except (ValueError, IndexError):
            continue

    return calculate(points)


def cdi_month(limit):

    start = limit.replace(day=1)

    url = (
        "https://api.bcb.gov.br/dados/"
        "serie/bcdata.sgs.12/dados"
        "?formato=json"
        "&dataInicial="
        + start.strftime("%d/%m/%Y")
        + "&dataFinal="
        + limit.strftime("%d/%m/%Y")
    )

    data = json.loads(request(url))

    rates = []

    for item in data:

        day = datetime.strptime(
            item["data"],
            "%d/%m/%Y"
        ).date()

        rate = float(
            item["valor"].replace(",", ".")
        )

        if start <= day <= limit:
            rates.append((day, rate))

    if not rates:
        raise ValueError(
            "CDI ainda nao publicado"
        )

    accumulated = 1.0

    for day, rate in rates:
        accumulated *= 1 + rate / 100

    return {
        "ok": True,
        "data": max(
            day for day, rate in rates
        ).isoformat(),
        "acumulado": round(
            (accumulated - 1) * 100,
            6
        )
    }


def main():

    now = datetime.now(TZ)

    limit = now.date() - timedelta(days=1)

    output = {
        "atualizado": now.isoformat(),
        "referencia": limit.isoformat(),
      "indicadores": {}
}

for name, symbol in SYMBOLS.items():
    result = None
    errors = []

    for host in [
        "query1.finance.yahoo.com",
        "query2.finance.yahoo.com"
    ]:
        try:
            result = yahoo(symbol, limit, host)
            break
        except Exception as error:
            errors.append(str(error))

    if name == "IFIX" and result is None:
        try:
            result = ifix_advfn(limit)
        except Exception as error:
            errors.append(str(error))

    if result is None:
        result = {
            "ok": False,
            "erro": "; ".join(errors)[:300]
        }

    output["indicadores"][name] = result

try:
    output["indicadores"]["CDI"] = cdi_month(limit)
except Exception as error:
    output["indicadores"]["CDI"] = {
        "ok": False,
        "erro": str(error)[:160]
    }

destination = Path(__file__).with_name("dados.json")

destination.write_text(
    json.dumps(
        output,
        ensure_ascii=False,
        indent=2
    ),
    encoding="utf-8"
)

print("Atualizacao concluida")


if __name__ == "__main__":
    main()
