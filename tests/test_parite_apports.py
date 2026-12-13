"""Règle des apports : même calcul au laboratoire et dans l'appli (revue de décembre 2026, § D4).

Les cas et leurs montants attendus sont dans `mobile/src/fixtures/apports-cas.json`, relu aussi par `fiscal.test.ts` : si l'un
des deux calculs change, l'un des deux tests casse.
"""
import json
from pathlib import Path

import pytest

from labo import backtest_risque as bt

CAS = json.loads((Path(__file__).resolve().parent.parent / "mobile" / "src" / "fixtures" / "apports-cas.json")
                 .read_text(encoding="utf-8"))["cas"]


@pytest.mark.parametrize("c", CAS, ids=[c["nom"] for c in CAS])
def test_achats_argent_neuf_comme_l_appli(c):
    r = bt.achats_argent_neuf(c["detenu"], c["cible"], c["apport"], c["n_lignes"])
    obtenu = {k: v for k, v in r.items() if v > 0.005}
    assert obtenu.keys() == c["attendu"].keys()
    for k, v in c["attendu"].items():
        assert obtenu[k] == pytest.approx(v, abs=1e-5)
