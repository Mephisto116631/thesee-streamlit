"""Univers « Europe · PEA » : grandes valeurs de la zone euro, cotées en euros, éligibles au PEA (docs/METHODE.md § 4.40).

Outil manuel (relancé chaque trimestre par le workflow « Europe — données ») : lit la composition actuelle des grands indices
de la zone euro sur Wikipedia, interroge Yahoo pour le pays du siège, la devise, le secteur et le volume, applique la règle
d'éligibilité, retire les doublons de cotation, puis écrit data/zone_euro.csv et un rapport lisible (data/zone_euro_rapport.md).
La synchronisation lit seulement le CSV : aucune page web n'est lue à chaque passage.

    python outils/univers_zone_euro.py
"""
from __future__ import annotations

import re
import sys
import time
import unicodedata
from io import StringIO
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
FICHIER = RACINE / "data" / "zone_euro.csv"
RAPPORT = RACINE / "data" / "zone_euro_rapport.md"

# indice -> (page Wikipedia, suffixe Yahoo de la place)
# indice -> (page Wikipedia, suffixe Yahoo de la place, nombre de membres attendu : sert à choisir le bon tableau)
INDICES = {
    "CAC 40": ("https://en.wikipedia.org/wiki/CAC_40", ".PA", 40),
    "DAX": ("https://en.wikipedia.org/wiki/DAX", ".DE", 40),
    "FTSE MIB": ("https://en.wikipedia.org/wiki/FTSE_MIB", ".MI", 40),
    "IBEX 35": ("https://en.wikipedia.org/wiki/IBEX_35", ".MC", 35),
    "AEX": ("https://en.wikipedia.org/wiki/AEX_index", ".AS", 25),
    "BEL 20": ("https://en.wikipedia.org/wiki/BEL_20", ".BR", 20),
    "PSI": ("https://en.wikipedia.org/wiki/PSI-20", ".LS", 16),
    "ATX": ("https://en.wikipedia.org/wiki/Austrian_Traded_Index", ".VI", 20),
    "OMX Helsinki 25": ("https://en.wikipedia.org/wiki/OMX_Helsinki_25", ".HE", 25),
    "ISEQ 20": ("https://en.wikipedia.org/wiki/ISEQ_20", ".IR", 20),
}
SUFFIXES = {v[1] for v in INDICES.values()}
# Pays de la place de cotation : utilisé seulement quand Yahoo ne donne pas le pays du siège (exemple : Michelin)
PAYS_DES_PLACES = {"PA": "France", "DE": "Germany", "MI": "Italy", "MC": "Spain", "AS": "Netherlands", "BR": "Belgium",
                   "LS": "Portugal", "VI": "Austria", "HE": "Finland", "IR": "Ireland"}
# Liquidité minimale (§ 4.40, ajout du 05/12/2026) : un titre peu échangé a des cours figés certains jours, ce qui
# sous-estime son risque et son bêta, et l'optimisation le favoriserait à tort.
LIQUIDITE_MIN_EUR = 1_000_000
# Symboles Yahoo vérifiés à la main, pour des noms que la recherche Yahoo ne trouve pas ou des codes de page qui ne sont
# pas des symboles Yahoo (clé : morceau du nom normalisé). Le symbole est ensuite contrôlé comme les autres.
SYMBOLES_MANUELS = {
    "erste": "EBS.VI", "raiffeisen": "RBI.VI", "evn": "EVN.VI", "austrian post": "POST.VI", "osterreichische post": "POST.VI",
    "schoeller bleckmann": "SBO.VI", "immofinanz": "IIA.VI", "do": "DOC.VI", "ryanair": "RYA.IR", "aperam": "APAM.AS",
}

# Union européenne + EEE (Islande, Liechtenstein, Norvège), noms de pays tels que Yahoo les écrit
PAYS_ELIGIBLES = {
    "Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czech Republic", "Czechia", "Denmark", "Estonia", "Finland",
    "France", "Germany", "Greece", "Hungary", "Ireland", "Italy", "Latvia", "Lithuania", "Luxembourg", "Malta",
    "Netherlands", "Poland", "Portugal", "Romania", "Slovakia", "Slovenia", "Spain", "Sweden",
    "Iceland", "Liechtenstein", "Norway",
}
# Siège statutaire dans l'UE alors que Yahoo donne le siège opérationnel (règle écrite au § 4.40)
EXCEPTIONS_SIEGE = {
    "STMicroelectronics": "N.V. immatriculée aux Pays-Bas (siège opérationnel à Genève)",
}

