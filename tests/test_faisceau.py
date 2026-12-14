"""Faisceau de signaux par titre, mesuré (docs/METHODE.md § 4.38)."""
import numpy as np
import pandas as pd

from labo import faisceau as fa
from thesee import inference as inf


def _donnees(lien: float, n_dates=120, n_titres=60, seed=0):
    """Rangs du jour et rendement relatif à 6 mois ; `lien` > 0 : le momentum annonce un peu le rendement."""
    rng = np.random.default_rng(seed)
    lignes = []
    for k, d in enumerate(pd.bdate_range("2010-01-01", periods=n_dates, freq="W-FRI")):
        r = rng.random(n_titres)
        rel = lien * (r - 0.5) + rng.normal(0, 0.1, n_titres)
        for i in range(n_titres):
            lignes.append({"date": d, "symbol": f"S{i}", "mom_12_1": r[i], "ecart_mm200": rng.random(), "vol_3m": rng.random(),
                           "fd_rendement_benef": 0.5, "fd_rentabilite": 0.5, "rel": rel[i] - np.median(rel)})
    return pd.DataFrame(lignes)


def test_etat_par_tiers_et_sens():
    assert fa.etat(0.9, "haut") == "favorable" and fa.etat(0.1, "haut") == "defavorable" and fa.etat(0.5, "haut") == "neutre"
    assert fa.etat(0.1, "bas") == "favorable" and fa.etat(0.9, "bas") == "defavorable"
    assert fa.etat(None, "haut") == "neutre" and fa.etat(float("nan"), "bas") == "neutre"


def test_signal_informatif_detecte_et_hasard_non():
    s = fa.mesurer(_donnees(lien=0.2))
    f, d = s["momentum"]["favorable"], s["momentum"]["defavorable"]
    assert f["taux"] > 0.6 and d["taux"] < 0.4 and f["different_du_hasard"]
    assert f["ic_bas"] < f["taux"] < f["ic_haut"]
    assert f["n_eff"] == inf.nu_ewc(120, 126 / 5) + 1          # ν + 1 (§ 4.82)
    t = s["tendance"]["favorable"]                                  # signal au hasard
    assert t["ic_bas"] < 0.5 < t["ic_haut"] and not t["different_du_hasard"]
    # Valeurs SEC toutes neutres (0,5) : aucun cas favorable ni défavorable, pas de statistique
    assert "favorable" not in s["valorisation"]


def test_etats_du_jour_compacts():
    auj = pd.DataFrame([{"symbol": "AAA", "mom_12_1": 0.9, "ecart_mm200": 0.5, "fd_rendement_benef": np.nan,
                         "fd_rentabilite": 0.1, "vol_3m": 0.05}])
    assert fa.etats_du_jour(auj) == {"AAA": "FNNDF"}
    assert list(fa.SIGNAUX) == ["momentum", "tendance", "valorisation", "rentabilite", "calme"]


def test_preparer_de_bout_en_bout():
    from test_biais import _cours
    raw, syms, compo = _cours()
    data, auj = fa.preparer(raw, syms, compo, None, None, None, syms)
    assert {"rel", "mom_12_1", "vol_3m"} <= set(data.columns) and len(data) > 0
    assert set(auj["symbol"]) <= set(syms) and auj["mom_12_1"].between(0, 1).all()
    s = fa.mesurer(data)
    assert "favorable" in s["momentum"] and 0 <= s["momentum"]["favorable"]["taux"] <= 1
    assert all(len(v) == 5 for v in fa.etats_du_jour(auj).values())
