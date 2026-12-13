# marches.py
# ==============================================================================
# MARCHÉS : ce qui diffère entre le portefeuille américain et le portefeuille « Europe · PEA » (docs/METHODE.md § 4.40)
# La méthode est la même ; seuls changent l'univers, l'indice de marché, le taux sans risque, la volatilité implicite
# et les tables où l'on écrit. Le marché américain garde exactement ses noms de tables et de clés d'avant.
# ==============================================================================
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Marche:
    code: str                    # "us" | "eu"
    nom: str                     # affiché dans les journaux et le texte de la méthode
    indice: str                  # symbole Yahoo de l'indice de marché (bêta, CAPM, courbe de comparaison)
    indice_crises: str           # où l'on repère sommets et creux des crises rejouées (§ 14)
    libelle_indice: str          # texte de la méthode : « titres du S&P 500 », « titres de la zone euro »
    filtre_indice: str | None    # valeur de la colonne `indice` des candidats par défaut (None : tous les titres hors ETF)
    reco_id: int                 # ligne de portefeuille_recommande et de market_overview
    suffixe: str                 # suffixe des tables et des kinds/noms d'essais ("" pour les États-Unis)
    serie_taux: str              # série FRED du taux sans risque (§ 2.1)
    taux_repli: float            # repli et taux fixe du laboratoire
    vol_implicite: str           # VIX ou VSTOXX (« Humeur du marché »)
    plafond_secteur: float | None = None   # poids maximal d'un secteur (§ 4.53 : adopté en Europe, pas aux États-Unis)

    def table(self, nom: str) -> str:
        return nom + self.suffixe

    def kind(self, nom: str) -> str:
        return nom + self.suffixe


US = Marche(code="us", nom="États-Unis", indice="SPY", indice_crises="SPY", libelle_indice="S&P 500", filtre_indice="S&P 500", reco_id=1,
            suffixe="", serie_taux="DGS3MO", taux_repli=0.0435, vol_implicite="^VIX")

# Choix du § 4.40 après vérification (data/europe_verification.md) :
#  - indice : iShares EURO STOXX (DE), ETF large de la zone euro, dividendes compris ; aucun ETF n'a de cours Yahoo avant 2008 ;
#  - crises : EURO STOXX 50 (indice), le seul qui couvre le sommet d'octobre 2007 ;
#  - volatilité implicite : Yahoo ne sert pas le VSTOXX, donc le VIX, affiché « VIX (États-Unis) ».
EU = Marche(code="eu", nom="Europe (zone euro, PEA)", indice="EXSI.DE", indice_crises="^STOXX50E", libelle_indice="zone euro",
            filtre_indice=None, reco_id=2, suffixe="_eu", serie_taux="ECBESTRVOLWGTTRMDMNRT", taux_repli=0.02,
            vol_implicite="^VIX", plafond_secteur=0.30)

# Marché du calcul en cours (revue de décembre 2026, § D2). Autrefois une variable globale `modele_horizon.INDICE`,
# réécrite puis remise à la main ; c'est désormais l'objet `Marche` entier, porté par une variable de contexte : `sur_le_marche`
# le remet à la fin même en cas d'erreur, et un calcul lancé dans un autre fil d'exécution garde son propre marché.
_COURANT: ContextVar[Marche] = ContextVar("marche", default=US)


def courant() -> Marche:
    """Marché du calcul en cours : les États-Unis, sauf dans un `with sur_le_marche(EU)`."""
    return _COURANT.get()


@contextmanager
def sur_le_marche(marche: Marche):
    """Calcule sur `marche` (indice du bêta, du CAPM et de la courbe de comparaison) le temps du bloc. Le marché précédent est
    rétabli à la sortie, même en cas d'erreur : le passage européen ne doit jamais laisser EXSI.DE à la place de SPY
    (§ 4.47, § 4.49)."""
    jeton = _COURANT.set(marche)
    try:
        yield marche
    finally:
        _COURANT.reset(jeton)


FICHIER_ZONE_EURO = RACINE / "data" / "zone_euro.csv"


def univers_zone_euro(fichier: Path = FICHIER_ZONE_EURO) -> pd.DataFrame:
    """[symbol, nom, secteur, indice, pays, is_etf] : les titres de data/zone_euro.csv, plus l'indice de marché (ETF)."""
    u = pd.read_csv(fichier)
    u = u[["symbol", "nom", "secteur", "indice", "pays"]].copy()
    u["is_etf"] = False
    etf = pd.DataFrame([{"symbol": EU.indice, "nom": "Indice de marché (zone euro)", "secteur": None, "indice": "ETF",
                         "pays": None, "is_etf": True}])
    return pd.concat([u, etf], ignore_index=True).drop_duplicates("symbol")