# Secteurs Yahoo -> secteurs GICS (mêmes noms que les titres américains de l'appli)
SECTEURS_GICS = {
    "Technology": "Information Technology",
    "Financial Services": "Financials",
    "Healthcare": "Health Care",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Industrials": "Industrials",
    "Basic Materials": "Materials",
    "Energy": "Energy",
    "Utilities": "Utilities",
    "Real Estate": "Real Estate",
    "Communication Services": "Communication Services",
}

_COL_TICKER = re.compile(r"ticker|symbol|code", re.I)
_COL_NOM = re.compile(r"company|name|constituent|security|société", re.I)
_COL_SECTEUR = re.compile(r"sector|industry|icb|gics", re.I)
_COL_HISTORIQUE = re.compile(r"period|former|removed|added|deleted|replaced|left|date|year|since", re.I)
_EN_COURS = re.compile(r"present|current|today|now|–\s*$|-\s*$", re.I)


# ------------------------------------------------------------------------------
# Fonctions pures (testées sans réseau)
# ------------------------------------------------------------------------------
def _texte(c) -> str:
    return " ".join(str(x) for x in c) if isinstance(c, tuple) else str(c)


def colonnes(df: pd.DataFrame) -> dict[str, str | None]:
    """Colonnes ticker / nom / secteur d'un tableau de composition (None si absente)."""
    def trouver(motif):
        return next((c for c in df.columns if motif.search(_texte(c))), None)
    return {"ticker": trouver(_COL_TICKER), "nom": trouver(_COL_NOM), "secteur": trouver(_COL_SECTEUR)}


