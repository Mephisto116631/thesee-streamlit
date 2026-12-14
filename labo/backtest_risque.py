# backtest_risque.py
# ==============================================================================
# BACKTEST : la volatilité prédite par l'IA améliore-t-elle le portefeuille ?
#
# Chaque mois de 2013 à aujourd'hui, on reconstruit le portefeuille comme l'appli
# (membres du S&P 500 ce jour-là, 3 ans d'historique, au plus 12 lignes, 20 % max
# par ligne, covariance factorielle et optimiseur FISTA de portefeuille.py), avec
# deux bases de candidats possibles :
#   sp500      : tous les membres (méthode de l'appli depuis la PR #25) ;
#   momentum40 : les 40 meilleurs au momentum 12-1 / volatilité (ancienne méthode) ;
# et trois estimations des volatilités :
#   hist_3a : covariance sur 3 ans (ce que fait l'appli aujourd'hui) ;
#   naif_3m : corrélations sur 3 ans, volatilités des 3 derniers mois ;
#   ia      : corrélations sur 3 ans, volatilités prédites par l'IA de risque,
#             réentraînée chaque année sur le passé SEULEMENT.
# Puis on mesure la volatilité RÉELLE du portefeuille le mois suivant.
# Deux portefeuilles : variance minimale (test pur du risque) et Sharpe maximal
# (le portefeuille « Hold » de l'appli).
# ==============================================================================
import bisect

import numpy as np
import pandas as pd

from thesee import modele_horizon as mh
from thesee import modele_risque as mr
from thesee import portefeuille as pf

VARIANTES = ["hist_3a", "naif_3m", "ia"]   # + "hybride" (rang IA, niveaux HAR) sur demande
PORTEFEUILLES = {"variance_min": np.nan, "sharpe_max": None}   # cible passée à pf.optimiser
# Mode « Je limite le risque » de l'appli : le plus rentable sous une volatilité maximale
PORTEFEUILLES_RISQUE = {"risque_12": 0.12, "risque_15": 0.15}
BASES = ["sp500", "momentum40"]
TENUE = 21              # jours de bourse entre deux rééquilibrages
HORIZON_IA = "6m"


def _predictions_ia(data: pd.DataFrame, dates_rebal: list, h: int) -> pd.DataFrame:
    """Rang de volatilité future prédit pour chaque date de rééquilibrage, avec un modèle
    réentraîné chaque 1er janvier sur les seules données connues à ce moment-là."""
    embargo = pd.Timedelta(days=int(h * 7 / 5) + 1)
    sorties = []
    for annee in sorted({pd.Timestamp(d).year for d in dates_rebal}):
        debut = pd.Timestamp(f"{annee}-01-01")
        train = data[data["date"] < debut - embargo]
        cible = data[data["date"].isin([d for d in dates_rebal if pd.Timestamp(d).year == annee])].copy()
        if len(train) < 2000 or cible.empty:
            continue
        config, _ = mh.choisir_config(train, h)
        cible["pred"] = mh._modele(config).fit(train[mh.FEATURES], train["y"]).predict(cible[mh.FEATURES])
        cible["rang_ia"] = cible.groupby("date")["pred"].rank(pct=True)
        sorties.append(cible[["date", "symbol", "rang_ia"]])
    return pd.concat(sorties, ignore_index=True) if sorties else pd.DataFrame(columns=["date", "symbol", "rang_ia"])


def _niveaux_har(data: pd.DataFrame, ret: pd.DataFrame, dates_rebal: list, h: int) -> pd.DataFrame:
    """Niveau de volatilité prévu par HAR à chaque date de rééquilibrage, régression réajustée chaque
    1er janvier sur le passé seulement (cible connue : volatilité réalisée `brut`)."""
    from labo import examen_risque as ex
    entrees = ex.har_entrees(ret)
    dates = pd.DatetimeIndex(sorted(set(pd.to_datetime(data["date"].unique())) | set(pd.to_datetime(dates_rebal))))
    tab = None
    for nom, t in entrees.items():
        s = t.reindex(dates).stack(future_stack=True).rename(nom)
        s.index.names = ["date", "symbol"]
        tab = s.to_frame() if tab is None else tab.join(s)
    tab = tab.reset_index()
    base = data[["date", "symbol", "brut"]].merge(tab, on=["date", "symbol"], how="left")
    embargo = pd.Timedelta(days=int(h * 7 / 5) + 1)
    sorties = []
    for annee in sorted({pd.Timestamp(d).year for d in dates_rebal}):
        train = base[base["date"] < pd.Timestamp(f"{annee}-01-01") - embargo].dropna()
        cible = tab[tab["date"].isin([d for d in dates_rebal if pd.Timestamp(d).year == annee])].copy()
        if len(train) < 2000 or cible.empty:
            continue
        cible["lvl_har"] = ex.har_prevoir(cible, ex.har_ajuster(train))
        sorties.append(cible[["date", "symbol", "lvl_har"]])
    return pd.concat(sorties, ignore_index=True) if sorties else pd.DataFrame(columns=["date", "symbol", "lvl_har"])


def _vol_ia(rangs: pd.Series, vol_3m_membres: pd.Series) -> pd.Series:
    """Rang prédit -> niveau : quantile correspondant de la distribution actuelle des volatilités
    3 mois de tous les membres (garde le niveau de marché du moment, l'IA ne change que l'ordre)."""
    v = np.sort(vol_3m_membres.dropna().values)
    return pd.Series(np.quantile(v, rangs.clip(0, 1).values), index=rangs.index)


def backtest(market_raw: pd.DataFrame, symboles: list[str], composition: pd.DataFrame | None,
             debut: str = "2013-01-01", pas_semaines: int = 4, base: str | list[str] = "momentum40",
             variantes: list[str] | None = None, secteurs: dict | None = None,
             portefeuilles: dict | None = None, garder_poids: bool = False,
             garder_frontieres: bool = False, rf: float | None = None, exclus: dict | None = None,
             n_max_lignes: tuple[int, ...] | None = None) -> pd.DataFrame:
    """`rf` : taux sans risque du CAPM et du ratio de Sharpe (défaut : celui des États-Unis ; Europe : 2 %, METHODE § 4.47).
    `exclus` : {date: titres écartés} pour la base « sp500_sans_detresse » (METHODE § 4.52) ; à chaque date de
    rééquilibrage, on prend la dernière date de `exclus` qui ne la dépasse pas (aucune information future).
    Base « sp500_plafond_secteur » : mêmes titres que « sp500 », au plus pf.PLAFOND_SECTEUR par secteur (`secteurs`, § 4.53).
    Base « sp500_capm_seul » : mêmes titres que « sp500 », rendement attendu sans la part historique (§ 4.79).
    Bases « sp500_blume » et « sp500_lw_cc » : mêmes titres, bêtas de Blume, ou Ledoit-Wolf vers la corrélation constante (§ 4.81).
    Chaque ligne porte aussi `disp_capm` et `disp_hist` : écart-type entre titres de la part CAPM et de la part historique du
    rendement attendu (constat du § 4.79).
    `n_max_lignes` (§ 4.72) : une frontière par nombre maximal de lignes ; les portefeuilles s'appellent alors « {nom}_n{n} »
    (IA entraînée une seule fois). Sans lui : le nombre de l'appli, noms inchangés."""
    rf = pf.RF if rf is None else rf
    variantes = variantes or VARIANTES
    portefeuilles = portefeuilles or PORTEFEUILLES
    bases = [base] if isinstance(base, str) else list(base)   # plusieurs bases : IA entraînée une seule fois
    h = mh.HORIZONS[HORIZON_IA]
    px_tout, X = mh.caracteristiques(market_raw, symboles)
    Y = mr.cible_risque(px_tout, pd.DatetimeIndex(X["date"].unique()), h, "volatilite")
    data = X.merge(Y, on=["date", "symbol"]).dropna(subset=mh.FEATURES + ["y"])
    if composition is not None:
        data = mh.membres_a_date(data, composition)
    # Dates de rééquilibrage : toutes les 4 semaines (les caractéristiques existent à ces dates)
    toutes = sorted(d for d in X["date"].unique() if d >= pd.Timestamp(debut))
    dates_rebal = toutes[::pas_semaines]
    besoin_ia = bool({"ia", "hybride"} & set(variantes))
    preds = _predictions_ia(data, dates_rebal, h) if besoin_ia else pd.DataFrame(columns=["date", "symbol", "rang_ia"])
    har = (_niveaux_har(data, px_tout.pct_change(), dates_rebal, h) if {"hybride", "har"} & set(variantes)
           else pd.DataFrame(columns=["date", "symbol", "lvl_har"]))
    frontieres = {}

    # Rentabilités réalisées dividendes compris (METHODE § 4.28) ; le risque (HAR, IA) reste sur le cours de clôture
    tr = mh.cours_ajustes(market_raw, set(symboles) | {mh.indice()}).reindex(px_tout.index).ffill(limit=5)
    ret = tr.reindex(columns=px_tout.columns).pct_change()
    marche = tr[mh.indice()].pct_change() if mh.indice() in tr else pd.Series(dtype=float)
    lignes = []
    cles_exclus = sorted(exclus) if exclus else []
    for d in dates_rebal:
        membres = data.loc[data["date"] == d, "symbol"].tolist() if composition is not None else list(px_tout.columns)
        membres = pf.une_ligne_par_societe(membres)          # § 4.56 : une société, une seule ligne
        i = px_tout.index.get_loc(d)
        if i < pf.JOURS_ESTIMATION or i + TENUE >= len(px_tout) or len(membres) < 50:
            continue
        passe = ret.iloc[i - pf.JOURS_ESTIMATION + 1:i + 1][membres]
        passe = passe.dropna(axis=1, thresh=int(len(passe) * 0.95)).fillna(0.0)
        vol_3m = ret.iloc[i - 62:i + 1][membres].std() * np.sqrt(pf.JOURS)
        p = preds[preds["date"] == d].set_index("symbol")["rang_ia"]
        if besoin_ia and p.empty:
            continue
        lh = har[har["date"] == d].set_index("symbol")["lvl_har"]
        for base in bases:
            if base == "momentum40":
                # Ancienne présélection : momentum 12-1 / volatilité 1 an
                cand = pf.score_momentum(px_tout.iloc[i - pf.JOURS:i + 1][passe.columns]).index[:pf.N_CANDIDATS].tolist()
            elif base == "sp500_sans_detresse":
                ecartes = exclus_a_date(exclus, cles_exclus, d)
                cand = [s for s in passe.columns if s not in ecartes]
            else:
                cand = list(passe.columns)
            if len(cand) < 10:
                continue
            R = passe[cand]
            p_hist = 0.0 if base == "sp500_capm_seul" else pf.POIDS_HISTORIQUE
            mu, cov_hist = pf.estimations(R, marche.reindex(R.index), rf=rf, poids_historique=p_hist,
                                          beta_blume=base == "sp500_blume",
                                          cible_cov="correlation_constante" if base == "sp500_lw_cc" else "identite")
            b = pf.betas(R, pf.rendements_marche(R, marche.reindex(R.index)))
            disp = {"disp_capm": float((1 - p_hist) * pf.PRIME_RISQUE * np.std(b)),
                    "disp_hist": float(p_hist * np.std(R.mean().values * pf.JOURS))}
            sd_hist = np.sqrt(np.diag(cov_hist))
            corr = cov_hist / np.outer(sd_hist, sd_hist)
            vols = {
                "hist_3a": lambda: sd_hist,
                "naif_3m": lambda: vol_3m.reindex(cand).fillna(pd.Series(sd_hist, index=cand)).values,
                "ia": lambda: _vol_ia(p.reindex(cand).fillna(0.5), vol_3m).values,
                # Hybride : ordre de l'IA, niveaux de HAR (docs/METHODE.md § 4.9)
                "hybride": lambda: _vol_ia(p.reindex(cand).fillna(0.5), lh.reindex(membres).dropna()
                                            if lh.notna().sum() > 20 else vol_3m).values,
                # HAR seul : niveau ET ordre donnés par HAR (repli : volatilité historique si HAR manque)
                "har": lambda: lh.reindex(cand).fillna(pd.Series(sd_hist, index=cand)).values,
            }
            futur = ret.iloc[i + 1:i + TENUE + 1][cand].fillna(0.0)
            plafond = ({"groupes": pf.codes_secteurs(cand, secteurs), "plafond_groupe": pf.PLAFOND_SECTEUR}
                       if base == "sp500_plafond_secteur" else {})
            for variante, n_max in [(v, n) for v in variantes for n in (n_max_lignes or (None,))]:
                sd = vols[variante]()
                B, D = pf.facteurs(corr * np.outer(sd, sd))
                pts = pf.frontiere_lambdas(B, D, mu, rf=rf, **plafond, **({"n_max": n_max} if n_max else {}))
                if not pts:
                    continue
                if garder_frontieres:
                    frontieres[(pd.Timestamp(d), base, variante)] = (
                        list(cand), [{"volatilite": q["volatilite"], "rendement": q["rendement"], "sharpe": q["sharpe"],
                                      "poids": {cand[k]: float(w) for k, w in zip(q["idx"], q["w"] / q["w"].sum())}}
                                     for q in pts])
                for nom_base, cible in portefeuilles.items():
                    nom_pf = f"{nom_base}_n{n_max}" if n_max else nom_base
                    pt = _choisir(pts, cible)
                    wv = np.zeros(len(cand))
                    wv[pt["idx"]] = pt["w"] / pt["w"].sum()
                    r = futur.values @ wv
                    poids_sect = (pd.Series(wv, index=cand).groupby(lambda s: (secteurs or {}).get(s, "?")).sum()
                                  if secteurs else pd.Series(dtype=float))
                    lignes.append({"date": d, "variante": variante, "portefeuille": nom_pf, "base": base,
                                   "n_candidats": len(cand), "vol_reelle": float(r.std() * np.sqrt(pf.JOURS)),
                                   "vol_prevue": float(np.sqrt(pf.variance(B, D, wv))),
                                   "rendement": float(np.prod(1 + r) - 1), "n_lignes": int((wv > 1e-6).sum()),
                                   "poids_secteur_max": float(poids_sect.max()) if len(poids_sect) else None,
                                   "rendement_attendu": float(wv @ mu), **disp,
                                   **({"poids": {cand[k]: float(wv[k]) for k in np.flatnonzero(wv > 1e-6)}}
                                      if garder_poids else {})})
        # Référence : l'indice lui-même (SPY) sur le même mois
        rm = marche.iloc[marche.index.get_indexer([px_tout.index[i]])[0] + 1:][:TENUE].fillna(0.0).values
        if len(rm):
            lignes.append({"date": d, "variante": "indice", "portefeuille": "indice", "base": "sp500",
                           "vol_reelle": float(rm.std() * np.sqrt(pf.JOURS)), "vol_prevue": None,
                           "rendement": float(np.prod(1 + rm) - 1), "n_lignes": 1, "poids_secteur_max": None})
    out = pd.DataFrame(lignes)
    if garder_frontieres:
        out.attrs["frontieres"] = frontieres
    return out


