"""Journal du cron (revue de décembre 2026, § D3) : le module `logging`, avec la même sortie qu'avant.

Chaque message garde son préfixe ([CRON], [PUBLISH], [EUROPE]…) et s'écrit tel quel, sans date ni niveau ajoutés : le journal
de GitHub Actions horodate déjà chaque ligne. Ce que `logging` apporte :
- un niveau par message : `log.info` (déroulé), `log.warning` (échec non bloquant, préfixe [WARN]), `log.error` (passage arrêté) ;
- un réglage sans toucher au code : THESEE_JOURNAL=WARNING n'écrit plus que les avertissements et les erreurs ;
- les erreurs vont sur la sortie d'erreur, le reste sur la sortie standard.
Le flux est lu au moment de chaque message (et non à l'import), pour que les redirections et `capsys` des tests le voient.
"""
import logging
import os
import sys


class _Sortie(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            flux = sys.stderr if record.levelno >= logging.ERROR else sys.stdout
            flux.write(self.format(record) + "\n")
            flux.flush()
        except Exception:  # pragma: no cover - comme logging.StreamHandler
            self.handleError(record)


log = logging.getLogger("thesee")
if not any(h.get_name() == "thesee-sortie" for h in log.handlers):   # une seule sortie, même après un rechargement du module
    _h = _Sortie()
    _h.set_name("thesee-sortie")
    _h.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_h)
    log.propagate = False
log.setLevel(os.environ.get("THESEE_JOURNAL", "INFO").upper())