def membres_actuels(t: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """(tableau, suspect). Un tableau avec une colonne de période (« Period in BEL 20 », « Added »…) mêle souvent anciens
    et actuels membres : on garde les lignes dont la période est ouverte (« present », « 2015– »). S'il n'y en a aucune,
    le tableau est gardé tel quel mais « suspect » : un autre tableau sans période lui est préféré."""
    col = next((c for c in t.columns if _COL_HISTORIQUE.search(_texte(c))), None)
    if col is None:
        return t, False
    x = t[col].iloc[:, 0] if isinstance(t[col], pd.DataFrame) else t[col]
    garde = x.map(lambda v: bool(_EN_COURS.search(str(v))) if pd.notna(v) else False)
    if garde.any():
        return t[garde.values].reset_index(drop=True), False
    return t, True


def choisir_table(tables: list[pd.DataFrame], taille: int | None = None, n_min: int = 12, n_max: int = 70) -> pd.DataFrame | None:
    """Le tableau de composition actuelle : une colonne nom (et si possible ticker), entre n_min et n_max lignes, sans
    anciens membres. Préférence au tableau qui a un ticker, puis au nombre de lignes le plus proche de la taille attendue
    de l'indice (sans taille : au plus grand)."""
    candidats = []
    for t in tables:
        if colonnes(t)["nom"] is None:
            continue
        t, suspect = membres_actuels(t)
        if not n_min <= len(t) <= n_max:
            continue
        proche = -abs(len(t) - taille) if taille else len(t)
        candidats.append((not suspect, colonnes(t)["ticker"] is not None, proche, t))
    if not candidats:
        return None
    candidats.sort(key=lambda x: x[:3], reverse=True)
    return candidats[0][3]


def symbole_manuel(nom: str) -> str | None:
    """Symbole vérifié à la main pour un nom de société (SYMBOLES_MANUELS), sinon None."""
    n = nom_normalise(nom)
    for k, v in SYMBOLES_MANUELS.items():
        if re.search(rf"\b{k}\b", n):
            return v
    return None


def nettoyer_ticker(brut, suffixe: str) -> str | None:
    """« EPA: AI », « AI.PA », « ADS [1] », « BIT:A2A » -> symbole Yahoo (AI.PA, ADS.DE, A2A.MI). None si vide."""
    if brut is None or (isinstance(brut, float) and pd.isna(brut)):
        return None
    s = re.sub(r"\[.*?\]", "", str(brut)).strip()
    if ":" in s:
        s = s.split(":")[-1].strip()
    s = s.split()[0] if s.split() else ""
    s = s.upper().strip(" ,;")
    if not s or s in {"NAN", "—", "-"}:
        return None
    for suf in SUFFIXES:
        if s.endswith(suf.upper()):
            return s[: -len(suf)] + suf
    return s.replace(".", "-") + suffixe


def nom_normalise(nom: str) -> str:
    """Clé de dédoublonnage : nom sans accents, ponctuation ni formes juridiques."""
    s = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    mots = [m for m in s.split() if m not in {"nv", "n", "v", "sa", "se", "ag", "spa", "s", "p", "a", "plc", "ab", "oyj",
                                              "the", "group", "groupe", "holding", "holdings", "co", "kgaa", "de", "and"}]
    return " ".join(mots)


def eligibilite(pays: str | None, devise: str | None, nom: str | None = None, place: str | None = None) -> tuple[bool, str]:
    """(éligible, raison) selon la règle du § 4.40 : siège UE/EEE (ou exception écrite) et cotation en euros.
    Si Yahoo ne donne pas le pays, celui de la place de cotation le remplace, et c'est écrit dans la raison."""
    if devise != "EUR":
        return False, f"cotation en {devise or 'devise inconnue'}"
    if nom and any(k.lower() in str(nom).lower() for k in EXCEPTIONS_SIEGE):
        return True, "exception de siège : " + next(v for k, v in EXCEPTIONS_SIEGE.items() if k.lower() in str(nom).lower())
    if not pays and place in PAYS_DES_PLACES:
        return True, f"siège : {PAYS_DES_PLACES[place]} (pays de la place, Yahoo muet)"
    if pays in PAYS_ELIGIBLES:
        return True, f"siège : {pays}"
    return False, f"siège hors UE/EEE ({pays or 'inconnu'})"


def dedoublonner(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Une société cotée sur deux places garde la place au plus gros volume moyen en euros. Retourne (df, notes)."""
    d = df.copy()
    d["_cle"] = d["nom"].map(nom_normalise)
    d["_vol"] = pd.to_numeric(d.get("volume_eur"), errors="coerce").fillna(0.0)
    notes = []
    for _, g in d.groupby("_cle"):
        if len(g) > 1:
            garde = g.sort_values("_vol", ascending=False).iloc[0]
            notes.append(f"{garde['nom']} : gardé {garde['symbol']}, retiré " + ", ".join(g["symbol"][g["symbol"] != garde["symbol"]]))
    d = d.sort_values("_vol", ascending=False).drop_duplicates("_cle").drop(columns=["_cle", "_vol"])
    return d.sort_values("symbol").reset_index(drop=True), notes


def composition(tables: list[pd.DataFrame], indice: str, suffixe: str, taille: int | None = None) -> pd.DataFrame:
    """[symbol, nom_wiki, indice] d'une page ; symbol vide si la page n'a pas de colonne ticker."""
    t = choisir_table(tables, taille)
    if t is None:
        return pd.DataFrame(columns=["symbol", "nom_wiki", "secteur_wiki", "indice"])
    c = colonnes(t)

    def col(nom):   # colonnes en double sur certaines pages : la première
        x = t[nom]
        return x.iloc[:, 0] if isinstance(x, pd.DataFrame) else x

    out = pd.DataFrame({
        "nom_wiki": col(c["nom"]).map(lambda x: re.sub(r"\[.*?\]", "", str(x)).strip() if pd.notna(x) else ""),
        "symbol": col(c["ticker"]).map(lambda x: nettoyer_ticker(x, suffixe)) if c["ticker"] is not None else None,
        # secteur de la page : repli si Yahoo n'en donne pas (gardé seulement s'il est l'un des 11 secteurs GICS)
        "secteur_wiki": col(c["secteur"]).map(lambda x: str(x).strip() if pd.notna(x) else None) if c["secteur"] is not None else None,
    })
    out["indice"] = indice
    return out[out["nom_wiki"].str.len() > 0].reset_index(drop=True)


def secteur_gics(secteur_yahoo: str | None, secteur_page: str | None) -> str:
    """Secteur GICS : celui de Yahoo (traduit), sinon celui de la page s'il est déjà un secteur GICS, sinon « Inconnu »."""
    if secteur_yahoo in SECTEURS_GICS:
        return SECTEURS_GICS[secteur_yahoo]
    return secteur_page if secteur_page in set(SECTEURS_GICS.values()) else "Inconnu"


# ------------------------------------------------------------------------------
# Réseau (Wikipedia, Yahoo) : seulement dans le workflow
# ------------------------------------------------------------------------------
def _lire_page(url: str) -> list[pd.DataFrame]:
    import requests
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}, timeout=20)
    r.raise_for_status()
    return pd.read_html(StringIO(r.text))