def exclus_a_date(exclus: dict | None, cles: list, d) -> set:
    """Titres écartés à la date d : ceux de la dernière date de `exclus` qui ne dépasse pas d."""
    if not exclus or not cles:
        return set()
    i = bisect.bisect_right(cles, pd.Timestamp(d)) - 1
    return exclus[cles[i]] if i >= 0 else set()


def _choisir(pts: list[dict], cible) -> dict:
    """None : meilleur Sharpe ; nan : variance minimale ; nombre : le plus rentable sous ce risque
    (comme choisirPointRisque dans l'appli), sinon le moins risqué."""
    if cible is None:
        return max(pts, key=lambda q: q["sharpe"])
    if not np.isfinite(cible):
        return min(pts, key=lambda q: q["volatilite"])
    sous = [q for q in pts if q["volatilite"] <= cible]
    return max(sous, key=lambda q: q["rendement"]) if sous else min(pts, key=lambda q: q["volatilite"])


# ------------------------------------------------------------------------------
# Backtest « réel » : frais, rééquilibrage par seuil, promesse de risque, fourchette
# ------------------------------------------------------------------------------
FRAIS_ORDRE = 1.0       # € par ordre (préréglage Trade Republic)
ECART_PRIX = 0.001      # 0,1 % payé sur chaque montant échangé (écart achat / vente)
CAPITAL = 5000.0        # € investis
DERIVE_MAX = 0.05       # on rééquilibre si une ligne s'écarte de plus de 5 pts de sa cible


def frais_et_ordres(poids_avant: dict, poids_cible: dict, capital: float, frais_ordre: float = FRAIS_ORDRE,
                    ecart: float = ECART_PRIX) -> tuple[float, int, float]:
    """(coût en €, nombre d'ordres, rotation) pour passer de poids_avant à poids_cible."""
    titres = set(poids_avant) | set(poids_cible)
    echanges = {s: abs(poids_cible.get(s, 0.0) - poids_avant.get(s, 0.0)) for s in titres}
    ordres = sum(1 for v in echanges.values() if v * capital >= 1.0)
    rotation = sum(echanges.values())
    return ordres * frais_ordre + rotation * capital * ecart, ordres, rotation


SEUIL_LIGNE = 0.25      # entre deux révisions : on ne rééquilibre que si une ligne dépasse 25 % (seuil de l'appli)


