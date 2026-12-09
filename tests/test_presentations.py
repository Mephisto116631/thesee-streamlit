"""Présentation des entreprises (docs/UX_2026-12.md § 35), sans réseau."""
from io import StringIO

import pandas as pd

import presentations as pr


def test_resumer_deux_phrases_sans_parentheses():
    t = ("Apple Inc. (prononcé [ˈæpəl]) est une entreprise multinationale américaine qui conçoit des produits électroniques. "
         "Elle a été fondée en 1976 (à Cupertino) par Steve Jobs. Son siège est à Cupertino. Elle emploie beaucoup de monde.")
    r = pr.resumer(t)
    assert r == ("Apple Inc. est une entreprise multinationale américaine qui conçoit des produits électroniques. "
                 "Elle a été fondée en 1976 par Steve Jobs.")
    long = "Mot " * 200 + "fin."
    r2 = pr.resumer(long)
    assert len(r2) <= pr.MAX_CAR + 1 and r2.endswith("…")


def test_titre_lien():
    assert pr.titre_lien(("Apple Inc.", "/wiki/Apple_Inc.")) == "Apple Inc."
    assert pr.titre_lien(("x", "/wiki/L%27Or%C3%A9al")) == "L'Oréal"
    assert pr.titre_lien(("3M", "https://en.wikipedia.org/wiki/3M")) == "3M"            # lien complet (pages réelles)
    assert pr.titre_lien(("x", "//en.wikipedia.org/wiki/Elisa_(company)#Histoire")) == "Elisa (company)"
    assert pr.titre_lien(("x", "https://fr.wikipedia.org/wiki/Accor")) is None          # autre langue : pas un titre anglais
    assert pr.titre_lien(("x", "/w/index.php?title=Inconnue&action=edit&redlink=1")) is None
    assert pr.titre_lien(("x", "https://en.wikipedia.org/wiki/File:Logo.svg")) is None
    assert pr.titre_lien(("x", "/wiki/File:Logo.svg")) is None
    assert pr.titre_lien(("x", "https://www.nyse.com/quote/AAPL")) is None
    assert pr.titre_lien("texte seul") is None


def _html(lignes, entetes=("Symbol", "Security", "GICS Sector")):
    corps = "".join(f"<tr><td><a href='https://nyse.com/{s}'>{s}</a></td><td><a href='/wiki/{t.replace(' ', '_')}'>{n}</a></td>"
                    f"<td>Tech</td></tr>" for s, n, t in lignes)
    return f"<table><tr>{''.join(f'<th>{e}</th>' for e in entetes)}</tr>{corps}</table>"


def test_liens_tables():
    tables = pd.read_html(StringIO(_html([("AAPL", "Apple Inc.", "Apple Inc."), ("BRK.B", "Berkshire", "Berkshire Hathaway")])),
                          extract_links="body")
    l = pr.liens_tables(tables, n_min=1)
    assert ("AAPL", "Apple Inc.", "Apple Inc.") in l and ("BRK.B", "Berkshire", "Berkshire Hathaway") in l
    # Le tableau des entrées et sorties (deux lignes d'en-tête) est ignoré : un ancien titre ne prend pas un symbole repris.
    histo = ("<table><tr><th>Date</th><th colspan='2'>Added</th></tr><tr><th>Date</th><th>Ticker</th><th>Security</th></tr>"
             "<tr><td>2020</td><td>AAPL</td><td><a href='/wiki/Ancienne_Apple'>Ancienne</a></td></tr></table>")
    assert pr.liens_tables(pd.read_html(StringIO(histo), extract_links="body"), n_min=1) == []


def test_associer_eu_par_ticker_puis_par_nom():
    univers = pd.DataFrame({"symbol": ["MC.PA", "OR.PA", "SAN.MC"], "nom": ["LVMH Moët Hennessy", "L'Oréal S.A.", "Santander"]})
    lignes = [("EPA: MC", "LVMH", "LVMH"), ("", "L'Oréal", "L'Oréal")]
    assert pr.associer_eu(lignes, ".PA", univers) == {"MC.PA": "LVMH", "OR.PA": "L'Oréal"}


class _Rep:
    def __init__(self, j=None, text=""):
        self._j, self.text, self.status_code = j, text, 200

    def json(self):
        return self._j


def test_titres_fr_et_extraits_suivent_les_redirections(monkeypatch):
    def faux_get(url, params=None, headers=None, timeout=None):
        if "en.wikipedia" in url and params["prop"] == "langlinks":
            return _Rep({"query": {"normalized": [{"from": "Apple_Inc.", "to": "Apple Inc."}],
                                   "redirects": [{"from": "Alphabet", "to": "Alphabet Inc."}],
                                   "pages": [{"title": "Apple Inc.", "langlinks": [{"lang": "fr", "title": "Apple"}]},
                                             {"title": "Alphabet Inc.", "langlinks": [{"lang": "fr", "title": "Alphabet (entreprise)"}]},
                                             {"title": "Sans FR"}]}})
        if params["prop"] == "extracts":
            return _Rep({"query": {"pages": [{"title": "Apple", "extract": "Apple est une entreprise américaine."},
                                             {"title": "Alphabet (entreprise)", "extract": ""}]}})
        raise AssertionError(url)

    monkeypatch.setattr(pr.requests, "get", faux_get)
    monkeypatch.setattr(pr, "PAUSE", 0)
    fr = pr.titres_fr(["Apple_Inc.", "Alphabet", "Sans FR"])
    assert fr == {"Apple_Inc.": "Apple", "Alphabet": "Alphabet (entreprise)"}
    ex = pr.extraits(["Apple", "Alphabet (entreprise)"], "fr")
    assert ex == {"Apple": ("Apple", "Apple est une entreprise américaine.")}   # extrait vide : ignoré


def test_construire(monkeypatch):
    monkeypatch.setattr(pr, "liens_symboles", lambda: {"AAPL": "Apple Inc.", "ZZZ": "Zed Corp", "XLK": "Ignoré", "SAP.DE": "SAP"})
    monkeypatch.setattr(pr, "titres_fr", lambda t: {"Apple Inc.": "Apple", "SAP": "SAP (entreprise)"})

    def faux_ext(titres, lang):
        base = {"fr": {"Apple": ("Apple", "Apple est une entreprise américaine qui fabrique des iPhone. Fondée en 1976. Autre.")},
                "en": {"Zed Corp": ("Zed Corp", "Zed Corp is an American company making zeds for everyone in the world.")}}
        return {t: base[lang][t] for t in titres if t in base[lang]}

    monkeypatch.setattr(pr, "extraits", faux_ext)
    lignes, compte = pr.construire()
    par = {x["symbol"]: x for x in lignes}
    assert par["AAPL"]["langue"] == "fr" and par["AAPL"]["url"] == "https://fr.wikipedia.org/wiki/Apple"
    assert par["AAPL"]["texte"] == "Apple est une entreprise américaine qui fabrique des iPhone. Fondée en 1976."
    assert par["ZZZ"]["langue"] == "en"
    assert par["XLK"]["source"] == "thesee" and "Tech" not in par["XLK"]["texte"] and "technologies" in par["XLK"]["texte"]
    assert "SAP.DE" not in par                                   # page française trouvée mais sans texte : pas de présentation
    assert compte == {"fr": 1, "en": 1, "sans": 1, "etf": len(pr.ETF_FR)}
