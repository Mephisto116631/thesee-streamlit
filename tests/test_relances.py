"""Pannes réseau passagères (METHODE § 43) : relance avec attente croissante ; les autres erreurs ne sont pas relancées."""
import httpx
import pytest

from thesee import db


@pytest.fixture(autouse=True)
def sans_attente(monkeypatch):
    attentes = []
    monkeypatch.setattr(db.time, "sleep", attentes.append)
    return attentes


def _panne(n, ok="ok", erreur=None):
    erreur = erreur or httpx.ConnectTimeout("_ssl.c:1001: The handshake operation timed out")
    appels = []

    def f():
        appels.append(1)
        if len(appels) <= n:
            raise erreur
        return ok
    return f, appels


def test_relance_apres_panne_passagere(sans_attente):
    f, appels = _panne(2)
    assert db.avec_relances(f) == "ok" and len(appels) == 3
    assert sans_attente == [20.0, 40.0]


def test_abandon_apres_le_dernier_essai(sans_attente):
    f, appels = _panne(10)
    with pytest.raises(httpx.ConnectTimeout):
        db.avec_relances(f, essais=4)
    assert len(appels) == 4 and sans_attente == [20.0, 40.0, 80.0]


def test_autres_erreurs_non_relancees(sans_attente):
    f, appels = _panne(1, erreur=ValueError("requête invalide"))
    with pytest.raises(ValueError):
        db.avec_relances(f)
    assert len(appels) == 1 and sans_attente == []


def test_lecture_paginee_relancee(monkeypatch, sans_attente):
    pages = [[{"a": i} for i in range(db.PAGE_SIZE)], [{"a": -1}]]
    essais = []

    class Req:
        def range(self, debut, fin):
            self.debut = debut
            return self

        def execute(self):
            essais.append(self.debut)
            if len(essais) == 2:                     # la 2e page échoue une fois
                raise httpx.ReadTimeout("lent")
            return type("R", (), {"data": pages[0] if self.debut == 0 else pages[1]})()

    lignes = db._select_all(lambda: Req())
    assert len(lignes) == db.PAGE_SIZE + 1 and essais == [0, db.PAGE_SIZE, db.PAGE_SIZE]
