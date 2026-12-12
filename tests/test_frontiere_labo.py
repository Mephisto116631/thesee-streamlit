"""Frontière production / laboratoire (revue de décembre 2026, § D1).

La production est tout ce que le cron importe à partir de `cron_sync.py`, y compris les imports faits dans une fonction.
Elle ne doit jamais importer un module du laboratoire : modifier un examen ne doit pas pouvoir changer le conseil publié.
Le laboratoire, lui, peut importer la production (c'est ainsi qu'il teste le même code, METHODE § 4.20).
"""
import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
LABORATOIRE = {"experiences", "examen_risque", "backtest_risque", "audit_modeles", "faisceau", "patterns",
               "monte_carlo_verif", "modele_regime"}


def _modules_locaux() -> set[str]:
    return {p.stem for p in RACINE.glob("*.py")}


def _imports(module: str, locaux: set[str]) -> set[str]:
    arbre = ast.parse((RACINE / f"{module}.py").read_text(encoding="utf-8"))
    noms = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            noms |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            noms.add(n.module.split(".")[0])
    return noms & locaux


def modules_de_production(depart: str = "cron_sync") -> dict[str, set[str]]:
    locaux, graphe, pile = _modules_locaux(), {}, [depart]
    while pile:
        m = pile.pop()
        if m not in graphe:
            graphe[m] = _imports(m, locaux)
            pile.extend(graphe[m])
    return graphe


def test_la_production_n_importe_pas_le_laboratoire():
    graphe = modules_de_production()
    fautes = {m: sorted(d & LABORATOIRE) for m, d in graphe.items() if d & LABORATOIRE}
    assert not fautes, f"modules de production qui importent le laboratoire : {fautes}"


def test_les_modules_du_laboratoire_existent():
    # Un module renommé sortirait silencieusement de la liste : la règle ne protégerait plus rien.
    assert LABORATOIRE <= _modules_locaux()


def test_har_est_en_production_et_partage_avec_le_labo():
    import examen_risque as ex
    import har
    assert "har" in modules_de_production()
    assert ex.har_entrees is har.har_entrees and ex.nettoyer is har.nettoyer and ex.preparer is har.preparer
