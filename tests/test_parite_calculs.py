"""Calculs écrits deux fois, en Python et dans l'appli : mêmes cas, mêmes résultats (revue de décembre 2026, § D4).

Chaque fixture de `mobile/src/fixtures/` est relue ici ET par un test vitest de l'appli : si l'un des deux calculs change,
l'un des deux tests casse. Règle des apports : `test_parite_apports.py`.
"""
import json
import math
from pathlib import Path

import pandas as pd
import pytest
from scipy import stats

from labo import backtest_risque as bt
from labo import examen_risque as ex

FIXTURES = Path(__file__).resolve().parent.parent / "mobile" / "src" / "fixtures"


def _cas(nom: str) -> list[dict]:
    return json.loads((FIXTURES / nom).read_text(encoding="utf-8"))["cas"]


IMPOT, EUROS, PROJECTION = _cas("impot-pmp-cas.json"), _cas("risque-euros-cas.json"), _cas("projection-cas.json")


# --- Impôt des ventes, prix de revient moyen pondéré (METHODE § 4.45 ; appli : fiscal.impotVentes) ---------------------
@pytest.mark.parametrize("c", IMPOT, ids=[c["nom"] for c in IMPOT])
def test_plus_values_comme_l_appli(c):
    lignes = {x["symbol"]: x for x in c["lignes"]}
    plus = moins = 0.0
    for v in c["ventes"]:
        if v["symbol"] not in lignes:
            continue
        pv = bt.plus_value_vente(v["montant"], lignes[v["symbol"]]["valeur"], lignes[v["symbol"]]["investi"])
        plus, moins = (plus + pv, moins) if pv >= 0 else (plus, moins - pv)
    a = c["attendu"]
    assert (plus, moins, plus - moins) == pytest.approx((a["plusValues"], a["moinsValues"], a["net"]), abs=1e-6)


@pytest.mark.parametrize("c", IMPOT, ids=[c["nom"] for c in IMPOT])
def test_le_compte_titres_du_backtest_impose_les_memes_ventes(c):
    """Les mêmes ventes rejouées par la classe Fisc du backtest : plus-value nette de l'année, puis impôt au 1er janvier."""
    total = sum(x["valeur"] for x in c["lignes"])
    if total <= 0:
        pytest.skip("portefeuille sans valeur")
    vendu = {v["symbol"]: min(v["montant"], next((x["valeur"] for x in c["lignes"] if x["symbol"] == v["symbol"]), 0.0))
             for v in c["ventes"]}
    apres = total - sum(vendu.values())
    fisc = bt.Fisc(c["taux"])
    fisc.base = {x["symbol"]: float(x["investi"]) for x in c["lignes"] if x["valeur"] > 0}
    w = {x["symbol"]: x["valeur"] / total for x in c["lignes"] if x["valeur"] > 0}
    cible = {s: (p * total - vendu.get(s, 0.0)) / apres for s, p in w.items()} if apres > 0 else {}
    fisc.reequilibrer(w, cible, total, apres)
    assert fisc.realise == pytest.approx(c["attendu"]["net"], abs=1e-6)
    fisc.fin_d_annee("2026-06-30", apres, cible)
    reste, _ = fisc.fin_d_annee("2027-01-02", 1e9, cible)          # valeur assez grande : l'impôt n'est pas plafonné
    assert 1e9 - reste == pytest.approx(c["attendu"]["impot"], abs=1e-6)


# --- Risque vu d'euros (METHODE § 4.43 ; appli : change.vuDEuros) ----------------------------------------------------
@pytest.mark.parametrize("c", EUROS, ids=[c["nom"] for c in EUROS])
def test_risque_vu_d_euros_comme_l_appli(c):
    w, cov = pd.Series(c["poids"]), pd.Series(c["cov"]).reindex(list(c["poids"]))
    assert bt.vol_en_euros(c["vol_usd"], w, cov, c["vol_f"] ** 2) == pytest.approx(c["attendu"]["vol_euros"], abs=1e-6)
    assert float(w @ cov) == pytest.approx(c["attendu"]["effet_cov"], abs=1e-6)


# --- Projection, loi de Student à 5 degrés (METHODE § 4.9, règle 5 ; appli : strategy.projection) ----------------------
@pytest.mark.parametrize("c", PROJECTION, ids=[c["nom"] for c in PROJECTION])
def test_projection_de_reference(c):
    """Les valeurs attendues par l'appli sont bien celles de la loi de Student à 5 degrés (scipy)."""
    k, r, v, T = c["capital"], c["rendement"], c["volatilite"], c["annees"]
    m, s = (math.log(1 + r) - v * v / 2) * T, max(1e-9, v * math.sqrt(T))
    z = stats.t.ppf(1 - (1 - c["confiance"]) / 2, 5)
    a = c["attendu"]
    assert z == pytest.approx(a["z"], abs=1e-6)
    assert (k * math.exp(m - z * s), k * math.exp(m), k * math.exp(m + z * s)) == pytest.approx(
        (a["bas"], a["median"], a["haut"]), abs=1e-4)
    assert stats.t.cdf(-m / s, 5) == pytest.approx(a["probPerte"], abs=1e-6)
    assert stats.t.cdf((m - T * math.log(1 + c["cible"])) / s, 5) == pytest.approx(a["probObjectif"], abs=1e-6)


def test_le_laboratoire_juge_la_fourchette_avec_la_meme_loi():
    """« Mauvais cas 5 % » du laboratoire (§ 4.9, règle 5) = quantile 5 % de la même loi que la projection de l'appli."""
    assert ex.Z_STUDENT5_5PC == pytest.approx(stats.t.ppf(0.05, 5), abs=1e-8)
    z90 = next(c["attendu"]["z"] for c in PROJECTION if c["confiance"] == 0.9)
    assert -ex.Z_STUDENT5_5PC == pytest.approx(z90, abs=1e-6)
