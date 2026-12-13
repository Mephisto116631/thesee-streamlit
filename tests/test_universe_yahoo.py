"""METHODE § 4.67 : nom et secteur Yahoo pour les titres sans nom ni secteur (Nasdaq-100 hors S&P 500), sans réseau."""
import pandas as pd

from thesee import universe


def test_completer_yahoo():
    df = pd.DataFrame({"symbol": ["ASML", "AAPL", "AZN", "ZZZ", "SPY"],
                       "nom": ["ASML", "Apple Inc.", "AZN", "ZZZ", "SPDR S&P 500 ETF"],
                       "secteur": ["Inconnu", "Information Technology", "Inconnu", "Inconnu", "ETF"]})
    vus = []

    def infos(s):
        vus.append(s)
        return {"ASML": {"nom": "ASML Holding N.V.", "secteur_yahoo": "Technology"},
                "AZN": {"nom": "AstraZeneca PLC", "secteur_yahoo": "Healthcare"},
                "ZZZ": {}}[s]

    out = universe.completer_yahoo(df, infos)
    assert vus == ["ASML", "AZN", "ZZZ"]                               # seulement les titres sans nom ou sans secteur
    par = out.set_index("symbol")
    assert par.loc["ASML", "nom"] == "ASML Holding N.V." and par.loc["ASML", "secteur"] == "Information Technology"
    assert par.loc["AZN", "secteur"] == "Health Care"
    assert par.loc["ZZZ", "nom"] == "ZZZ" and par.loc["ZZZ", "secteur"] == "Inconnu"   # Yahoo muet : inchangé
    assert par.loc["AAPL", "nom"] == "Apple Inc." and par.loc["SPY", "secteur"] == "ETF"
    assert df.loc[0, "nom"] == "ASML"                                    # l'entrée n'est pas modifiée


def test_completer_yahoo_panne():
    df = pd.DataFrame({"symbol": ["ARM"], "nom": ["ARM"], "secteur": ["Inconnu"]})

    def panne(s):
        raise RuntimeError("Yahoo indisponible")

    assert universe.completer_yahoo(df, panne).equals(df)
