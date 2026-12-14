"""Échecs non bloquants : une panne de données et un bug du code ne disent pas la même chose (revue de décembre 2026, § D3)."""
from thesee import publish


def test_panne_de_donnees_message_inchange(capsys):
    publish.avertissements().clear()
    publish.avertir("Stress test non calculé", ValueError("pas assez de cours"))
    assert publish.avertissements() == ["Stress test non calculé : pas assez de cours"]
    assert "Traceback" not in capsys.readouterr().out
    publish.avertissements().clear()


def test_bug_de_programme_nomme_avec_sa_trace(capsys):
    publish.avertissements().clear()
    try:
        {}["vol"]
    except Exception as e:
        publish.avertir("Volatilité IA non calculée", e)
    assert publish.avertissements() == ["Volatilité IA non calculée : erreur de programme KeyError : 'vol'"]
    sortie = capsys.readouterr().out
    assert "Traceback" in sortie and "test_avertir.py" in sortie
    publish.avertissements().clear()


def test_sans_exception_le_message_tel_quel():
    publish.avertissements().clear()
    publish.avertir("Europe : données reçues plus anciennes")
    assert publish.avertissements() == ["Europe : données reçues plus anciennes"]
    publish.avertissements().clear()
