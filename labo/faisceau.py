# faisceau.py
# ==============================================================================
# FAISCEAU DE SIGNAUX PAR TITRE, MESURÉ (docs/METHODE.md § 4.38)
# L'équivalent des avis d'analystes : cinq signaux connus (momentum, tendance, valorisation, rentabilité, calme), avec
# leur taux de réussite historique et son intervalle de confiance. Constat affiché, jamais utilisé pour choisir le portefeuille.
# ==============================================================================
import numpy as np
import pandas as pd

from thesee import fondamentaux_sec as fsec
from thesee import inference as inf
from thesee import modele_horizon as mh

H = 126                      # 6 mois de bourse
TIERS = 1 / 3
# nom -> (caractéristique, sens favorable, libellé)
SIGNAUX = {
    "momentum": ("mom_12_1", "haut", "Momentum 12 mois"),
    "tendance": ("ecart_mm200", "haut", "Au-dessus de sa moyenne 200 jours"),
    "valorisation": ("fd_rendement_benef", "haut", "Bon marché (bénéfice ÷ cours)"),
    "rentabilite": ("fd_rentabilite", "haut", "Rentable"),
    "calme": ("vol_3m", "bas", "Calme (volatilité 3 mois)"),
}
# Europe (METHODE § 4.47) : pas de comptes SEC, donc les seuls signaux de cours
SIGNAUX_COURS = ("momentum", "tendance", "calme")


def etat(rang: float | None, sens: str) -> str:
    """« favorable », « defavorable » ou « neutre » selon le tiers du classement du jour."""
    if rang is None or not np.isfinite(rang):
        return "neutre"
    r = rang if sens == "haut" else 1 - rang
    return "favorable" if r >= 1 - TIERS else "defavorable" if r <= TIERS else "neutre"


def _taux_par_date(d: pd.DataFrame, masque: pd.Series) -> pd.Series:
    sel = d[masque]
    return sel.groupby("date")["rel"].apply(lambda x: float((x > 0).mean())) if len(sel) else pd.Series(dtype=float)


def stats_signal(data: pd.DataFrame, caract: str, sens: str, pas_jours: int = mh.PAS_ECHANTILLON) -> dict:
    """Taux de réussite (rendement relatif à 6 mois > 0, c'est-à-dire mieux que la médiane) quand le signal est favorable,
    puis défavorable. Intervalle de confiance à 95 % sur la série des taux par date : Student à ν degrés, erreur-type EWC
    (les périodes de 6 mois se chevauchent ; METHODE § 4.82)."""
    d = data.dropna(subset=["rel"])
    if caract not in d:
        return {}
    r = d[caract] if sens == "haut" else 1 - d[caract]
    out = {}
    for nom, masque in (("favorable", r >= 1 - TIERS), ("defavorable", r <= TIERS)):
        t = _taux_par_date(d, masque & d[caract].notna())
        if len(t) < 3:
            continue
        bas, haut, r = inf.intervalle_moyenne(t.values, H / pas_jours)
        m = r["ecart"]
        ecart = float(d.loc[masque & d[caract].notna(), "rel"].median())
        out[nom] = {"taux": m, "ic_bas": bas, "ic_haut": haut, "n_dates": int(len(t)), "n_eff": round(r["n_effectif"], 1),
                    "ecart_median": ecart, "different_du_hasard": bool(bas > 0.5 or haut < 0.5)}
    return out


def mesurer(data: pd.DataFrame, noms=None) -> dict:
    """Statistiques de chaque signal (`noms` : sous-ensemble de SIGNAUX, dans cet ordre ; défaut : tous)."""
    return {nom: {"libelle": lib, "caracteristique": c, "sens": s, **stats_signal(data, c, s)}
            for nom, (c, s, lib) in SIGNAUX.items() if noms is None or nom in noms}


CODES = {"favorable": "F", "defavorable": "D", "neutre": "N"}


def etats_du_jour(aujourdhui: pd.DataFrame, noms=None) -> dict:
    """{symbole: « FNDNF »} : un caractère par signal, dans l'ordre de SIGNAUX (F favorable, D défavorable, N neutre).
    `noms` : sous-ensemble de SIGNAUX (Europe : signaux de cours). Forme compacte : l'appli lit ces états pour tous les titres."""
    sig = [v for k, v in SIGNAUX.items() if noms is None or k in noms]
    out = {}
    for _, l in aujourdhui.iterrows():
        out[l["symbol"]] = "".join(CODES[etat(l.get(c), s)] for c, s, _ in sig)
    return out


def preparer(raw: pd.DataFrame, titres: list[str], composition: pd.DataFrame | None, secteurs: dict | None,
             faits: pd.DataFrame | None, splits: pd.DataFrame | None, actuels: list[str], couverture_min: float | None = None
             ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(historique avec rangs parmi les membres et rendement relatif à 6 mois, rangs du jour parmi les titres actuels)."""
    px, X = mh.caracteristiques(raw, titres, secteurs, derniere_date=True)
    if couverture_min is not None:
        X = mh.filtrer_couverture(X, raw, titres, couverture_min)
    feats = list(mh.FEATURES)
    if faits is not None and len(faits):
        fd = fsec.caracteristiques_fondamentales(faits, px, splits, pd.DatetimeIndex(X["date"].unique()))
        fd["date"] = fd["date"].astype(X["date"].dtype)
        fd["symbol"] = fd["symbol"].astype(X["symbol"].dtype)
        X = X.merge(fd[["date", "symbol"] + fsec.FEATURES_FD], on=["date", "symbol"], how="left")
        feats += fsec.FEATURES_FD
    derniere = X["date"].max()
    # Aujourd'hui : rangs parmi les titres actuels (valeurs SEC manquantes : neutres)
    auj = X[(X["date"] == derniere) & X["symbol"].isin(actuels)].copy()
    for f in feats:
        if f in auj:
            auj[f] = auj[f].rank(pct=True)
    # Historique : rendement futur dividendes compris, rangs recalculés parmi les membres de chaque date
    tr = mh.cours_ajustes(raw, set(titres) | {mh.indice()}).reindex(px.index).ffill(limit=5)
    Y = mh.cible(tr.reindex(columns=px.columns), pd.DatetimeIndex(X["date"].unique()), H, "relatif", None, secteurs)
    data = X.merge(Y[["date", "symbol", "brut"]], on=["date", "symbol"]).dropna(subset=["brut"])
    if composition is not None:
        # Rangs parmi les membres du jour ; une valeur SEC manquante reçoit 0,5, c'est-à-dire « neutre » (ni favorable ni défavorable)
        data = mh.membres_a_date(data, composition, False, feats)
    else:
        data = mh._relatif(data, False)
    return data, auj
