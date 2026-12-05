"""Univers « Europe · PEA » : fonctions pures de l'outil (docs/METHODE.md § 4.40), sans réseau."""
import pandas as pd

from outils import univers_zone_euro as uz


def test_nettoyer_ticker():
    assert uz.nettoyer_ticker("EPA: AI", ".PA") == "AI.PA"
    assert uz.nettoyer_ticker("AI.PA", ".PA") == "AI.PA"
    assert uz.nettoyer_ticker("ADS [1]", ".DE") == "ADS.DE"
    assert uz.nettoyer_ticker("BIT:A2A", ".MI") == "A2A.MI"
    assert uz.nettoyer_ticker("vow3", ".DE") == "VOW3.DE"
    assert uz.nettoyer_ticker(float("nan"), ".PA") is None
    assert uz.nettoyer_ticker("", ".PA") is None


def test_eligibilite_regle_du_protocole():
    assert uz.eligibilite("France", "EUR")[0]
    assert uz.eligibilite("Luxembourg", "EUR")[0]
    assert not uz.eligibilite("United Kingdom", "EUR")[0]          # Shell, Unilever, RELX : hors UE
    assert not uz.eligibilite("Switzerland", "EUR")[0]
    assert not uz.eligibilite("Sweden", "SEK")[0]                  # autre monnaie
    ok, raison = uz.eligibilite("Switzerland", "EUR", "STMicroelectronics N.V.")
    assert ok and "Pays-Bas" in raison                             # exception écrite au § 4.40


def test_dedoublonner_garde_la_place_la_plus_echangee():
    df = pd.DataFrame({"symbol": ["AIR.PA", "AIR.MC", "MC.PA"], "nom": ["Airbus SE", "Airbus SE.", "LVMH"],
                       "volume_eur": [3e8, 2e7, 9e8]})
    d, notes = uz.dedoublonner(df)
    assert d["symbol"].tolist() == ["AIR.PA", "MC.PA"]
    assert len(notes) == 1 and "AIR.MC" in notes[0]


def test_choisir_table_et_composition():
    bruit = pd.DataFrame({"Year": [2000, 2001], "Points": [1, 2]})
    comp = pd.DataFrame({"Company": [f"Société {i}" for i in range(40)], "Ticker": [f"T{i}" for i in range(40)],
                         "Sector": ["Industrials"] * 40})
    t = uz.choisir_table([bruit, comp])
    assert t is comp
    c = uz.composition([bruit, comp], "CAC 40", ".PA")
    assert len(c) == 40 and c["symbol"].iloc[0] == "T0.PA" and (c["indice"] == "CAC 40").all()


def test_composition_sans_colonne_ticker():
    comp = pd.DataFrame({"Company": [f"Yhtiö {i}" for i in range(25)], "Industry": ["Materials"] * 25})
    c = uz.composition([comp], "OMX Helsinki 25", ".HE")
    assert len(c) == 25 and c["symbol"].isna().all()               # complété par la recherche Yahoo dans le workflow


def test_composition_avec_cases_vides():
    comp = pd.DataFrame({"Company": [f"Société {i}" for i in range(20)] + [float("nan")],
                         "Ticker": [f"T{i}" for i in range(20)] + [float("nan")]})
    c = uz.composition([comp], "PSI", ".LS")
    assert len(c) == 20 and c["symbol"].iloc[-1] == "T19.LS"
