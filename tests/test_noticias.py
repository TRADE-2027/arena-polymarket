from datetime import datetime, timezone, timedelta
from arena import noticias as nt
from arena.api import categorizar

AHORA = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)


def mk(id, pregunta, p=0.3, bid=0.29, ask=0.31, cat_tag=None):
    return {"id": id, "question": pregunta, "description": "Reglas de " + id, "active": True, "closed": False,
            "outcomePrices": f'["{p}", "{1 - p:.3f}"]', "bestBid": bid, "bestAsk": ask,
            "clobTokenIds": '["s", "n"]', "slug": "m-" + id, "feesEnabled": False}


def ev(id, titulo, ms, dias=20, vol=100000, tags=()):
    return {"id": id, "title": titulo, "slug": "e-" + id, "volume24hr": vol,
            "endDate": (AHORA + timedelta(days=dias)).isoformat().replace("+00:00", "Z"),
            "tags": [{"slug": t} for t in tags], "markets": ms}


def test_tema_geopolitica_sin_cambiar_categorias_de_la_arena():
    assert nt.es_tema({"question": "Iran full airspace closure by January?"})
    assert nt.es_tema({"question": "Strait of Hormuz traffic returns to normal?"})
    assert nt.es_tema({"question": "Fed rate cut in January?"})
    assert not nt.es_tema({"question": "Will Bitcoin hit $200k?"})
    assert categorizar({"question": "Will Hollywood writers strikes end?"}) == "otros"   # la arena no cambia
    assert categorizar({"question": "Iran full airspace closure by January?"}) == "otros"


def test_noticia_sin_zona_horaria():
    rss = RSS.replace("Sat, 13 Dec 2026 08:10:00 GMT", "Sat, 13 Dec 2026 08:10:00 -0000")
    n = nt.buscar_noticias("x", AHORA, sesion=Ses(rss))
    assert [x["fuente"] for x in n] == ["AP", "Reuters"]


def test_universo_filtra():
    eventos = [
        ev("e1", "Iran airspace closure", [mk("a", "Iran full airspace closure by January 31?")], vol=500000),
        ev("e2", "Bitcoin price", [mk("b", "Will Bitcoin hit $200k by December?")], vol=900000),
        ev("e3", "Lakers vs Celtics", [mk("c", "Lakers vs Celtics")], vol=800000, tags=["sports"]),
        ev("e4", "Presidential Election Winner 2028", [mk("d", "Will JD Vance win the 2028 presidential election?")],
           dias=700, vol=700000),
        ev("e5", "Fed decision", [mk("f", "Fed rate cut in January?", bid=None, ask=None)], vol=600000),
        ev("e6", "Venezuela leader", [mk(f"v{i}", f"Will candidate {i} be Venezuela president?", p=0.1 * (i + 1))
                                      for i in range(5)], vol=400000),
        ev("e7", "Elon tweets", [mk("t", "Elon Musk # tweets December 8-15?")], vol=300000),
    ]
    u = nt.universo(eventos, AHORA)
    ids = [x["mercado_id"] for x in u]
    assert ids[0] == "a"
    assert {"b", "c", "d", "f", "t"}.isdisjoint(ids)
    assert sorted(i for i in ids if i.startswith("v")) == ["v2", "v3", "v4"]     # las 3 más probables
    assert {"mercado_id", "evento", "pregunta", "reglas", "precio_si", "bid", "ask", "volumen24h", "fin", "tasa", "url"} <= set(u[0])
    assert u[0]["url"] == "https://polymarket.com/event/e-e1"


def test_es_circular():
    assert nt.es_circular("Polymarket Odds Today: Iran Airspace, OpenAI IPO")
    assert nt.es_circular("Kalshi traders bet on Fed cut")
    assert nt.es_circular("Betting odds shift on Venezuela")
    assert not nt.es_circular("Iran closes airspace after strikes")


RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Iran closes airspace - Reuters</title><link>https://n/1</link><pubDate>Sat, 13 Dec 2026 05:43:00 GMT</pubDate><source url="https://reuters.com">Reuters</source></item>
<item><title>Polymarket Odds Today: Iran - RG.org</title><link>https://n/2</link><pubDate>Sat, 13 Dec 2026 06:00:00 GMT</pubDate><source url="https://rg.org">RG.org</source></item>
<item><title>Flights rerouted over Gulf - AP</title><link>https://n/3</link><pubDate>Sat, 13 Dec 2026 08:10:00 GMT</pubDate><source url="https://ap.org">AP</source></item>
<item><title>Old story - BBC</title><link>https://n/4</link><pubDate>Mon, 01 Dec 2026 08:10:00 GMT</pubDate><source url="https://bbc.com">BBC</source></item>
</channel></rss>"""


class R:
    def __init__(self, texto, code=200):
        self.text, self.status_code = texto, code


class Ses:
    def __init__(self, texto, code=200):
        self.texto, self.code, self.urls = texto, code, []

    def get(self, url, params=None, timeout=None):
        self.urls.append(url)
        return R(self.texto, self.code)


def test_noticias_parsea_rss():
    s = Ses(RSS)
    n = nt.buscar_noticias("Iran airspace closure", AHORA, sesion=s)
    assert [x["fuente"] for x in n] == ["AP", "Reuters"]          # más reciente primero, sin circular ni viejas
    assert n[0]["hora_iso"].startswith("2026-12-13T08:10") and n[0]["url"] == "https://n/3"
    assert n[1]["titulo"] == "Iran closes airspace"               # sin el " - Fuente" final
    assert "news.google.com" in s.urls[0]


def test_noticias_rss_roto():
    assert nt.buscar_noticias("x", AHORA, sesion=Ses("<rss><channel><item>")) == []
    assert nt.buscar_noticias("x", AHORA, sesion=Ses("", code=503)) == []


def test_consulta_de():
    q = nt.consulta_de("Will Iran have a full airspace closure by January 31, 2027?")
    assert q.lower().startswith("iran") and "2027" not in q and "?" not in q and len(q.split()) <= 8
