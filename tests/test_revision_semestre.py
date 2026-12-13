"""METHODE § 4.51 : une liste de moins de 3 mois au changement de semestre n'est pas revue."""
from types import SimpleNamespace

import pytest

from thesee import publish


@pytest.mark.parametrize("d, couvert", [
    ("2026-01-05", (2026, 0)),   # liste de janvier : son propre semestre
    ("2026-07-06", (2026, 1)),   # liste de juillet : son propre semestre
    ("2026-09-30", (2026, 1)),   # plus de 3 mois avant janvier : son propre semestre
    ("2026-10-01", (2027, 0)),   # à partir du 1er octobre : couvre aussi janvier
    ("2026-11-19", (2027, 0)),   # liste américaine
    ("2026-12-03", (2027, 0)),   # liste européenne
    ("2027-04-01", (2027, 1)),   # à partir du 1er avril : couvre aussi juillet
    ("2027-03-31", (2027, 0)),
])
def test_semestre_couvert(d, couvert):
    assert publish.semestre_couvert(d) == couvert


@pytest.mark.parametrize("derniere, marche, due", [
    (None, "2026-12-04", True),             # première liste : toujours figée
    ("2026-12-03", "2026-12-11", False),    # même semestre
    ("2026-12-03", "2027-01-04", False),    # janvier 2027 : la liste de décembre a un mois, elle est gardée
    ("2026-11-19", "2027-01-04", False),    # la liste de novembre a 6 semaines, elle est gardée
    ("2026-11-19", "2027-03-15", False),    # jamais au milieu d'un semestre, même après 3 mois
    ("2026-11-19", "2027-07-01", True),     # juillet 2027 : nouvelle liste (7,5 mois)
    ("2026-07-06", "2027-01-04", True),     # cas ordinaire : liste de juillet revue en janvier
    ("2026-09-30", "2027-01-04", True),     # 3 mois et plus : revue
    ("2027-04-10", "2027-07-05", False),    # liste d'avril gardée en juillet
    ("2027-04-10", "2028-01-03", True),     # ... revue en janvier suivant (9 mois au plus)
])
def test_revision_due(derniere, marche, due):
    assert publish.revision_due(derniere, marche) is due


class _Base:
    def __init__(self, derniere):
        self.derniere = derniere

    def table(self, _nom):
        return self

    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=[{"date": self.derniere}] if self.derniere else [])


@pytest.mark.parametrize("derniere, marche, ecrit", [
    ("2026-12-03", "2027-01-04", False),
    ("2026-11-19", "2027-07-01", True),
    (None, "2026-12-04", True),
])
def test_enregistrer_revision(monkeypatch, capsys, derniere, marche, ecrit):
    ecrits = []
    monkeypatch.setattr(publish.db, "get_client", lambda: _Base(derniere))
    monkeypatch.setattr(publish.db, "upsert_rows", lambda table, lignes, on_conflict=None: ecrits.append((table, lignes)))
    reco = {"univers_facteurs": {"symbols": ["AI.PA"]}, "titres": {}, "methode": "m"}
    assert publish.enregistrer_revision(reco, marche, "revisions_portefeuille_eu") is ecrit
    assert bool(ecrits) is ecrit
    if ecrit:
        assert ecrits[0][1][0]["date"] == marche
    elif derniere:
        assert "le couvre aussi (§ 4.51)" in capsys.readouterr().out