def dates_revision(dates, revision_mois: int) -> list:
    """Premières dates de chaque période de révision (1 : chaque mois ; 6 : janvier et juillet ; 12 : janvier)."""
    out, vues = [], set()
    for d in sorted(pd.to_datetime(list(dates))):
        cle = (d.year, (d.month - 1) // revision_mois)
        if cle not in vues:
            vues.add(cle)
            out.append(d)
    return out


def plus_value_vente(montant: float, valeur: float, base: float) -> float:
    """Plus-value (négative : moins-value) réalisée en vendant `montant` d'une ligne de valeur `valeur` et de prix de revient
    `base` (PMP, en valeur) : montant × (1 − base / valeur). Même calcul que l'appli (`fiscal.plusValueVente`), vérifié par
    la fixture commune mobile/src/fixtures/impot-pmp-cas.json (revue de décembre 2026, § D4)."""
    if not valeur > 0 or not montant > 0:
        return 0.0
    return min(montant, valeur) * (1 - base / valeur)


class Fisc:
    """Compte-titres français (METHODE § 4.45) : prix de revient de chaque ligne (PMP, en valeur), plus-values nettes de
    l'année imposées au 31 décembre au taux `taux`, moins-values reportées sur les années suivantes."""

    def __init__(self, taux: float):
        self.taux, self.base, self.annee, self.realise, self.report, self.paye = taux, {}, None, 0.0, 0.0, 0.0

    def reequilibrer(self, w: dict, cible: dict, valeur: float, valeur_apres: float) -> None:
        """Ventes et achats pour passer des poids w (valeur `valeur`) aux poids cible (valeur `valeur_apres`, frais déduits)."""
        for s in set(w) | set(cible):
            v, t = w.get(s, 0.0) * valeur, cible.get(s, 0.0) * valeur_apres
            b = self.base.get(s, 0.0)
            if v > t and v > 0:                                  # vente : plus-value au prorata du prix de revient
                self.realise += plus_value_vente(v - t, v, b)
                b *= t / v
            elif t > v:
                b += t - v
            if t <= 1e-12:
                self.base.pop(s, None)
            else:
                self.base[s] = b

    def _payer(self, valeur: float) -> float:
        net = self.realise - self.report
        self.realise = 0.0
        if net <= 0:
            self.report = -net
            return 0.0
        self.report = 0.0
        du = min(self.taux * net, valeur)
        k = 1 - du / valeur if valeur > 0 else 0.0               # impôt prélevé sur toutes les lignes, sans nouvelle plus-value
        self.base = {s: b * k for s, b in self.base.items()}
        self.paye += du
        return du

    def fin_d_annee(self, jour, valeur: float, w: dict) -> tuple[float, dict]:
        """Au premier jour d'une nouvelle année : impôt sur les plus-values nettes de l'année écoulée."""
        a = pd.Timestamp(jour).year
        if self.annee is None:
            self.annee = a
        if a != self.annee:
            self.annee = a
            valeur -= self._payer(valeur)
        return valeur, w

    def liquider(self, valeur: float, w: dict) -> float:
        """Impôt si tout est vendu au dernier jour (plus-values latentes + celles de l'année en cours, report déduit)."""
        self.realise += sum(w.get(s, 0.0) * valeur - b for s, b in self.base.items())
        net = self.realise - self.report
        return max(0.0, self.taux * net)


LIQUIDITES = "_liquidites"   # argent vendu par un stop (§ 4.58), rémunéré au taux sans risque du jour


def backtest_reel(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str, variante: str = "ia", base: str = "sp500",
                  capital: float = CAPITAL, derive_max: float = DERIVE_MAX, revision_mois: int = 1,
                  seuil_ligne: float = SEUIL_LIGNE, impot: float = 0.0, stop: dict | None = None,
                  rf_jour: pd.Series | None = None, garder_serie: bool = False,
                  impot_dividendes: float = 0.0, px_prix: pd.DataFrame | None = None) -> dict:
    """Rejoue jour par jour un portefeuille du backtest (lignes avec `poids`), frais déduits.
    revision_mois = 1 : on suit chaque nouvelle recommandation (si la composition change ou si une ligne dérive
    de plus de `derive_max`). revision_mois = 6 ou 12 : la cible n'est révisée qu'à ces dates ; entre deux,
    on ne rééquilibre que si une ligne dépasse `seuil_ligne` du portefeuille (comme l'appli).
    impot > 0 : compte-titres (METHODE § 4.45) : prix de revient par ligne (PMP), ventes nettes de l'année imposées au
    31 décembre, moins-values reportées, tout vendu à la fin ; l'impôt est prélevé sur le portefeuille (rendement_net
    compte alors l'impôt payé en route ; rendement_apres_impot, aussi celui de la vente finale).
    stop (METHODE § 4.58, seulement avec revision_mois > 1) : {"type": "titre", "seuil": 0.2} (cours 20 % sous celui de la
    révision), {"type": "titre_vol", "k": 1.0} (k fois la volatilité 1 an du titre à la révision, bornée à [10 %, 60 %]) ou
    {"type": "portefeuille", "seuil": 0.15} (valeur 15 % sous celle de la révision) ou {"type": "titre_tenu", "jours": 10,
    "seuils": {"calme": .., "moyenne": .., "agitee": ..}} (§ 4.59 : cours 10 séances d'affilée sous le seuil de sa classe). Seuil constaté à la clôture, vente à la clôture
    du jour suivant, argent en liquidités (rf_jour : taux quotidien) jusqu'à la révision suivante, jamais racheté avant.
    garder_serie : ajoute `_valeurs` (valeur nette chaque jour, pd.Series) pour les comparaisons ; à retirer avant d'enregistrer.
    impot_dividendes > 0 (§ 4.80) : part de chaque dividende perdue (compte-titres : retenue américaine + prélèvements sociaux) ;
    le dividende du jour est l'écart entre la rentabilité de `px` (cours ajustés) et celle de `px_prix` (cours de clôture). Le
    dividende net, réinvesti dans la ligne, augmente son prix de revient."""
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]).sort_values("date") if "poids" in g else g.iloc[0:0]
    if g.empty:
        return {}
    ret = px.pct_change().fillna(0.0)
    ret_div = (dividendes_quotidiens(px, px_prix) if impot_dividendes > 0 and px_prix is not None else None)
    impot_div_total = 0.0
    cibles = {pd.Timestamp(d): p for d, p in zip(g["date"], g["poids"])}
    if revision_mois > 1:
        garder = set(dates_revision(cibles, revision_mois))
        controles = sorted(cibles)                       # dates de contrôle du seuil par ligne
        revisees = {}
        courante = None
        for d in controles:
            if d in garder:
                courante = cibles[d]
            revisees[d] = courante
        cibles = {d: c for d, c in revisees.items() if c is not None}
    jours = ret.index[(ret.index > g["date"].min()) & (ret.index <= g["date"].max() + pd.Timedelta(days=31))]
    valeur, w, cible = capital, {}, {}
    serie, cout_total, n_ordres, n_reeq = [], 0.0, 0, 0
    fisc = Fisc(impot)                             # compte-titres : rien si impot = 0
    valeurs = []                                   # valeur nette (frais déduits) chaque jour : courbe publiée (METHODE § 4.36)
    dates_cibles = sorted(cibles)
    j = 0
    actif_stop = stop is not None and revision_mois > 1
    rf_j = rf_jour.reindex(ret.index).ffill().fillna(0.0) if rf_jour is not None else None
    arrete, a_vendre = set(), set()      # lignes vendues par le stop (« * » : tout) ; ventes décidées pour la clôture du jour
    croissance, seuils = {}, {}          # cours / cours à la révision ; seuil de chaque ligne
    series = {}                          # titre_tenu (§ 4.59) : séances consécutives sous le seuil
    ref_valeur, n_ventes_stop, part_liq = None, 0, 0.0

    def sans_liq(p: dict) -> dict:
        return {k: v for k, v in p.items() if k != LIQUIDITES}

    def cible_effective(c: dict) -> dict:
        """Cible sans les lignes vendues par le stop : leur part reste en liquidités jusqu'à la révision suivante."""
        if not actif_stop or not arrete:
            return dict(c)
        if "*" in arrete:
            return {LIQUIDITES: 1.0}
        e = {k: v for k, v in c.items() if k not in arrete}
        liq = sum(v for k, v in c.items() if k in arrete)
        if liq > 0:
            e[LIQUIDITES] = e.get(LIQUIDITES, 0.0) + liq
        return e

    for jour in jours:
        if impot > 0:
            valeur, w = fisc.fin_d_annee(jour, valeur, w)
        while j < len(dates_cibles) and dates_cibles[j] < jour:
            nouvelle = cibles[dates_cibles[j]]
            change = nouvelle is not cible
            cible = nouvelle
            j += 1
            derive = max([abs(w.get(s, 0) - cible.get(s, 0)) for s in set(w) | set(cible)] or [1])
            if actif_stop and change:            # révision : les lignes vendues par le stop peuvent revenir
                arrete, a_vendre = set(), set()
            if revision_mois > 1:
                lignes = sans_liq(w)
                agir = change or (max(lignes.values()) if lignes else (0.0 if w else 1.0)) > seuil_ligne
            else:
                agir = set(k for k, v in w.items() if v > 1e-4) != set(cible) or derive > derive_max
            if agir:
                nouvelle_w = cible_effective(cible)
                cout, ordres, _ = frais_et_ordres(sans_liq(w), sans_liq(nouvelle_w), valeur)
                if impot > 0:
                    fisc.reequilibrer(w, nouvelle_w, valeur, valeur - cout)
                valeur -= cout
                cout_total += cout
                n_ordres += ordres
                n_reeq += 1
                w = nouvelle_w
                if actif_stop and change:
                    ref_valeur = valeur
                    croissance = {k: 1.0 for k in w if k != LIQUIDITES}
                    if stop["type"] in ("titre_vol", "titre_tenu"):
                        passe = ret.loc[:jour].iloc[-253:-1]
                        sig = {k: (float(passe[k].std() * np.sqrt(252)) if k in passe and passe[k].notna().sum() > 120
                                   else None) for k in croissance}
                    if stop["type"] == "titre_vol":
                        seuils = {k: float(np.clip(stop["k"] * x, 0.10, 0.60)) if x is not None else 0.60
                                  for k, x in sig.items()}
                    elif stop["type"] == "titre_tenu":       # seuil de la classe de risque ; classe inconnue : pas de stop
                        seuils = {k: float(stop["seuils"].get(classe_risque(x), np.inf)) for k, x in sig.items()}
                        series = {k: 0 for k in croissance}
                    elif stop["type"] == "titre":
                        seuils = {k: float(stop["seuil"]) for k in croissance}
        rc = float(rf_j.at[jour]) if rf_j is not None else 0.0
        r = sum(wi * ret.at[jour, s] for s, wi in w.items() if s in ret.columns) + w.get(LIQUIDITES, 0.0) * rc
        if ret_div is not None and w and jour in ret_div.index:          # § 4.80 : impôt sur les dividendes du jour
            divs = {s: wi * valeur * float(ret_div.at[jour, s]) for s, wi in w.items() if s in ret_div.columns}
            du = impot_dividendes * sum(divs.values())
            if impot > 0:
                for s, d_ in divs.items():
                    if d_ > 0 and s in fisc.base:
                        fisc.base[s] += d_ * (1 - impot_dividendes)
        else:
            du = 0.0
        valeur *= 1 + r
        valeur -= du
        impot_div_total += du
        if w:
            def facteur(s):
                return 1 + (rc if s == LIQUIDITES else ret.at[jour, s])
            tot = sum(wi * facteur(s) for s, wi in w.items() if s in ret.columns or s == LIQUIDITES) or 1
            w = {s: wi * facteur(s) / tot for s, wi in w.items() if s in ret.columns or s == LIQUIDITES}
        if actif_stop:
            if a_vendre:                                   # ventes décidées hier, faites à la clôture d'aujourd'hui
                vend = (set(w) - {LIQUIDITES}) if "*" in a_vendre else (a_vendre & set(w))
                nouvelle_w = {k: v for k, v in w.items() if k not in vend}
                nouvelle_w[LIQUIDITES] = nouvelle_w.get(LIQUIDITES, 0.0) + sum(w[k] for k in vend)
                cout, ordres, _ = frais_et_ordres(sans_liq(w), sans_liq(nouvelle_w), valeur)
                if impot > 0:
                    fisc.reequilibrer(w, nouvelle_w, valeur, valeur - cout)
                valeur -= cout
                cout_total += cout
                n_ordres += ordres
                n_ventes_stop += len(vend)
                w = nouvelle_w
                arrete |= {"*"} if "*" in a_vendre else vend
                a_vendre = set()
            for k in croissance:
                if k in ret.columns:
                    croissance[k] *= 1 + ret.at[jour, k]
            if stop["type"] == "portefeuille":
                if ref_valeur and "*" not in arrete and valeur <= (1 - stop["seuil"]) * ref_valeur:
                    a_vendre = {"*"}
            elif stop["type"] == "titre_tenu":
                for k, g_ in croissance.items():
                    series[k] = series.get(k, 0) + 1 if g_ < 1 - seuils.get(k, np.inf) else 0
                a_vendre = {k for k in croissance
                            if k not in arrete and w.get(k, 0.0) > 1e-9 and series.get(k, 0) >= stop.get("jours", JOURS_TENUS)}
            else:
                a_vendre = {k for k, g_ in croissance.items()
                            if k not in arrete and w.get(k, 0.0) > 1e-9 and g_ <= 1 - seuils.get(k, 1.0)}
            part_liq += w.get(LIQUIDITES, 0.0)
        serie.append((jour, r))
        valeurs.append((jour, valeur))
    r = pd.Series(dict(serie))
    annees = len(r) / 252
    courbe = (1 + r).cumprod()
    # Rendement brut (sans frais) des mêmes positions, pour mesurer ce que coûtent les frais
    brut = float(courbe.iloc[-1] ** (1 / annees) - 1) if annees > 0 else None
    net = float((valeur / capital) ** (1 / annees) - 1) if annees > 0 else None
    out = {"rendement_brut": brut, "rendement_net": net, "volatilite": float(r.std() * np.sqrt(252)),
           "ordres_par_an": n_ordres / annees if annees else None, "reequilibrages_par_an": n_reeq / annees if annees else None,
           "frais_par_an": cout_total / annees if annees else None, "annees": annees}
    if impot > 0 and annees > 0:
        final = valeur - fisc.liquider(valeur, w)
        out.update({"impot": impot, "rendement_apres_impot": float((max(final, 0.0) / capital) ** (1 / annees) - 1),
                    "impot_en_route_par_an": fisc.paye / capital / annees, "impot_final": (valeur - final) / capital})
    if ret_div is not None and annees:
        out["impot_dividendes_par_an"] = impot_div_total / capital / annees
    if actif_stop and annees:
        out.update({"ventes_stop_par_an": n_ventes_stop / annees, "part_liquidites": part_liq / max(len(jours), 1)})
    v = pd.Series(dict(valeurs))
    if len(v):
        out.update(courbe_mensuelle(v / capital * 100.0))
    if garder_serie:
        out["_valeurs"] = v
    # Promesse de risque : volatilité réelle par semestre, comparée à la limite
    limite = PORTEFEUILLES_RISQUE.get(nom_pf)
    if limite:
        sem = r.groupby([r.index.year, (r.index.month - 1) // 6]).std() * np.sqrt(252)
        out["limite"] = limite
        out["part_semestres_au_dessus"] = float((sem > limite).mean())
        out["rapport_reel_limite_median"] = float((sem / limite).median())
        out["n_semestres"] = int(len(sem))
    return out


def dividendes_quotidiens(px: pd.DataFrame, px_prix: pd.DataFrame) -> pd.DataFrame:
    """Dividende de chaque jour, en part de la valeur de la ligne (§ 4.80) : (1 + r ajusté) / (1 + r de clôture) − 1, jamais négatif.
    Titre sans cours de clôture : 0."""
    ra = px.pct_change()
    rp = px_prix.reindex(index=px.index, columns=px.columns).pct_change()
    d = ((1 + ra) / (1 + rp) - 1).clip(lower=0.0)
    return d.replace([np.inf, -np.inf], np.nan).fillna(0.0)


# ETF S&P 500 (§ 4.80) : frais de gestion, part des dividendes retenue (indice « net »), impôt à la sortie
FRAIS_ETF = 0.0015
RETENUE_DIVIDENDES_ETF = 0.15
PRELEVEMENTS_SOCIAUX = 0.186
FLAT_TAX = 0.314
IMPOT_DIVIDENDES_CTO = 0.15 + PRELEVEMENTS_SOCIAUX     # retenue américaine + prélèvements sociaux (crédit d'impôt = impôt sur le revenu)


def etf_reel(px: pd.DataFrame, px_prix: pd.DataFrame | None, indice: str, debut: str, fin: str, impot_final: float,
             capital: float = CAPITAL, frais_gestion: float = FRAIS_ETF, retenue: float = RETENUE_DIVIDENDES_ETF,
             frais_ordre: float = FRAIS_ORDRE, ecart: float = ECART_PRIX) -> dict:
    """Un ETF qui suit l'indice `indice` (§ 4.80), acheté en une fois le premier jour après `debut`, gardé jusqu'à `fin` :
    rentabilité dividendes compris, moins `retenue` des dividendes, moins `frais_gestion` par an ; un ordre au départ ; à la fin,
    `impot_final` sur le gain (PEA de plus de 5 ans : prélèvements sociaux ; compte-titres : flat tax). Mêmes mesures que
    backtest_reel."""
    if indice not in px:
        return {}
    s = px[indice]
    jours = s.index[(s.index > pd.Timestamp(debut)) & (s.index <= pd.Timestamp(fin))]
    if len(jours) < 2:
        return {}
    r = s.pct_change().reindex(jours).fillna(0.0)
    if px_prix is not None and indice in px_prix:
        r = r - retenue * dividendes_quotidiens(px[[indice]], px_prix[[indice]])[indice].reindex(jours).fillna(0.0)
    r = r - frais_gestion / 252
    depart = capital - frais_ordre - ecart * capital
    v = depart * (1 + r).cumprod()
    annees = len(r) / 252
    gain = float(v.iloc[-1]) - capital
    final = float(v.iloc[-1]) - impot_final * max(0.0, gain)
    out = {"rendement_net": float((float(v.iloc[-1]) / capital) ** (1 / annees) - 1),
           "rendement_apres_impot": float((max(final, 0.0) / capital) ** (1 / annees) - 1),
           "volatilite": float(r.std() * np.sqrt(252)), "ordres_par_an": 1 / annees, "annees": annees,
           "impot": impot_final, "frais_gestion": frais_gestion, "retenue_dividendes": retenue}
    out.update(courbe_mensuelle(v / capital * 100.0))
    out.pop("courbe", None)
    return out


def courbe_mensuelle(v: pd.Series) -> dict:
    """Courbe d'une valeur (base 100 au départ) : un point par fin de mois, et la perte maximale du sommet au creux (METHODE § 4.36)."""
    v = v.dropna()
    if v.empty:
        return {}
    v = v / v.iloc[0] * 100.0
    m = v.resample("ME").last()
    dates = [pd.Timestamp(v.index[0]).strftime("%Y-%m-%d")] + [d.strftime("%Y-%m-%d") for d in m.index]
    valeurs = [100.0] + [round(float(x), 1) for x in m.values]
    return {"courbe": {"dates": dates, "valeur": valeurs}, "perte_max": float((v / v.cummax() - 1).min()),
            "debut": dates[0], "fin": pd.Timestamp(v.index[-1]).strftime("%Y-%m-%d")}


def courbe_indice(px: pd.DataFrame, debut: str, fin: str, indice: str = "SPY") -> dict:
    """Même courbe pour l'indice (S&P 500, dividendes compris) sur la même période, avec son rendement annuel et sa volatilité."""
    if indice not in px:
        return {}
    s = px[indice].dropna()
    s = s[(s.index >= pd.Timestamp(debut)) & (s.index <= pd.Timestamp(fin))]
    if len(s) < 2:
        return {}
    annees = len(s) / 252
    out = courbe_mensuelle(s)
    out["rendement_net"] = float((s.iloc[-1] / s.iloc[0]) ** (1 / annees) - 1)
    out["volatilite"] = float(s.pct_change().std() * np.sqrt(252))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Stop-loss (METHODE § 4.58) : règles fixées à l'avance, mélange de même perte, seuil appris par action
# ---------------------------------------------------------------------------------------------------------------------
REGLES_STOP = {                      # les 6 règles du protocole ; aucune autre ne sera ajoutée après coup
    "titre_20": {"type": "titre", "seuil": 0.20},
    "titre_30": {"type": "titre", "seuil": 0.30},
    "titre_1sigma": {"type": "titre_vol", "k": 1.0},
    "titre_1_5sigma": {"type": "titre_vol", "k": 1.5},
    "portefeuille_15": {"type": "portefeuille", "seuil": 0.15},
    "portefeuille_20": {"type": "portefeuille", "seuil": 0.20},
}
MOITIES_STOP = (("2006-01-01", "2015-12-31"), ("2016-01-01", "2099-12-31"))
REDUCTION_PERTE_MIN = 0.05           # S1 : au moins 5 points de perte maximale en moins
GRILLE_SEUILS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)   # + « aucun stop »
GRILLE_K = (0.5, 1.0, 1.5, 2.0, 3.0)
DEBUT_VERIF_SEUILS = "2016-01-01"
MIN_FENETRES_TITRE = 6


def taux_quotidien(taux_pct: pd.Series) -> pd.Series:
    """Taux annuel en % (FRED DGS3MO) -> rendement d'un jour de bourse."""
    return (1 + taux_pct.astype(float) / 100.0) ** (1 / 252) - 1


def _periode(v: pd.Series, debut=None, fin=None) -> pd.Series:
    v = v.dropna()
    if debut is not None:
        v = v[v.index >= pd.Timestamp(debut)]
    if fin is not None:
        v = v[v.index <= pd.Timestamp(fin)]
    return v


def mesures_valeurs(v: pd.Series, debut=None, fin=None) -> dict:
    """Rendement annuel et perte maximale (du sommet au creux, chaque jour) d'une valeur quotidienne sur [debut, fin]."""
    v = _periode(v, debut, fin)
    if len(v) < 22:
        return {}
    annees = (len(v) - 1) / 252
    return {"rendement_net": float((v.iloc[-1] / v.iloc[0]) ** (1 / annees) - 1),
            "perte_max": float((v / v.cummax() - 1).min()),
            "debut": pd.Timestamp(v.index[0]).strftime("%Y-%m-%d"), "fin": pd.Timestamp(v.index[-1]).strftime("%Y-%m-%d")}


def melange(v: pd.Series, rf_jour: pd.Series | None, a: float) -> pd.Series:
    """Référence (part a) + liquidités (1 − a), rééquilibré chaque jour, base = première valeur de v."""
    r = v.pct_change().fillna(0.0)
    c = rf_jour.reindex(r.index).ffill().fillna(0.0) if rf_jour is not None else 0.0
    m = (1 + a * r + (1 - a) * c).cumprod()
    return m * float(v.iloc[0])


def melange_meme_perte(v: pd.Series, rf_jour: pd.Series | None, perte_cible: float, debut=None, fin=None) -> dict:
    """§ 4.58 : part en actions a ∈ [0, 1] telle que le mélange référence + liquidités ait la perte maximale `perte_cible`
    (négative) sur [debut, fin]. Si la règle perd plus que la référence, a = 1 (la référence elle-même)."""
    v = _periode(v, debut, fin)
    if len(v) < 22 or perte_cible is None:
        return {}

    def perte(a):
        m = melange(v, rf_jour, a)
        return float((m / m.cummax() - 1).min())

    if perte(1.0) >= perte_cible:
        a = 1.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if perte(mid) < perte_cible:
                hi = mid
            else:
                lo = mid
        a = lo
    return {"part_actions": a, **mesures_valeurs(melange(v, rf_jour, a))}


def comparer_stop(v_stop: pd.Series, v_ref: pd.Series, rf_jour: pd.Series | None, moities=MOITIES_STOP) -> dict:
    """Mesures du stop, de la référence et du mélange de même perte, sur toute la période puis sur chaque moitié."""
    def bloc(debut=None, fin=None):
        s = mesures_valeurs(v_stop, debut, fin)
        return {"stop": s, "reference": mesures_valeurs(v_ref, debut, fin),
                "melange": melange_meme_perte(v_ref, rf_jour, s.get("perte_max"), debut, fin) if s else {}}
    return {"complet": bloc(), "moities": [bloc(a, b) for a, b in moities]}


def decision_stop(cas: dict, reduction_min: float = REDUCTION_PERTE_MIN, portefeuilles=("sharpe_max", "risque_15")) -> dict:
    """Règles S1, S2, S3 du § 4.58. cas = {règle: {portefeuille: comparer_stop(...)}}, sans impôt (PEA).
    Une règle est retenue (comme option, jamais par défaut) si S1, S2 et S3 tiennent pour les deux portefeuilles."""
    def s12(b):
        s, r, m = b.get("stop") or {}, b.get("reference") or {}, b.get("melange") or {}
        if None in (s.get("perte_max"), r.get("perte_max"), s.get("rendement_net"), m.get("rendement_net")):
            return None, None
        return bool(s["perte_max"] - r["perte_max"] >= reduction_min), bool(s["rendement_net"] > m["rendement_net"])

    regles = {}
    for regle, par_pf in cas.items():
        detail = {}
        for nom_pf in portefeuilles:
            c = par_pf.get(nom_pf) or {}
            s1, s2 = s12(c.get("complet") or {})
            moities = [s12(b) for b in c.get("moities") or []]
            s3 = len(moities) == 2 and all(a is True and b is True for a, b in moities)
            detail[nom_pf] = {"S1": s1, "S2": s2, "S3": s3, "ok": s1 is True and s2 is True and s3}
        regles[regle] = {"retenue": all(d["ok"] for d in detail.values()), "portefeuilles": detail}
    retenues = [k for k, v in regles.items() if v["retenue"]]
    texte = ("retenue comme option : " + ", ".join(retenues) if retenues
             else "aucune règle de stop retenue : la protection reste la part en actions")
    return {"retenues": retenues, "regles": regles, "texte": texte}


def crises_valeur(v: pd.Series, indice: pd.Series) -> dict:
    """Pour chaque crise : perte de v pendant la chute de l'indice (de son sommet à son creux dans la plage) et
    rentabilité de v dans les 12 mois après le creux."""
    out = {}
    indice = indice.dropna()
    for nom, (a, b) in pf.PLAGES_CRISES.items():
        seg = indice[(indice.index >= pd.Timestamp(a)) & (indice.index <= pd.Timestamp(b))]
        if len(seg) < 5 or v.index.min() > seg.index[0] or v.index.max() < seg.index[-1]:
            continue
        creux = seg.idxmin()
        sommet = seg[:creux].idxmax()
        if sommet >= creux:
            continue
        v_s, v_c = float(v.asof(sommet)), float(v.asof(creux))
        apres = v[v.index > creux].iloc[:252]
        out[nom] = {"sommet": sommet.strftime("%Y-%m-%d"), "creux": creux.strftime("%Y-%m-%d"),
                    "chute": v_c / v_s - 1, "rebond_12m": float(apres.iloc[-1]) / v_c - 1 if len(apres) >= 200 else None}
    return out


def _gain_fenetres(P: np.ndarray, theta: np.ndarray, cum_rf: np.ndarray) -> np.ndarray:
    """P (jours × titres), cours / cours d'entrée ; theta (titres,) : seuil de chaque titre (inf : aucun stop).
    Seuil constaté à la clôture, sortie à la clôture du jour suivant, liquidités rémunérées jusqu'à la fin."""
    n = P.shape[0]
    touche = P <= (1 - theta)[None, :]
    a_touche = touche.any(axis=0)
    sortie = np.minimum(touche.argmax(axis=0) + 1, n - 1)
    cols = np.arange(P.shape[1])
    g_stop = P[sortie, cols] * (cum_rf[-1] / cum_rf[sortie]) - 1
    return np.where(a_touche, g_stop, P[-1] - 1)


def fenetres_stop(px: pd.DataFrame, composition: pd.DataFrame | None, debut: str = "2006-01-01",
                  rf_jour: pd.Series | None = None, grille=GRILLE_SEUILS, grille_k=GRILLE_K) -> pd.DataFrame:
    """§ 4.58, seuil appris par action : une ligne par (fenêtre de 6 mois, membre du S&P 500 à son début), avec le gain
    de la fenêtre pour chaque seuil de la grille (« s10 »…), sans stop (« aucun ») et pour k × volatilité 1 an (« k0.5 »…)."""
    px = px.sort_index()
    ret = px.pct_change(fill_method=None)
    debuts = dates_revision(px.index[px.index >= pd.Timestamp(debut)], 6)
    rc = rf_jour.reindex(px.index).ffill().fillna(0.0) if rf_jour is not None else pd.Series(0.0, index=px.index)
    lignes = []
    for d0, d1 in zip(debuts[:-1], debuts[1:]):
        membres = mh.membres_du_jour(composition, d0, px.columns)
        membres = [s for s in pf.une_ligne_par_societe(list(membres)) if s != mh.indice()]
        fen = px.loc[d0:d1, membres]
        depart = fen.iloc[0]
        membres = [s for s in membres if np.isfinite(depart[s]) and depart[s] > 0]
        if len(membres) < 20:
            continue
        P = (fen[membres].ffill() / depart[membres]).to_numpy(float)
        cum = np.cumprod(1 + rc.loc[d0:d1].to_numpy(float))
        cum = cum / cum[0]
        passe = ret.loc[:d0, membres].iloc[-253:-1]
        sigma = passe.std() * np.sqrt(252)
        sigma[passe.notna().sum() < 120] = np.nan
        out = pd.DataFrame({"date": d0, "symbol": membres, "sigma": sigma.to_numpy(float)})
        out["aucun"] = P[-1] - 1
        for s in grille:
            out[f"s{round(s * 100)}"] = _gain_fenetres(P, np.full(len(membres), s), cum)
        for k in grille_k:
            th = np.where(np.isfinite(out["sigma"]), k * out["sigma"], np.inf)
            out[f"k{k:g}"] = _gain_fenetres(P, th, cum)
        lignes.append(out)
    return pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame()


def _resume_gains(g: pd.Series) -> dict:
    g = g.dropna()
    if g.empty:
        return {}
    q = g.quantile(0.05)
    return {"gain_moyen": float(g.mean()), "pire_5pc": float(g[g <= q].mean()), "n": int(len(g))}


def _ecart_par_date(fen: pd.DataFrame, a: pd.Series, b: pd.Series) -> dict:
    """Écart moyen a − b, t regroupé par date de fenêtre (les titres d'une même fenêtre bougent ensemble)."""
    d = (a - b).groupby(fen.loc[a.index, "date"]).mean().dropna()
    if len(d) < 3:
        return {"ecart": float(d.mean()) if len(d) else None, "n_dates": int(len(d))}
    se = float(d.std(ddof=1) / np.sqrt(len(d)))
    t = float(d.mean() / se) if se > 1e-12 else (0.0 if abs(d.mean()) < 1e-12 else None)
    return {"ecart": float(d.mean()), "t": t, "n_dates": int(len(d))}


def seuils_par_titre(fen: pd.DataFrame, debut_verif: str = DEBUT_VERIF_SEUILS, min_fenetres: int = MIN_FENETRES_TITRE) -> dict:
    """§ 4.58 : apprend sur les fenêtres avant `debut_verif` (1) un seuil par action, (2) un seuil commun, (3) un multiple k
    de la volatilité ; puis compare sur les fenêtres suivantes, jamais vues. « Meilleur » = gain moyen par fenêtre le plus haut."""
    if fen.empty:
        return {}
    cols_s = [c for c in fen.columns if c.startswith("s") and c[1:].isdigit()] + ["aucun"]
    cols_k = [c for c in fen.columns if c.startswith("k")]
    app = fen[fen["date"] < pd.Timestamp(debut_verif)]
    ver = fen[fen["date"] >= pd.Timestamp(debut_verif)]
    if app.empty or ver.empty:
        return {}
    commun = str(app[cols_s].mean().idxmax())
    k_meilleur = str(app[cols_k].mean().idxmax())
    par_titre = {}
    for s, g in app.groupby("symbol"):
        if len(g) >= min_fenetres:
            par_titre[s] = str(g[cols_s].mean().idxmax())

    def choix(df, mode):
        if mode == "aucun":
            col = pd.Series("aucun", index=df.index)
        elif mode == "commun":
            col = pd.Series(commun, index=df.index)
        elif mode == "k_volatilite":
            col = pd.Series(k_meilleur, index=df.index)
        else:
            col = df["symbol"].map(par_titre).fillna(commun)
        v = df[cols_s + cols_k].to_numpy(float)
        idx = pd.Index(cols_s + cols_k).get_indexer(col)
        return pd.Series(v[np.arange(len(df)), idx], index=df.index)

    modes = ("aucun", "commun", "k_volatilite", "par_titre")
    gains_app = {m: choix(app, m) for m in modes}
    gains_ver = {m: choix(ver, m) for m in modes}
    rangs = pd.Series(par_titre).value_counts()
    seuil_num = pd.Series({s: (1.0 if c == "aucun" else int(c[1:]) / 100) for s, c in par_titre.items()})
    sig = app.groupby("symbol")["sigma"].mean().reindex(seuil_num.index)
    lien = float(seuil_num.corr(sig, method="spearman")) if len(seuil_num) > 10 else None
    return {
        "seuil_commun": commun, "k_meilleur": k_meilleur, "n_titres_par_titre": len(par_titre),
        "repartition_par_titre": {k: int(v) for k, v in rangs.items()},
        "lien_seuil_volatilite_spearman": lien,
        "apprentissage": {m: _resume_gains(g) for m, g in gains_app.items()},
        "verification": {m: _resume_gains(g) for m, g in gains_ver.items()},
        "ecarts_verification": {
            "par_titre_moins_commun": _ecart_par_date(ver, gains_ver["par_titre"], gains_ver["commun"]),
            "par_titre_moins_aucun": _ecart_par_date(ver, gains_ver["par_titre"], gains_ver["aucun"]),
            "k_moins_aucun": _ecart_par_date(ver, gains_ver["k_volatilite"], gains_ver["aucun"]),
            "commun_moins_aucun": _ecart_par_date(ver, gains_ver["commun"], gains_ver["aucun"]),
        },
        "grille_verification": {c: _resume_gains(ver[c]) for c in cols_s + cols_k},
        "n_fenetres": {"apprentissage": int(app["date"].nunique()), "verification": int(ver["date"].nunique())},
    }


# ---------------------------------------------------------------------------------------------------------------------
# Seuils par horizon (METHODE § 4.59) : achats au hasard, temps passé sous le prix d'achat, seuil « tenu » 10 séances
# ---------------------------------------------------------------------------------------------------------------------
HORIZONS_SEUILS = {"1m": 21, "3m": 63, "6m": 126, "1a": 252}
SEUILS_SOUS = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30)       # sous le prix d'achat (0 : le prix d'achat lui-même)
CLASSES_RISQUE = (("calme", 0.0, 0.20), ("moyenne", 0.20, 0.35), ("agitee", 0.35, np.inf))
JOURS_TENUS = 10
CENTILE_TENU = 0.10
N_ACHATS = 100_000
PAQUET_ACHATS = 5000
FIN_APPRENTISSAGE = "2016-01-01"


