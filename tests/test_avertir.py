"""Échecs non bloquants : une panne de données et un bug du code ne disent pas la même chose (revue de décembre 2026, § D3)."""
from thesee import publish


def test_panne_de_donnees_message_inchange(capsys):
    publish.AVERTISSEMENTS.clear()
    publish.avertir("Stress test non calculé", ValueError("pas assez de cours"))
    assert publish.AVERTISSEMENTS == ["Stress test non calculé : pas assez de cours"]
    assert "Traceback" not in capsys.readouterr().out
    publish.AVERTISSEMENTS.clear()


def test_bug_de_programme_nomme_avec_sa_trace(capsys):
    publish.AVERTISSEMENTS.clear()
    try:
        {}["vol"]
    except Exception as e:
        publish.avertir("Volatilité IA non calculée", e)
    assert publish.AVERTISSEMENTS == ["Volatilité IA non calculée : erreur de programme KeyError : 'vol'"]
    sortie = capsys.readouterr().out
    assert "Traceback" in sortie and "test_avertir.py" in sortie
    publish.AVERTISSEMENTS.clear()


def test_sans_exception_le_message_tel_quel():
    publish.AVERTISSEMENTS.clear()
    publish.avertir("Europe : données reçues plus anciennes")
    assert publish.AVERTISSEMENTS == ["Europe : données reçues plus anciennes"]
    publish.AVERTISSEMENTS.clear()
