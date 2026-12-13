# passage.py
# ==============================================================================
# CE QUI APPARTIENT À UN PASSAGE DU CRON (revue de décembre 2026, § D2)
# Avertissements, caches et numéro du passage dans sync_log : autrefois des variables globales de publish, data_pipeline
# et db, vidées à la main. Ils vivent désormais dans un objet `Passage`, ouvert par `nouveau()` et refermé à la fin :
# rien ne peut fuir d'un passage (ou d'un test) au suivant.
# `contextvars` plutôt qu'un paramètre de plus dans chaque fonction : une étape lit `courant()` sans que tous ses
# appelants aient à transmettre l'objet, et deux passages lancés dans deux fils d'exécution ne se mélangent pas.
# ==============================================================================
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class Passage:
    avertissements: list[str] = field(default_factory=list)   # étapes non bloquantes en échec : passage « partiel »
    change_eurusd: Any = None                                  # dollars pour un euro, lus une fois (§ 4.46), None sinon
    historique_long: dict[str, Any] = field(default_factory=dict)   # cours depuis 2005, non stockés (modèles horizon)
    log_id: int | None = None                                  # ligne de sync_log du passage (barre de progression)


_COURANT: ContextVar[Passage] = ContextVar("passage")


def courant() -> Passage:
    """Le passage en cours ; hors d'un `nouveau()` (appel isolé, console), un passage est ouvert pour ce contexte."""
    try:
        return _COURANT.get()
    except LookupError:
        p = Passage()
        _COURANT.set(p)
        return p


@contextmanager
def nouveau() -> Iterator[Passage]:
    """Ouvre un passage neuf ; le précédent est rétabli à la sortie, même en cas d'erreur."""
    p = Passage()
    jeton = _COURANT.set(p)
    try:
        yield p
    finally:
        _COURANT.reset(jeton)