def classe_risque(sigma: float) -> str | None:
    """Classe de volatilité sur 1 an : calme (< 20 %), moyenne (20 à 35 %), agitée (≥ 35 %)."""
    if sigma is None or not np.isfinite(sigma):
        return None
    for nom, a, b in CLASSES_RISQUE:
        if a <= sigma < b:
            return nom
    return None


def preparer_achats(px: pd.DataFrame, composition: pd.DataFrame | None, rf_jour: pd.Series | None = None) -> dict:
    """Matrices partagées par tous les tirages : cours, appartenance au S&P 500 chaque jour (une ligne par société),
    volatilité 1 an avant chaque jour, liquidités cumulées."""
    px = px.sort_index()
    cols = [c for c in px.columns if c != mh.indice()]
    idx = px.index
    pos = {c: i for i, c in enumerate(cols)}
    membre = np.zeros((len(idx), len(cols)), bool)
    if composition is None:
        membre[:] = True
    else:
        for s, d0, d1 in composition[["symbol", "debut", "fin"]].itertuples(index=False):
            if s in pos:
                a = idx.searchsorted(pd.Timestamp(d0))
                b = len(idx) if pd.isna(d1) else idx.searchsorted(pd.Timestamp(d1))
                membre[a:b, pos[s]] = True
    for sec, princ in pf.MEME_SOCIETE.items():               # § 4.56 : la catégorie secondaire cède la place
        if sec in pos and princ in pos:
            membre[:, pos[sec]] &= ~membre[:, pos[princ]]
    cours = px[cols].to_numpy(float)
    ret = px[cols].pct_change(fill_method=None)
    sigma = (ret.rolling(252, min_periods=120).std().shift(1) * np.sqrt(252)).to_numpy(float)
    rc = rf_jour.reindex(idx).ffill().fillna(0.0).to_numpy(float) if rf_jour is not None else np.zeros(len(idx))
    return {"index": idx, "cols": cols, "membre": membre, "cours": cours, "sigma": sigma, "cum_rf": np.cumprod(1 + rc)}


