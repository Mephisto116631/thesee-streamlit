"""Thésée, production : ce que le cron calcule et publie (revue de décembre 2026, § D1).

Lancement : `python -m thesee.cron_sync` (calcul quotidien), `python -m thesee.presentations`.
Règle : aucun module de ce dossier n'importe `labo` (vérifié par ruff, règle TID251, et par tests/test_frontiere_labo.py).
Modifier un examen du laboratoire ne peut donc pas changer le conseil publié.
"""
