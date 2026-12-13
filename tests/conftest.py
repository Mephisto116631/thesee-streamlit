"""Tests hermétiques (revue de décembre 2026, § D5) : aucun test ne doit joindre Internet.

Un test qui touche le réseau est lent, instable, et peut passer en local puis échouer en CI (ou l'inverse). Deux verrous :
- toute connexion sortante (hors machine locale) lève une erreur explicite ;
- yfinance est coupé à la source : il passe par curl_cffi, que le premier verrou ne voit pas.

Un test qui a besoin de données de marché les simule (monkeypatch) ; ces verrous ne servent qu'à le rappeler.
"""
import socket

import pytest

_CONNECT = socket.socket.connect
_LOCAL = {"127.0.0.1", "::1", "localhost"}


class ReseauInterdit(RuntimeError):
    pass


def _connect_local(self, adresse, *a, **k):
    if self.family == getattr(socket, "AF_UNIX", None) or (isinstance(adresse, tuple) and adresse[0] in _LOCAL):
        return _CONNECT(self, adresse, *a, **k)
    raise ReseauInterdit(f"réseau interdit dans les tests : connexion à {adresse}")


def _yfinance_coupe(*a, **k):
    raise ReseauInterdit("réseau interdit dans les tests : yfinance doit être simulé")


@pytest.fixture(autouse=True)
def _sans_reseau(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _connect_local)
    try:
        import yfinance as yf
    except ImportError:          # yfinance absent : rien à couper
        return
    for nom in ("download", "Ticker", "Tickers"):
        monkeypatch.setattr(yf, nom, _yfinance_coupe)


@pytest.fixture(autouse=True)
def _passage_neuf():
    """Chaque test a son propre passage (avertissements, caches) : rien ne fuit d'un test à l'autre (revue § D2)."""
    from thesee import passage
    with passage.nouveau() as p:
        yield p