def tirages_achats(prep: dict, h: int, n: int = N_ACHATS, graine: int = 0, debut: str = "2006-01-01") -> pd.DataFrame:
    """n achats au hasard : une séance tirée uniformément (horizon complet dans les données), puis un membre de ce jour
    avec un cours et une volatilité 1 an connue."""
    idx = prep["index"]
    i0, i1 = int(idx.searchsorted(pd.Timestamp(debut))), len(idx) - 1 - h
    if i1 < i0:
        return pd.DataFrame(columns=["jour", "col", "date", "sigma", "classe"])
    rng = np.random.default_rng(graine)
    jours = np.sort(rng.integers(i0, i1 + 1, n))
    sortie_j, sortie_c = [], []
    uniques, nombres = np.unique(jours, return_counts=True)
    for j, c in zip(uniques, nombres):
        ok = np.flatnonzero(prep["membre"][j] & np.isfinite(prep["cours"][j]) & (prep["cours"][j] > 0)
                            & np.isfinite(prep["sigma"][j]))
        if len(ok):
            sortie_j.append(np.full(c, j))
            sortie_c.append(rng.choice(ok, c))
    if not sortie_j:
        return pd.DataFrame(columns=["jour", "col", "date", "sigma", "classe"])
    j, c = np.concatenate(sortie_j), np.concatenate(sortie_c)
    sig = prep["sigma"][j, c]
    return pd.DataFrame({"jour": j, "col": c, "date": idx[j], "sigma": sig, "classe": [classe_risque(s) for s in sig]})


def _chemins(prep: dict, jours: np.ndarray, cols: np.ndarray, h: int) -> np.ndarray:
    """Cours / cours d'achat, du jour d'achat (colonne 0) à la fin de l'horizon (colonne h) ; retiré de la cote : dernier cours."""
    t = jours[:, None] + np.arange(h + 1)[None, :]
    P = pd.DataFrame(prep["cours"][t, cols[:, None]]).ffill(axis=1).to_numpy(float)
    return P / P[:, :1]


def _series_sous(B: np.ndarray) -> np.ndarray:
    """Longueur de la série en cours de jours consécutifs à True, jour par jour (lignes indépendantes)."""
    cs = np.cumsum(B, axis=1)
    reset = np.maximum.accumulate(np.where(~B, cs, 0), axis=1)
    return cs - reset


def resumer_achats(prep: dict, tir: pd.DataFrame, h: int, jours_tenus: int = JOURS_TENUS) -> pd.DataFrame:
    """Pour chaque achat : rendement à l'horizon, séances sous chaque seuil, plus longue série sous chaque seuil,
    profondeur tenue (niveau le plus bas sous lequel le cours est resté `jours_tenus` séances d'affilée)."""
    from numpy.lib.stride_tricks import sliding_window_view
    morceaux = []
    for a in range(0, len(tir), PAQUET_ACHATS):
        t = tir.iloc[a:a + PAQUET_ACHATS]
        P = _chemins(prep, t["jour"].to_numpy(int), t["col"].to_numpy(int), h)
        Q = P[:, 1:]
        out = {"fin": P[:, -1] - 1}
        for s in SEUILS_SOUS:
            B = Q < 1 - s
            out[f"temps_{round(s * 100)}"] = B.sum(axis=1)
            out[f"serie_{round(s * 100)}"] = _series_sous(B).max(axis=1)
        k = min(jours_tenus, Q.shape[1])
        out["profondeur_tenue"] = 1 - sliding_window_view(Q, k, axis=1).max(axis=-1).min(axis=1)
        morceaux.append(pd.DataFrame(out, index=t.index))
    r = pd.concat(morceaux) if morceaux else pd.DataFrame()
    return tir.join(r)


def carte_temps_sous(r: pd.DataFrame, h: int) -> dict:
    """Partie A : pour chaque classe (et toutes) et chaque seuil : part qui le franchit, séances passées dessous
    (médiane, 75e, 90e centiles), plus longue série (90e centile), et, chez ceux qui l'ont franchi, part qui finit
    au-dessus du prix d'achat et rendement moyen à la fin."""
    out = {}
    groupes = {"toutes": r, **{c: g for c, g in r.groupby("classe")}}
    for nom, g in groupes.items():
        if g.empty:
            continue
        d = {"n": int(len(g)), "rendement_fin_moyen": float(g["fin"].mean()),
             "part_finit_au_dessus": float((g["fin"] >= 0).mean()), "seuils": {}}
        for s in SEUILS_SOUS:
            p = round(s * 100)
            tps, ser = g[f"temps_{p}"], g[f"serie_{p}"]
            touche = tps > 0
            d["seuils"][str(p)] = {
                "part_franchit": float(touche.mean()),
                "seances_sous_mediane": float(tps.median()), "seances_sous_p75": float(tps.quantile(0.75)),
                "seances_sous_p90": float(tps.quantile(0.90)),
                "plus_longue_serie_p90": float(ser.quantile(0.90)),
                "part_finit_au_dessus_si_franchi": float((g.loc[touche, "fin"] >= 0).mean()) if touche.any() else None,
                "rendement_fin_si_franchi": float(g.loc[touche, "fin"].mean()) if touche.any() else None,
            }
        d["horizon_seances"] = h
        out[nom] = d
    return out


def seuils_tenus(r: pd.DataFrame, centile: float = CENTILE_TENU) -> dict:
    """Seuil tenu de chaque classe : niveau sous le prix d'achat que seuls `centile` des achats tiennent `JOURS_TENUS`
    séances d'affilée (centile 1 − centile de la profondeur tenue)."""
    out = {}
    for c, g in r.groupby("classe"):
        if len(g) >= 100:
            out[c] = float(g["profondeur_tenue"].quantile(1 - centile))
    if len(r) >= 100:
        out["toutes"] = float(r["profondeur_tenue"].quantile(1 - centile))
    return out


def regle_tenue(prep: dict, tir: pd.DataFrame, h: int, seuils: dict, jours_tenus: int = JOURS_TENUS) -> pd.DataFrame:
    """Partie B : pour chaque achat, gain en gardant jusqu'à l'horizon, et gain avec la règle « vendre si le cours reste
    `jours_tenus` séances d'affilée sous le seuil de sa classe » (vente à la clôture suivante, liquidités ensuite),
    rendement des liquidités sur l'horizon, et rendement restant après le déclenchement."""
    morceaux = []
    cum = prep["cum_rf"]
    for a in range(0, len(tir), PAQUET_ACHATS):
        t = tir.iloc[a:a + PAQUET_ACHATS]
        j = t["jour"].to_numpy(int)
        P = _chemins(prep, j, t["col"].to_numpy(int), h)
        theta = t["classe"].map(seuils).astype(float).fillna(np.inf).to_numpy()
        B = P[:, 1:] < (1 - theta)[:, None]
        run = _series_sous(B)
        dec = run >= jours_tenus
        a_dec = dec.any(axis=1)
        e = np.minimum(dec.argmax(axis=1) + 2, h)              # colonne de P : jour du déclenchement + 1
        lignes = np.arange(len(t))
        rf_h = cum[j + h] / cum[j] - 1
        rf_reste = cum[j + h] / cum[j + e]
        garder = P[:, -1] - 1
        stop = np.where(a_dec, P[lignes, e] * rf_reste - 1, garder)
        morceaux.append(pd.DataFrame({
            "date": t["date"].to_numpy(), "classe": t["classe"].to_numpy(), "garder": garder, "stop": stop, "rf": rf_h,
            "declenche": a_dec, "reste_titre": np.where(a_dec, P[:, -1] / P[lignes, e] - 1, np.nan),
            "reste_liquidites": np.where(a_dec, rf_reste - 1, np.nan)}, index=t.index))
    return pd.concat(morceaux) if morceaux else pd.DataFrame()


def _pire5(x: np.ndarray) -> float:
    q = np.quantile(x, 0.05)
    return float(x[x <= q].mean())


def melange_meme_pire(g: np.ndarray, rf: np.ndarray, cible: float) -> float:
    """Part a ∈ [0, 1] du titre (le reste en liquidités) telle que la moyenne des 5 % pires achats vaille `cible`."""
    if _pire5(g) >= cible:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if _pire5(mid * g + (1 - mid) * rf) < cible:
            hi = mid
        else:
            lo = mid
    return lo


