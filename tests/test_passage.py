"""État d'un passage et marché du calcul (revue de décembre 2026, § D2) : plus aucune variable globale réécrite."""
import threading

import pytest

from thesee import cron_sync
from thesee import data_pipeline as dp
from thesee import db
from thesee import marches
from thesee import modele_horizon as mh
from thesee import passage
from thesee import publish
from thesee.marches import EU, US


def test_plus_de_variables_globales_de_passage():
    for module, nom in [(mh, "INDICE"), (mh, "indice_marche"), (publish, "AVERTISSEMENTS"),
                        (publish, "_CHANGE_DU_PASSAGE"), (dp, "_HISTORIQUE_LONG"), (db, "_LOG_ID")]:
        assert not hasattr(module, nom), f"{module.__name__}.{nom} est revenu"


def test_un_passage_neuf_ne_voit_rien_du_precedent():
    publish.avertir("étape A en échec")
    passage.courant().historique_long["market_data"] = "cours"
    with passage.nouveau() as p:
        assert p.avertissements == [] and dp.historique_long() is None and p.change_eurusd is None
        publish.avertir("étape B en échec")
        assert publish.avertissements() == ["étape B en échec"]
    assert publish.avertissements() == ["étape A en échec"]          # le passage précédent est rétabli
    assert dp.historique_long() == "cours"


def test_le_cron_ouvre_un_passage_et_y_range_sa_ligne_de_sync_log(monkeypatch):
    vus = {}
    monkeypatch.setattr(db, "sync_log_start", lambda: setattr(passage.courant(), "log_id", 7) or 7)

    def main(log_id):
        publish.avertir("dans le passage du cron")
        vus.update(log_id=log_id, courant=passage.courant().log_id, avert=list(publish.avertissements()))
    monkeypatch.setattr(cron_sync, "main", main)
    publish.avertir("avant le cron")
    cron_sync.lancer()
    assert vus == {"log_id": 7, "courant": 7, "avert": ["dans le passage du cron"]}
    assert publish.avertissements() == ["avant le cron"] and passage.courant().log_id is None


def test_progression_sans_passage_enregistre_ne_touche_pas_a_supabase(monkeypatch):
    monkeypatch.setattr(db, "get_client", lambda: pytest.fail("aucun appel attendu"))
    db.progression(50, "étape")                                       # log_id None : rien


def test_le_marche_est_retabli_meme_en_cas_d_erreur():
    assert marches.courant() is US and mh.indice() == "SPY"
    with pytest.raises(RuntimeError):
        with marches.sur_le_marche(EU):
            assert mh.indice() == "EXSI.DE"
            raise RuntimeError("panne au milieu du passage européen")
    assert mh.indice() == "SPY"


def test_un_calcul_dans_un_autre_fil_garde_son_marche():
    vus, pret, fin = {}, threading.Event(), threading.Event()

    def europe():
        with marches.sur_le_marche(EU):
            pret.set()
            fin.wait(5)
            vus["fil"] = mh.indice()
    t = threading.Thread(target=europe)
    t.start()
    pret.wait(5)
    vus["principal"] = mh.indice()          # pendant que l'autre fil calcule l'Europe
    fin.set()
    t.join()
    assert vus == {"principal": "SPY", "fil": "EXSI.DE"}
