"""Journal du cron (revue § D3) : même sortie qu'avec print, niveaux en plus."""
import importlib
import logging

from thesee import journal


def test_info_et_avertissement_sur_la_sortie_standard(capsys):
    journal.log.info("[TEST] déroulé")
    journal.log.warning("[TEST][WARN] échec non bloquant")
    sortie = capsys.readouterr()
    assert sortie.out == "[TEST] déroulé\n[TEST][WARN] échec non bloquant\n"   # message brut, sans date ni niveau
    assert sortie.err == ""


def test_erreur_sur_la_sortie_d_erreur(capsys):
    journal.log.error("[TEST] arrêt")
    sortie = capsys.readouterr()
    assert sortie.err == "[TEST] arrêt\n" and sortie.out == ""


def test_niveau_reglable(monkeypatch, capsys):
    monkeypatch.setenv("THESEE_JOURNAL", "WARNING")
    importlib.reload(journal)
    try:
        journal.log.info("caché")
        journal.log.warning("visible")
        assert capsys.readouterr().out == "visible\n"
        assert [h.get_name() for h in journal.log.handlers].count("thesee-sortie") == 1         # pas de double sortie après un rechargement
    finally:
        monkeypatch.delenv("THESEE_JOURNAL")
        importlib.reload(journal)
    assert journal.log.level == logging.INFO