def juger_regle_tenue(r: pd.DataFrame, h: int) -> dict:
    """B1 : gain moyen de la règle contre le mélange de même pire risque (5 % pires achats), pour tous les achats et par
    classe ; t EWC sur l'écart moyen par mois d'achat (chevauchement de l'horizon pris en compte)."""
    from thesee import inference as inf

    def bloc(g):
        if len(g) < 200:
            return {"n": int(len(g))}
        gs, gg, rf = g["stop"].to_numpy(), g["garder"].to_numpy(), g["rf"].to_numpy()
        a = melange_meme_pire(gg, rf, _pire5(gs))
        mel = a * gg + (1 - a) * rf
        d = pd.Series(gs - mel, index=g.index).groupby(pd.to_datetime(g["date"]).dt.to_period("M")).mean()
        rap = inf.rapport_dm(d.to_numpy(), h_dates=max(h / 21, 1.0))
        dec = g["declenche"].to_numpy(bool)
        return {"n": int(len(g)), "part_declenche": float(dec.mean()), "part_titre_melange": a,
                "gain_moyen": {"regle": float(gs.mean()), "garder": float(gg.mean()), "melange": float(mel.mean())},
                "pire_5pc": {"regle": _pire5(gs), "garder": _pire5(gg), "melange": _pire5(mel)},
                "ecart": float(gs.mean() - mel.mean()), "t": rap.get("t"), "p_bilatere": rap.get("p_bilatere"),
                "n_mois": rap.get("n_dates"),
                "reste_apres_declenchement": {
                    "titre": float(np.nanmean(g["reste_titre"])) if dec.any() else None,
                    "liquidites": float(np.nanmean(g["reste_liquidites"])) if dec.any() else None}}

    return {"toutes": bloc(r), **{c: bloc(g) for c, g in r.groupby("classe")}}


def decision_seuils_horizon(b1: dict, b2: dict | None, alpha: float = 0.05) -> dict:
    """§ 4.59 : B1 retient la règle à un horizon si l'écart est positif, significatif après Holm sur les horizons, et
    positif dans les 3 classes ; option de l'appli seulement si B1 la retient à 6 mois et que B2 passe (S1 et S2 du
    § 4.58 sur 2016-2026, deux portefeuilles)."""
    from thesee import inference as inf
    p = {k: v["toutes"].get("p_bilatere") for k, v in b1.items()}
    holm = inf.holm({k: x for k, x in p.items() if x is not None}, alpha) if p else {}
    horizons = {}
    for k, v in b1.items():
        t = v["toutes"]
        classes = [v.get(c[0], {}).get("ecart") for c in CLASSES_RISQUE]
        horizons[k] = {
            "positif": t.get("ecart") is not None and t["ecart"] > 0,
            "significatif": bool(holm.get(k, {}).get("rejete")),
            "trois_classes": all(e is not None and e > 0 for e in classes)}
        horizons[k]["retenue"] = all(horizons[k].values())
    b2_ok = bool(b2) and all(x.get("S1") is True and x.get("S2") is True for x in b2.values()) and len(b2) == 2
    option = bool(horizons.get("6m", {}).get("retenue")) and b2_ok
    retenus = [k for k, v in horizons.items() if v["retenue"]]
    texte = ("option retenue : vendre si le cours tient 10 séances sous le seuil de 6 mois" if option else
             "règle non retenue" + (f" (B1 retient {', '.join(retenus)}, mais pas l'ensemble 6 mois + portefeuille)"
                                    if retenus else "") + " : les seuils servent de repères seulement")
    return {"horizons": horizons, "holm": holm, "b2_passe": b2_ok, "option": option, "texte": texte}


# ---------------------------------------------------------------------------------------------------------------------
# Poche risquée à côté de la base (METHODE §§ 4.65, 4.66)
# ---------------------------------------------------------------------------------------------------------------------
PART_POCHE = 0.10
FENETRE_COV = 252          # covariances de l'année passée pour le risque constant


def part_actions_constante(sb: float, ss: float, cov: float, p: float, cible: float, x_max: float = 1.0) -> float:
    """§ 4.65 : part x des actions de la base telle que ((1−p)x σ_b)² + (p σ_s)² + 2(1−p)x p cov = cible², bornée à [0, x_max]."""
    a = ((1 - p) * sb) ** 2
    b = 2 * (1 - p) * p * cov
    c = (p * ss) ** 2 - cible ** 2
    if a <= 0:
        return x_max
    disc = b * b - 4 * a * c
    if disc < 0:
        return 0.0
    x = (-b + np.sqrt(disc)) / (2 * a)
    return float(min(max(x, 0.0), x_max))


def poche_risquee(v_base: pd.Series, r_poche: pd.Series, rf_jour: pd.Series | None = None, p: float = PART_POCHE,
                  constant: bool = False, revision_mois: int = 6, ecart: float = ECART_PRIX) -> dict:
    """§ 4.66 : base (valeur quotidienne, frais déjà comptés) + poche risquée p, remise à p à chaque révision ; `constant` abaisse
    la part en actions de la base (reste en liquidités) pour que le risque prévu égale celui de la base seule (covariances de
    l'année passée). Retourne la valeur quotidienne et la part du risque réalisée de la poche."""
    rb = v_base.pct_change().fillna(0.0)
    rs = r_poche.reindex(rb.index).fillna(0.0)
    rc = rf_jour.reindex(rb.index).ffill().fillna(0.0) if rf_jour is not None else pd.Series(0.0, index=rb.index)
    revs = set(dates_revision(rb.index, revision_mois))
    w = np.array([1 - p, 0.0, p])                 # actions de la base, liquidités de la base, poche risquée
    valeur, vals, contrib, parts_x = 1.0, [], [], []
    for i, jour in enumerate(rb.index):
        if jour in revs:
            x = 1.0
            if constant and i >= 120:
                a, b_ = rb.iloc[max(0, i - FENETRE_COV):i], rs.iloc[max(0, i - FENETRE_COV):i]
                sb_, ss_ = a.std() * np.sqrt(252), b_.std() * np.sqrt(252)
                cov = np.cov(a, b_)[0, 1] * 252
                x = part_actions_constante(sb_, ss_, cov, p, sb_)
            cible = np.array([(1 - p) * x, (1 - p) * (1 - x), p])
            valeur *= 1 - ecart * np.abs(cible - w).sum()
            w = cible
            parts_x.append(x)
        r = np.array([rb.iloc[i], rc.iloc[i], rs.iloc[i]])
        rt = float(w @ r)
        contrib.append((w[2] * r[2], rt))
        valeur *= 1 + rt
        vals.append(valeur)
        w = w * (1 + r) / (1 + rt) if (1 + rt) != 0 else w
    v = pd.Series(vals, index=rb.index)
    c = np.array(contrib)
    part_risque = float(np.cov(c[:, 0], c[:, 1])[0, 1] / np.var(c[:, 1], ddof=1)) if len(c) > 2 else None
    return {"valeurs": v, "part_risque": part_risque, "part_actions_base_moyenne": float(np.mean(parts_x)) if parts_x else None}


def serie_volatiles(px: pd.DataFrame, composition: pd.DataFrame | None, index: pd.DatetimeIndex, n: int = 10,
                    revision_mois: int = 6) -> pd.Series:
    """§ 4.66, poche 3 : les n membres du S&P 500 les plus volatils sur l'année passée, à chaque révision, à poids égaux, gardés
    jusqu'à la révision suivante (les poids dérivent). Rendement quotidien."""
    ret = px.pct_change(fill_method=None)
    vol = ret.rolling(252, min_periods=200).std()
    out = pd.Series(0.0, index=index)
    revs = dates_revision(index, revision_mois)
    for d0, d1 in zip(revs, revs[1:] + [index[-1] + pd.Timedelta(days=1)]):
        membres = [s for s in mh.membres_du_jour(composition, d0, px.columns) if s != mh.indice()]
        if d0 not in vol.index:
            continue
        v0 = vol.loc[d0, membres].dropna()
        choisis = list(v0.sort_values(ascending=False).index[:n])
        if not choisis:
            continue
        periode = index[(index > d0) & (index < d1)]
        r = ret.loc[periode, choisis].fillna(0.0)
        w = np.full(len(choisis), 1 / len(choisis))
        for jour in periode:
            rj = r.loc[jour].to_numpy()
            rt = float(w @ rj)
            out.at[jour] = rt
            w = w * (1 + rj) / (1 + rt) if (1 + rt) != 0 else w
    return out


LIMITES_MARGE = [0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.22, 0.25, 0.28, 0.30, 0.35]   # grille affichée par l'appli (METHODE § 7.4)


# ------------------------------------------------------------------------------
# Apports réguliers (METHODE § 4.70) : vers la cible figée (A) ou vers une cible recalculée (B)
# ------------------------------------------------------------------------------
APPORT = 200.0                        # € au départ, puis à chaque date d'apport
MOIS_APPORTS = (1, 3, 5, 7, 9, 11)    # premier jour de bourse de ces mois ; janvier et juillet = révision


def achats_argent_neuf(detenu: dict, cible: dict, apport: float, n_lignes: int | None = None) -> dict:
    """Même règle que l'appli (fiscal.ts, achatsArgentNeuf) : manques D_i = max(0, w_i (V_cible + A) − V_i) sur les titres de la
    cible ; réduits dans la même proportion si l'apport ne suffit pas ; le reste réparti selon les poids cibles. Aucune vente ; les
    titres détenus hors de la cible ne reçoivent rien.
    `n_lignes` (§ 4.73) : seules les n lignes au plus grand manque reçoivent l'apport, au prorata de leur manque ; si ces manques ne
    suffisent pas, le reste va aux mêmes lignes selon leurs poids cibles."""
    tot_w = sum(w for w in cible.values() if w > 0)
    if apport <= 0 or tot_w <= 0:
        return {}
    w = {k: v / tot_w for k, v in cible.items() if v > 0}
    v_cible = sum(max(0.0, detenu.get(k, 0.0)) for k in w)
    t = v_cible + apport
    manques = {k: max(0.0, wk * t - max(0.0, detenu.get(k, 0.0))) for k, wk in w.items()}
    if n_lignes:
        garde = sorted((k for k, d in manques.items() if d > 0), key=lambda k: (-manques[k], k))[:n_lignes]
        if garde:
            sw = sum(w[k] for k in garde)
            w = {k: w[k] / sw for k in garde}
            manques = {k: manques[k] for k in garde}
    somme = sum(manques.values())
    if somme >= apport:
        return {k: d * apport / somme for k, d in manques.items() if d > 0} if somme > 0 else {}
    return {k: manques[k] + (apport - somme) * wk for k, wk in w.items()}


def prix_nominaux(raw: pd.DataFrame, splits: pd.DataFrame | None = None) -> pd.DataFrame:
    """Prix réellement affichés chaque jour (§ 4.73) : Yahoo corrige les cours (« close ») des divisions d'actions qui ont suivi ;
    on les multiplie par le produit des divisions postérieures à la date (ratio 2 = une action devient deux)."""
    close = raw.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()
    if splits is None or len(splits) == 0:
        return close
    facteur = pd.DataFrame(1.0, index=close.index, columns=close.columns)
    for s, d, r in zip(splits["symbol"], pd.to_datetime(splits["date"]), splits["ratio"]):
        if s in facteur.columns and r is not None and np.isfinite(r) and r > 0:
            facteur.loc[facteur.index < d, s] *= float(r)
    return close * facteur


def en_actions_entieres(montants: dict, prix, budget: float) -> tuple[dict, float]:
    """Actions entières (§ 4.73), même règle que l'appli (strategy.ts, completerEntieres) : nombre d'actions arrondi vers le bas,
    puis le reliquat achète une action de plus, une par une, pour la ligne la plus en retard sur son montant qui reste abordable.
    Renvoie ({titre: montant investi en €}, reste non investi)."""
    def p_(k) -> float:
        x = prix.get(k) if hasattr(prix, "get") else None
        return float(x) if x is not None and np.isfinite(x) and x > 0 else 0.0
    p = {k: p_(k) for k in montants}
    inv = {k: (np.floor(m / p[k] + 1e-9) * p[k] if p[k] > 0 and m > 0 else 0.0) for k, m in montants.items()}
    reste = budget - sum(inv.values())
    for _ in range(10000):
        cand = [k for k, m in montants.items() if p[k] > 0 and m - inv[k] > 1e-9 and p[k] <= reste + 1e-9]
        if not cand:
            break
        k = max(cand, key=lambda s: (montants[s] - inv[s], s))
        inv[k] += p[k]
        reste -= p[k]
    return {k: float(v) for k, v in inv.items() if v > 0}, float(reste)


