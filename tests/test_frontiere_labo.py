"""Frontière production / laboratoire (revue de décembre 2026, § D1).

La production est le dossier `thesee/` (ce que le cron et les présentations exécutent) ; le laboratoire est `labo/`.
La production ne doit jamais importer le laboratoire, même dans une fonction : modifier un examen ne doit pas pouvoir
changer le conseil publié. Le laboratoire, lui, peut importer la production (c'est ainsi qu'il teste le même code,
METHODE § 4.20). La même règle est vérifiée par ruff (TID251, ruff.toml).
"""
import ast
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def _imports(fichier: Path) -> set[str]:
    noms = set()
    for n in ast.walk(ast.parse(fichier.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            noms |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                raise AssertionError(f"{fichier.name} : import relatif ; écrire `from thesee import ...`")
            noms.add(n.module or "")
    return noms


def test_la_production_n_importe_pas_le_laboratoire():
    fautes = {f.name: sorted(m for m in _imports(f) if m.split(".")[0] == "labo")
              for f in (RACINE / "thesee").glob("*.py")}
    fautes = {k: v for k, v in fautes.items() if v}
    assert not fautes, f"modules de production qui importent le laboratoire : {fautes}"


def test_plus_aucun_module_a_la_racine():
    # Un nouveau module posé à la racine échapperait à la règle : il doit aller dans thesee/ ou labo/.
    assert not sorted(p.name for p in RACINE.glob("*.py"))


def test_le_cron_ne_charge_aucun_module_du_laboratoire():
    import subprocess
    import sys
    code = ("import sys; import thesee.cron_sync, thesee.presentations; "
            "print(sorted(m for m in sys.modules if m.split('.')[0] == 'labo'))")
    sortie = subprocess.run([sys.executable, "-c", code], cwd=RACINE, capture_output=True, text=True, check=True)
    assert sortie.stdout.strip() == "[]"


def test_har_est_en_production_et_partage_avec_le_labo():
    from labo import examen_risque as ex
    from thesee import har
    assert ex.har_entrees is har.har_entrees and ex.nettoyer is har.nettoyer and ex.preparer is har.preparer