def _chercher_symbole(nom: str, suffixe: str) -> str | None:
    """Page sans colonne ticker : recherche Yahoo du nom, premier résultat coté sur la bonne place."""
    import yfinance as yf
    try:
        res = yf.Search(nom, max_results=20).quotes
    except Exception:
        return None
    for q in res:
        s = q.get("symbol", "")
        if s.endswith(suffixe) and q.get("quoteType") == "EQUITY":
            return s
    return None


def _infos_yahoo(symbol: str, essais: int = 3) -> dict:
    import yfinance as yf
    for k in range(essais):
        try:
            i = yf.Ticker(symbol).info or {}
            if i.get("quoteType") or i.get("longName") or i.get("shortName"):
                prix = i.get("regularMarketPrice") or i.get("previousClose") or 0
                return {"nom": i.get("longName") or i.get("shortName"), "pays": i.get("country"), "devise": i.get("currency"),
                        "secteur_yahoo": i.get("sector"), "type": i.get("quoteType"),
                        "volume_eur": float(i.get("averageVolume") or 0) * float(prix or 0)}
        except Exception:
            pass
        time.sleep(2 * (k + 1))
    return {}


def _tableaux(tables: list[pd.DataFrame], choisi: pd.DataFrame | None) -> list[str]:
    """Description de chaque tableau d'une page (rapport) : on voit si le bon tableau a été retenu."""
    out = []
    for k, t in enumerate(tables):
        cols = [_texte(c) for c in t.columns][:6]
        if len(t) >= 5 and colonnes(t)["nom"] is not None:
            out.append(f"  - tableau {k} : {len(t)} lignes, colonnes {cols}")
    return out + ([f"  - **retenu** : {len(choisi)} lignes, colonnes {[_texte(c) for c in choisi.columns][:8]}"]
                  if choisi is not None else ["  - **aucun tableau retenu**"])


def _controler(symbol: str, nom_wiki: str) -> tuple[str, dict, str | None]:
    """(symbole, infos Yahoo, note). Si le code de la page n'est pas une action connue de Yahoo, essaie le symbole
    vérifié à la main, puis la recherche Yahoo du nom sur la même place."""
    inf = _infos_yahoo(symbol)
    if inf and inf.get("type") in (None, "EQUITY"):
        if not inf.get("pays"):           # pays absent : une seconde lecture le donne souvent
            time.sleep(1)
            inf["pays"] = _infos_yahoo(symbol).get("pays")
        return symbol, inf, None
    suffixe = "." + symbol.rsplit(".", 1)[-1]
    for alt in (symbole_manuel(nom_wiki), _chercher_symbole(nom_wiki, suffixe)):
        if alt and alt != symbol:
            inf2 = _infos_yahoo(alt)
            if inf2 and inf2.get("type") in (None, "EQUITY"):
                return alt, inf2, f"{symbol} -> {alt}"
    return symbol, inf, None