def apports_reel(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str, variante: str = "hybride", base: str = "sp500",
                 mode: str = "figee", apport: float = APPORT, mois_apports=MOIS_APPORTS, revision_mois: int = 6,
                 frais_ordre: float = FRAIS_ORDRE, ecart: float = ECART_PRIX, seuil_ligne: float = SEUIL_LIGNE,
                 rf_jour: pd.Series | None = None, n_lignes: int | None = None, prix_entiers: pd.DataFrame | None = None,
                 coupure: str = "2015-12-31") -> dict:
    """Rejoue, jour par jour et en euros, un portefeuille nourri par des apports réguliers (§ 4.70).
    Révision tous les `revision_mois` mois : remise à la cible de la révision (apport du jour compris), ventes permises.
    Apport hors révision, sans rien vendre : vers la cible de la dernière révision (mode « figee », A) ou vers la dernière
    recommandation disponible à cette date (mode « recalculee », B). Entre deux révisions, remise à la cible de la révision
    si une ligne dépasse `seuil_ligne` (comme l'appli), pour A comme pour B.
    § 4.73 : `n_lignes`, chaque apport hors révision ne va qu'aux n lignes les plus en retard ; `prix_entiers` (prix réels du
    jour, voir prix_nominaux), chaque achat en actions entières, le reste gardé en espèces sans intérêts jusqu'à l'apport suivant.
    `coupure` : dernier jour de la première moitié.
    Renvoie les mesures et `_indice` : rendement pondéré par le temps (frais compris, apports exclus), base 1."""
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]).sort_values("date") if "poids" in g else g.iloc[0:0]
    if g.empty:
        return {}
    ret = px.pct_change().fillna(0.0)
    recos = {pd.Timestamp(d): dict(p) for d, p in zip(g["date"], g["poids"])}
    dates_recos = sorted(recos)
    revisions = set(dates_revision(dates_recos, revision_mois))
    jours = ret.index[(ret.index > dates_recos[0]) & (ret.index <= dates_recos[-1] + pd.Timedelta(days=31))]
    vus_mois, dates_apport = set(), set()
    for j_ in jours:                                   # premier jour de bourse de chaque mois d'apport
        cle = (j_.year, j_.month)
        if j_.month in mois_apports and cle not in vus_mois:
            vus_mois.add(cle)
            dates_apport.add(j_)
    detenu: dict[str, float] = {}
    cible_rev: dict = {}
    derniere: dict = {}
    j, verse, frais, n_ordres = 0, 0.0, 0.0, 0
    v_apres, liquide, demarre = 0.0, 0.0, False          # liquide : espèces non investies (actions entières seulement)
    indice, points, lignes, ecarts, parts_liquide = 1.0, [], [], [], []
    rf_j = rf_jour.reindex(ret.index).ffill().fillna(0.0) if rf_jour is not None else None
    pe = prix_entiers.reindex(ret.index).ffill() if prix_entiers is not None else None

    def payer(achats: dict) -> float:
        nonlocal frais, n_ordres
        ordres = sum(1 for m in achats.values() if m >= 1.0)
        cout = ordres * frais_ordre + sum(achats.values()) * ecart
        frais += cout
        n_ordres += ordres
        return cout

    def remettre(total: float, cible: dict, jour) -> None:
        nonlocal detenu, frais, n_ordres, liquide
        avant = {k: v / total for k, v in detenu.items()} if total > 0 else {}
        cout, ordres, _ = frais_et_ordres(avant, cible, total, frais_ordre, ecart)
        prevus = {k: w * (total - cout) for k, w in cible.items() if w > 0}
        if pe is None:
            frais += cout
            n_ordres += ordres
            detenu, liquide = prevus, 0.0
            return
        # Actions entières : montants prévus après les frais estimés, puis frais comptés sur les échanges réels ; un découvert de
        # quelques euros reste possible, il est repris sur l'apport suivant
        nouveau, _ = en_actions_entieres(prevus, pe.loc[jour], total - cout)
        echanges = {k: abs(nouveau.get(k, 0.0) - detenu.get(k, 0.0)) for k in set(nouveau) | set(detenu)}
        ordres_reels = sum(1 for v in echanges.values() if v >= 1.0)
        cout_reel = ordres_reels * frais_ordre + sum(echanges.values()) * ecart
        frais += cout_reel
        n_ordres += ordres_reels
        detenu, liquide = nouveau, total - sum(nouveau.values()) - cout_reel

    for jour in jours:
        # 1. Marché du jour sur les lignes détenues
        for k in list(detenu):
            detenu[k] *= 1 + (float(ret.at[jour, k]) if k in ret.columns else 0.0)
        v_marche = sum(detenu.values()) + liquide
        # 2. Nouvelles recommandations publiées avant ce jour (révision ou simple recalcul)
        revise = publie = False
        while j < len(dates_recos) and dates_recos[j] < jour:
            d = dates_recos[j]
            derniere, publie = recos[d], True
            if d in revisions:
                cible_rev, revise = recos[d], True
            j += 1
        a = apport if (jour in dates_apport or (not demarre and cible_rev)) else 0.0
        if a and not cible_rev:
            a = 0.0                                    # pas encore de cible : on attend la première révision
        verse += a
        # 3. Révision (ou ligne au-delà du seuil) : remise à la cible de la révision, apport compris ; sinon apport sans vendre
        # contrôle du seuil par ligne aux dates de recommandation, comme backtest_reel
        trop = bool(publie and detenu and v_marche > 0 and max(detenu.values()) / v_marche > seuil_ligne)
        if cible_rev and (revise or trop or (not demarre and a)):
            remettre(v_marche + a, cible_rev, jour)
            demarre = True
        elif a:
            cible = cible_rev if mode == "figee" else (derniere or cible_rev)
            if pe is None:
                achats = achats_argent_neuf(detenu, cible, a, n_lignes)
                cout = payer(achats)
                reste = a - cout
                tot = sum(achats.values()) or 1.0
                for k, m in achats.items():
                    detenu[k] = detenu.get(k, 0.0) + m * reste / tot
            else:
                # Actions entières : espèces gardées + apport ; frais réservés pour chaque ligne prévue, comme l'appli (planAchat)
                budget = a + liquide
                achats = achats_argent_neuf(detenu, cible, budget, n_lignes)
                net = max(0.0, budget - sum(1 for m in achats.values() if m > 0) * frais_ordre - budget * ecart)
                prevus = {k: m * net / budget for k, m in achats.items()} if budget > 0 else {}
                inv, _ = en_actions_entieres(prevus, pe.loc[jour], net)
                cout = payer(inv)
                liquide = budget - sum(inv.values()) - cout
                for k, m in inv.items():
                    detenu[k] = detenu.get(k, 0.0) + m
        v_fin = sum(detenu.values()) + liquide
        # 4. Rendement pondéré par le temps : frais compris, apports exclus
        if v_apres > 0:
            indice *= (v_fin - a) / v_apres
        v_apres = v_fin
        if v_fin > 0:
            points.append((jour, indice))
            lignes.append(sum(1 for v in detenu.values() if v > 0.01 * v_fin))
            if cible_rev:                              # part du portefeuille mal placée, espèces comprises (§ 4.73)
                tw = sum(w for w in cible_rev.values() if w > 0)
                c = {k: w / tw for k, w in cible_rev.items() if w > 0}
                ecarts.append(0.5 * (sum(abs(detenu.get(k, 0.0) / v_fin - c.get(k, 0.0)) for k in set(c) | set(detenu))
                                     + abs(liquide) / v_fin))
                parts_liquide.append(liquide / v_fin)
    idx = pd.Series(dict(points))
    if len(idx) < 22:
        return {}
    rf_an = 0.0
    if rf_j is not None:
        rr = rf_j.reindex(idx.index).fillna(0.0)
        rf_an = float((1 + rr).prod() ** (252 / len(rr)) - 1)

    def bloc(debut=None, fin=None) -> dict:
        m = mesures_valeurs(idx, debut, fin)
        if not m:
            return {}
        r = _periode(idx, debut, fin).pct_change().dropna()
        vol = float(r.std() * np.sqrt(252))
        m.update({"volatilite": vol, "sharpe": (m["rendement_net"] - rf_an) / vol if vol else None})
        return m

    annees = len(idx) / 252
    debut_2 = (pd.Timestamp(coupure) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    return {"mode": mode, "frais_ordre": frais_ordre, "apport": apport, "n_lignes": n_lignes, "entieres": pe is not None,
            "total": bloc(), "moitie_1": bloc(None, coupure), "moitie_2": bloc(debut_2, None), "coupure": coupure,
            "valeur_finale": float(v_apres), "verse": float(verse), "ordres_par_an": n_ordres / annees,
            "frais_par_an": frais / annees, "frais_total": float(frais), "lignes_moyenne": float(np.mean(lignes)) if lignes else None,
            "ecart_cible_moyen": float(np.mean(ecarts)) if ecarts else None,
            "liquide_moyen": float(np.mean(parts_liquide)) if parts_liquide else None, "_indice": idx}


def marge_walk_forward(res: pd.DataFrame, px: pd.DataFrame, limite: float, variante: str = "hybride",
                       base: str = "sp500", revision_mois: int = 6, q: float = 0.70, min_hist: int = 4) -> dict:
    """Marge de sécurité apprise sur le passé (docs/METHODE.md § 4.9, règle 3) : à chaque révision, on vise
    limite x m avec m = 1 / quantile q du rapport (risque réel / risque prévu) des semestres PASSÉS.
    Retourne la part des semestres où la limite a été respectée, avec et sans marge, et la marge actuelle."""
    fr = res.attrs.get("frontieres", {})
    dates = sorted(d for (d, b, v) in fr if b == base and v == variante)
    revs = dates_revision(dates, revision_mois)
    ret = px.pct_change()
    rapports, avec, sans, ms = [], [], [], []
    for k, d in enumerate(revs):
        fin = revs[k + 1] if k + 1 < len(revs) else None
        cand, pts = fr[(d, base, variante)]
        m = 1.0 / float(np.quantile(rapports, q)) if len(rapports) >= min_hist else 1.0
        m = float(np.clip(m, 0.5, 1.5))
        periode = ret[(ret.index > d) & ((ret.index <= fin) if fin is not None else True)]
        if len(periode) < 60:
            continue

        def reel(pt):
            w = pd.Series(pt["poids"])
            cols = w.index.intersection(periode.columns)
            r = periode[cols].fillna(0.0) @ w[cols]
            return float(r.std() * np.sqrt(252))
        pt_m = _choisir(pts, limite * m)
        pt_0 = _choisir(pts, limite)
        v_m, v_0 = reel(pt_m), reel(pt_0)
        if len(rapports) >= min_hist:                     # mesure seulement quand la marge est apprise
            avec.append(v_m <= limite)
            sans.append(v_0 <= limite)
            ms.append(m)
        rapports.append(v_0 / pt_0["volatilite"] if pt_0["volatilite"] > 0 else 1.0)
    m_actuelle = float(np.clip(1.0 / np.quantile(rapports, q), 0.5, 1.5)) if len(rapports) >= min_hist else 1.0
    return {"limite": limite, "part_respectee_avec_marge": float(np.mean(avec)) if avec else None,
            "part_respectee_sans_marge": float(np.mean(sans)) if sans else None, "n_semestres": len(avec),
            "marge_actuelle": m_actuelle, "marge_moyenne": float(np.mean(ms)) if ms else None,
            "rapport_reel_prevu_median": float(np.median(rapports)) if rapports else None}


# ------------------------------------------------------------------------------
# Suivi réel depuis la révision : la zone habituelle tient-elle ? (docs/METHODE.md § 4.44)
# ------------------------------------------------------------------------------
Z_SUIVI = 1.645                      # zone à 90 % si le risque propre suit une loi normale
HORIZONS_SUIVI = (21, 63, 126)       # 1, 3 et 6 mois de bourse
PORTEFEUILLES_SUIVI = ("sharpe_max", "risque_12", "risque_15")


def ecart_suivi(px: pd.DataFrame, poids: dict, d, h: int, indice: str | None = None,
                jours: int = pf.JOURS_ESTIMATION) -> dict | None:
    """Portefeuille acheté à la clôture de d et gardé tel quel h séances : rentabilité réelle contre l'attendu vu l'indice.
    attendu = β_p r_indice (taux sans risque pris à 0 au laboratoire) ; zone ± Z σ_propre √t ; β_p, σ_p et σ_indice sur les
    3 ans précédant d (rentabilités quotidiennes du portefeuille de la date). Comme l'appli (§ 4.44).
    `indice` : par défaut l'indice du passage, lu à l'appel (et non figé à l'import : revue § D2)."""
    indice = indice or mh.indice()
    d = pd.Timestamp(d)
    if indice not in px or d not in px.index:
        return None
    i = px.index.get_loc(d)
    if i < jours or i + h >= len(px):
        return None
    w = pd.Series(poids, dtype=float)
    w = w[w.index.intersection(px.columns)]
    if w.sum() <= 0:
        return None
    w = w / w.sum()
    cols = list(w.index)
    passe = px.iloc[i - jours:i + 1][cols + [indice]].ffill(limit=5).pct_change().iloc[1:]
    rp = passe[cols].fillna(0.0).values @ w.values
    rm = passe[indice].fillna(0.0).values
    var_m = float(np.var(rm, ddof=1))
    if var_m <= 0:
        return None
    beta = float(np.cov(rp, rm, ddof=1)[0, 1] / var_m)
    propre = float(np.sqrt(max(float(np.var(rp, ddof=1)) - beta ** 2 * var_m, 0.0) * pf.JOURS))
    futur = px.iloc[i:i + h + 1][cols + [indice]].ffill()
    croissance = futur.iloc[-1] / futur.iloc[0]
    r_p = float((croissance[cols].fillna(1.0) * w).sum() - 1)
    r_m = float(croissance[indice] - 1)
    attendu = beta * r_m
    demi = Z_SUIVI * propre * np.sqrt(h / pf.JOURS)
    return {"r_p": r_p, "r_m": r_m, "beta": beta, "attendu": attendu, "demi_zone": float(demi),
            "position": 0 if abs(r_p - attendu) <= demi else (1 if r_p > attendu else -1)}


def couverture_suivi(res: pd.DataFrame, px: pd.DataFrame, variante: str = "hybride", base: str = "sp500",
                     portefeuilles=PORTEFEUILLES_SUIVI, horizons=HORIZONS_SUIVI, indice: str | None = None) -> dict:
    """Part des dates où l'écart réel tombe dans la zone habituelle (attendu : 90 %), par portefeuille et par horizon,
    au-dessus et en dessous, demi-largeur médiane de la zone ; moyennes des portefeuilles par horizon (§ 4.44)."""
    indice = indice or mh.indice()
    g = res[(res["variante"] == variante) & (res["base"] == base) & res["portefeuille"].isin(portefeuilles)]
    g = g.dropna(subset=["poids"]) if "poids" in g else g.iloc[0:0]
    parts, dessus, dessous, n, demi = {}, {}, {}, {}, {}
    for nom in portefeuilles:
        lignes = g[g["portefeuille"] == nom]
        parts[nom], dessus[nom], dessous[nom], n[nom], demi[nom] = {}, {}, {}, {}, {}
        for h in horizons:
            e = [x for d, p in zip(lignes["date"], lignes["poids"]) if (x := ecart_suivi(px, p, d, h, indice))]
            k = str(h)
            pos = np.array([x["position"] for x in e])
            n[nom][k] = len(e)
            parts[nom][k] = float(np.mean(pos == 0)) if len(e) else None
            dessus[nom][k] = float(np.mean(pos == 1)) if len(e) else None
            dessous[nom][k] = float(np.mean(pos == -1)) if len(e) else None
            demi[nom][k] = float(np.median([x["demi_zone"] for x in e])) if e else None
    moyennes = {}
    for h in horizons:
        v = [parts[nom][str(h)] for nom in portefeuilles if parts[nom][str(h)] is not None]
        moyennes[str(h)] = float(np.mean(v)) if v else None
    return {"parts": parts, "au_dessus": dessus, "en_dessous": dessous, "n": n, "demi_zone_mediane": demi,
            "moyennes": moyennes, "z": Z_SUIVI, "variante": variante}


def vol_en_euros(vol_usd: float, w: pd.Series, c: pd.Series, var_f: float) -> float:
    """Risque vu d'euros (METHODE § 4.43) : √(σ²_$ + 2 Σ w_i c_i + σ_f²). Même calcul que l'appli (`change.vuDEuros`),
    vérifié par la fixture commune mobile/src/fixtures/risque-euros-cas.json (revue de décembre 2026, § D4)."""
    return float(np.sqrt(max(vol_usd ** 2 + 2 * float(w @ c) + var_f, 1e-12)))


def points_en_euros(pts: list[dict], ret_usd: pd.DataFrame, f: pd.Series, d) -> list[dict] | None:
    """Risque prévu vu d'euros de chaque point de la frontière (METHODE § 4.43) : σ²_$ + 2 Σ w_i c_i + σ_f², avec σ_f et
    c_i mesurés sur les 3 ans précédant la révision d. None si le change manque sur plus de 10 % de ces jours."""
    passe = ret_usd[ret_usd.index <= d].iloc[-pf.JOURS_ESTIMATION:]
    ff = f.reindex(passe.index)
    ok = ff.notna()
    if len(passe) < 250 or ok.mean() < 0.9:
        return None
    X, ff = passe[ok].fillna(0.0), ff[ok]
    var_f = float(ff.var() * 252)
    cols = sorted({c for pt in pts for c in pt["poids"]} & set(X.columns))
    c = (X[cols] - X[cols].mean()).mul(ff - ff.mean(), axis=0).sum() / max(len(ff) - 1, 1) * 252
    out = []
    for pt in pts:
        w = pd.Series(pt["poids"]).reindex(cols).fillna(0.0)
        out.append({**pt, "volatilite": vol_en_euros(pt["volatilite"], w, c, var_f)})
    return out


def marge_change(res: pd.DataFrame, px: pd.DataFrame, v: pd.Series, limite: float, variante: str = "hybride",
                 base: str = "sp500", revision_mois: int = 6, prevision: str = "usd", apprentissage: str = "usd",
                 evaluation: str = "eur", q: float = 0.70, min_hist: int = 4) -> dict:
    """Marge de « Je limite le risque » quand le risque réel est mesuré en euros (METHODE § 4.43), même règle que
    marge_walk_forward (§ 4.9, règle 3). px : cours ajustés en dollars ; v : valeur d'un dollar en euros aux dates de px.
    prevision : risque prévu en dollars ou vu d'euros ; apprentissage : risque réel qui apprend la marge ;
    evaluation : risque réel comparé à la limite. (usd, usd, usd) redonne marge_walk_forward."""
    fr = res.attrs.get("frontieres", {})
    dates = sorted(d for (d, b, var) in fr if b == base and var == variante)
    revs = dates_revision(dates, revision_mois)
    v = v.reindex(px.index)
    ret = {"usd": px.pct_change(), "eur": px.mul(v, axis=0).pct_change()}
    f = v.pct_change()
    rapports, avec, ms, n_sans_change = [], [], [], 0
    for k, d in enumerate(revs):
        fin = revs[k + 1] if k + 1 < len(revs) else None
        cand, pts = fr[(d, base, variante)]
        if prevision == "eur":
            pts = points_en_euros(pts, ret["usd"], f, d)
            if pts is None:
                n_sans_change += 1
                continue
        m = 1.0 / float(np.quantile(rapports, q)) if len(rapports) >= min_hist else 1.0
        m = float(np.clip(m, 0.5, 1.5))

        def periode(dev):
            r = ret[dev]
            return r[(r.index > d) & ((r.index <= fin) if fin is not None else True)]

        if len(periode("usd")) < 60:
            continue

        def reel(pt, dev):
            p = periode(dev)
            w = pd.Series(pt["poids"])
            cols = w.index.intersection(p.columns)
            return float((p[cols].fillna(0.0) @ w[cols]).std() * np.sqrt(252))
        pt_m, pt_0 = _choisir(pts, limite * m), _choisir(pts, limite)
        if len(rapports) >= min_hist:
            avec.append(reel(pt_m, evaluation) <= limite)
            ms.append(m)
        rapports.append(reel(pt_0, apprentissage) / pt_0["volatilite"] if pt_0["volatilite"] > 0 else 1.0)
    m_actuelle = float(np.clip(1.0 / np.quantile(rapports, q), 0.5, 1.5)) if len(rapports) >= min_hist else 1.0
    return {"limite": limite, "prevision": prevision, "apprentissage": apprentissage, "evaluation": evaluation,
            "part_respectee_avec_marge": float(np.mean(avec)) if avec else None, "n_semestres": len(avec),
            "marge_actuelle": m_actuelle, "marge_moyenne": float(np.mean(ms)) if ms else None,
            "rapport_reel_prevu_median": float(np.median(rapports)) if rapports else None,
            "revisions_sans_change": n_sans_change}


def couverture_fourchette(res: pd.DataFrame, px: pd.DataFrame, nom_pf: str = "sharpe_max", variante: str = "ia",
                          base: str = "sp500", z: float = 1.6449) -> dict:
    """La fourchette à 1 an de l'appli (log-normale, 5 % / 95 %) contient-elle bien 90 % des résultats ?
    Pour chaque date : portefeuille gardé 1 an, comparé aux bornes calculées avec le risque prévu et la
    rentabilité de long terme (hypothèse CAPM)."""
    g = res[(res["portefeuille"] == nom_pf) & (res["variante"] == variante) & (res["base"] == base)]
    g = g.dropna(subset=["poids"]) if "poids" in g else g.iloc[0:0]
    bas = haut = n = 0
    for _, l in g.iterrows():
        d = pd.Timestamp(l["date"])
        i = px.index.searchsorted(d, side="right")
        if i + 252 > len(px):
            continue
        fen = px.iloc[i - 1:i + 252]
        syms = [s for s in l["poids"] if s in fen.columns]
        if not syms:
            continue
        w = np.array([l["poids"][s] for s in syms])
        r1 = float(((fen[syms].iloc[-1] / fen[syms].iloc[0]).fillna(1).values @ w) / w.sum() - 1)
        sig, mu = l["vol_prevue"], l.get("rendement_attendu", 0.08)
        m = np.log1p(mu) - sig ** 2 / 2
        q05, q95 = np.expm1(m - z * sig), np.expm1(m + z * sig)
        bas += r1 < q05
        haut += r1 > q95
        n += 1
    return {"n": n, "part_sous_mauvais_cas": bas / n if n else None, "part_au_dessus_bon_cas": haut / n if n else None,
            "attendu": 0.05}


def comparer_bases(res: pd.DataFrame, nom_pf: str = "sharpe_max", variante: str = "hist_3a") -> dict:
    """Base large (sp500) contre ancienne base (momentum40), mêmes mois : rendement, risque,
    rendement / risque, perte maximale, poids du premier secteur, et l'indice en repère.
    t : écart mensuel de rendement ajusté du risque (rendement / volatilité réelle), apparié."""
    def serie(base, pf_, var):
        g = res[(res["base"] == base) & (res["portefeuille"] == pf_) & (res["variante"] == var)]
        return g.drop_duplicates("date").set_index("date")

    def bilan(g):
        r = g["rendement"]
        courbe = (1 + r).cumprod()
        an = float(courbe.iloc[-1] ** (12 / len(r)) - 1)
        vol = float(r.std() * np.sqrt(12))
        return {"rendement_annuel": an, "volatilite": vol, "rendement_risque": an / vol if vol > 0 else None,
                "perte_max": float((courbe / courbe.cummax() - 1).min()),
                "poids_secteur_max": float(g["poids_secteur_max"].mean()) if g["poids_secteur_max"].notna().any() else None,
                "n_mois": int(len(r))}
    large, ancien = serie("sp500", nom_pf, variante), serie("momentum40", nom_pf, variante)
    communs = large.index.intersection(ancien.index)
    out = {"sp500": bilan(large.loc[communs]), "momentum40": bilan(ancien.loc[communs])}
    idx = serie("sp500", "indice", "indice")
    if not idx.empty:
        out["indice"] = bilan(idx.loc[idx.index.intersection(communs)])
    # Écart mensuel de rendement (large − ancien), apparié sur les mêmes mois
    d = (large.loc[communs, "rendement"] - ancien.loc[communs, "rendement"]).dropna()
    out["ecart"] = {"rendement_mensuel": float(d.mean()),
                    "t": float(d.mean() / d.std() * np.sqrt(len(d))) if d.std() > 0 else 0.0,
                    "part_mois_meilleurs": float((d > 0).mean())}
    return out


def resume(res: pd.DataFrame) -> dict:
    """Moyennes par variante et comparaisons appariées (mêmes mois) de l'IA contre les deux autres."""
    out = {}
    for nom_pf, g in res[res["portefeuille"] != "indice"].drop(columns=["poids"], errors="ignore").groupby("portefeuille"):
        tab = g.pivot_table(index="date", columns="variante", values="vol_reelle")
        prev = g.pivot_table(index="date", columns="variante", values="vol_prevue")
        rend = g.pivot_table(index="date", columns="variante", values="rendement")
        bloc = {"n_mois": int(len(tab)), "variantes": {}}
        for v in VARIANTES:
            if v not in tab:
                continue
            erreur = (prev[v] - tab[v]).abs() / tab[v]
            bloc["variantes"][v] = {
                "vol_reelle": float(tab[v].mean()), "vol_prevue": float(prev[v].mean()),
                "erreur_prevision": float(erreur.mean()),
                "rendement_annuel": float((1 + rend[v]).prod() ** (12 / max(1, len(rend))) - 1),
            }
        for ref in ["hist_3a", "naif_3m"]:
            if ref in tab and "ia" in tab:
                d = (tab["ia"] - tab[ref]).dropna()
                bloc[f"ia_vs_{ref}"] = {
                    "ecart_vol": float(d.mean()),
                    "t": float(d.mean() / d.std() * np.sqrt(len(d))) if d.std() > 0 else 0.0,
                    "part_mois_moins_risque": float((d < 0).mean()),
                }
        out[nom_pf] = bloc
    return out