def construire() -> tuple[pd.DataFrame, str]:
    lignes, journal = [], []
    for indice, (url, suffixe, taille) in INDICES.items():
        try:
            tables = _lire_page(url)
        except Exception as e:
            journal.append(f"- **{indice}** : page illisible ({e})")
            continue
        journal += [f"- **{indice}** ({taille} membres attendus) : {len(tables)} tableaux",
                    *_tableaux(tables, choisir_table(tables, taille))]
        comp = composition(tables, indice, suffixe, taille)
        manquants = comp["symbol"].isna() if "symbol" in comp else pd.Series(True, index=comp.index)
        for i in comp.index[manquants]:
            nom = comp.at[i, "nom_wiki"]
            comp.at[i, "symbol"] = symbole_manuel(nom) or _chercher_symbole(nom, suffixe)
        lignes.append(comp)
    brut = pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame(columns=["symbol", "nom_wiki", "indice"])
    sans = brut[brut["symbol"].isna()]
    brut = brut.dropna(subset=["symbol"])

    retenus, exclus, corriges = [], [], []
    for _, r in brut.iterrows():
        sym, inf, note = _controler(r["symbol"], r["nom_wiki"])
        time.sleep(0.3)
        if note:
            corriges.append(f"{r['nom_wiki']} ({r['indice']}) : {note}")
        if not inf:
            exclus.append((sym, r["nom_wiki"], "inconnu de Yahoo"))
            continue
        if inf.get("type") not in (None, "EQUITY"):
            exclus.append((sym, r["nom_wiki"], f"type {inf.get('type')}"))
            continue
        place = sym.rsplit(".", 1)[-1]
        ok, raison = eligibilite(inf.get("pays"), inf.get("devise"), inf.get("nom") or r["nom_wiki"], place)
        if not ok:
            exclus.append((sym, inf.get("nom") or r["nom_wiki"], raison))
            continue
        retenus.append({"symbol": sym, "nom": inf.get("nom") or r["nom_wiki"],
                        "secteur": secteur_gics(inf.get("secteur_yahoo"), r.get("secteur_wiki")),
                        "pays": inf.get("pays") or PAYS_DES_PLACES.get(place), "indice": r["indice"], "place": place,
                        "volume_eur": round(inf.get("volume_eur", 0.0)), "eligibilite": raison})
    df = pd.DataFrame(retenus)
    notes_doublons: list[str] = []
    peu_echanges = pd.DataFrame()
    if len(df):
        # Un même symbole dans deux indices : indices réunis
        df = df.groupby("symbol", as_index=False).agg(
            {**{c: "first" for c in df.columns if c not in ("symbol", "indice")},
             "indice": lambda x: " · ".join(sorted(set(" · ".join(x).split(" · "))))})
        df, notes_doublons = dedoublonner(df)
        peu_echanges = df[df["volume_eur"] < LIQUIDITE_MIN_EUR]
        df = df[df["volume_eur"] >= LIQUIDITE_MIN_EUR].reset_index(drop=True)
        df = df[["symbol", "nom", "secteur", "pays", "indice", "place", "volume_eur", "eligibilite"]]

    rapport = ["# Univers « Europe · PEA » (docs/METHODE.md § 4.40)", "",
               f"Construit le {pd.Timestamp.today().date()} : **{len(df)} titres retenus**, {len(exclus)} exclus, "
               f"{len(notes_doublons)} doublons de cotation, {len(peu_echanges)} trop peu échangés "
               f"(moins de {LIQUIDITE_MIN_EUR / 1e6:.0f} M€ par jour), {len(sans)} sans symbole trouvé.", "",
               "## Pages lues", *journal, ""]
    if len(df):
        rapport += ["## Par indice", *[f"- {p} : {n}" for p, n in df["indice"].value_counts().items()], "",
                    "## Par pays", *[f"- {p} : {n}" for p, n in df["pays"].value_counts().items()], "",
                    "## Par secteur", *[f"- {p} : {n}" for p, n in df["secteur"].value_counts().items()], ""]
    rapport += ["## Exclus", *[f"- {s} ({n}) : {why}" for s, n, why in exclus], "",
                "## Trop peu échangés", *[f"- {s} ({n}) : {v / 1e6:.2f} M€ par jour"
                                          for s, n, v in zip(peu_echanges.get("symbol", []), peu_echanges.get("nom", []),
                                                             peu_echanges.get("volume_eur", []))], "",
                "## Symboles corrigés", *[f"- {c}" for c in corriges], "",
                "## Doublons de cotation", *[f"- {n}" for n in notes_doublons], "",
                "## Sans symbole trouvé", *[f"- {n} ({i})" for n, i in zip(sans["nom_wiki"], sans["indice"])], ""]
    return df, "\n".join(rapport)


def main() -> int:
    df, rapport = construire()
    RAPPORT.write_text(rapport + "\n", encoding="utf-8")
    print(rapport)
    if len(df) < 100:
        print(f"[UNIVERS EU] Seulement {len(df)} titres : CSV non écrit (panne probable).", file=sys.stderr)
        return 1
    df.to_csv(FICHIER, index=False)
    print(f"[UNIVERS EU] {len(df)} titres écrits dans {FICHIER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
