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
INDICES = {
    "CAC 40": ("https://en.wikipedia.org/wiki/CAC_40", ".PA"),
    "DAX": ("https://en.wikipedia.org/wiki/DAX", ".DE"),
    "FTSE MIB": ("https://en.wikipedia.org/wiki/FTSE_MIB", ".MI"),
    "IBEX 35": ("https://en.wikipedia.org/wiki/IBEX_35", ".MC"),
    "AEX": ("https://en.wikipedia.org/wiki/AEX_index", ".AS"),
    "BEL 20": ("https://en.wikipedia.org/wiki/BEL_20", ".BR"),
    "PSI": ("https://en.wikipedia.org/wiki/PSI-20", ".LS"),
    "ATX": ("https://en.wikipedia.org/wiki/Austrian_Traded_Index", ".VI"),
    "OMX Helsinki 25": ("https://en.wikipedia.org/wiki/OMX_Helsinki_25", ".HE"),
    "ISEQ 20": ("https://en.wikipedia.org/wiki/ISEQ_20", ".IR"),
}
SUFFIXES = {s for _, s in INDICES.values()}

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


def choisir_table(tables: list[pd.DataFrame], n_min: int = 15, n_max: int = 70) -> pd.DataFrame | None:
    """Le tableau de composition : une colonne nom et une colonne ticker (ou au moins nom), entre n_min et n_max lignes.
    Préférence au tableau qui a un ticker, puis au plus grand."""
    candidats = []
    for t in tables:
        c = colonnes(t)
        if c["nom"] is None or not n_min <= len(t) <= n_max:
            continue
        candidats.append((c["ticker"] is not None, len(t), t))
    if not candidats:
        return None
    candidats.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return candidats[0][2]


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


def eligibilite(pays: str | None, devise: str | None, nom: str | None = None) -> tuple[bool, str]:
    """(éligible, raison) selon la règle du § 4.40 : siège UE/EEE (ou exception écrite) et cotation en euros."""
    if devise != "EUR":
        return False, f"cotation en {devise or 'devise inconnue'}"
    if nom and any(k.lower() in str(nom).lower() for k in EXCEPTIONS_SIEGE):
        return True, "exception de siège : " + next(v for k, v in EXCEPTIONS_SIEGE.items() if k.lower() in str(nom).lower())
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


def composition(tables: list[pd.DataFrame], indice: str, suffixe: str) -> pd.DataFrame:
    """[symbol, nom_wiki, indice] d'une page ; symbol vide si la page n'a pas de colonne ticker."""
    t = choisir_table(tables)
    if t is None:
        return pd.DataFrame(columns=["symbol", "nom_wiki", "indice"])
    c = colonnes(t)

    def col(nom):   # colonnes en double sur certaines pages : la première
        x = t[nom]
        return x.iloc[:, 0] if isinstance(x, pd.DataFrame) else x

    out = pd.DataFrame({
        "nom_wiki": col(c["nom"]).map(lambda x: re.sub(r"\[.*?\]", "", str(x)).strip() if pd.notna(x) else ""),
        "symbol": col(c["ticker"]).map(lambda x: nettoyer_ticker(x, suffixe)) if c["ticker"] is not None else None,
    })
    out["indice"] = indice
    return out[out["nom_wiki"].str.len() > 0].reset_index(drop=True)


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
        res = yf.Search(nom, max_results=8).quotes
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


def construire() -> tuple[pd.DataFrame, str]:
    lignes, journal = [], []
    for indice, (url, suffixe) in INDICES.items():
        try:
            tables = _lire_page(url)
        except Exception as e:
            journal.append(f"- **{indice}** : page illisible ({e})")
            continue
        t = choisir_table(tables)
        journal.append(f"- **{indice}** : {len(tables)} tableaux ; retenu : "
                       + (f"{len(t)} lignes, colonnes {[_texte(c) for c in t.columns][:8]}" if t is not None else "aucun"))
        comp = composition(tables, indice, suffixe)
        manquants = comp["symbol"].isna() if "symbol" in comp else pd.Series(True, index=comp.index)
        for i in comp.index[manquants]:
            comp.at[i, "symbol"] = _chercher_symbole(comp.at[i, "nom_wiki"], suffixe)
        lignes.append(comp)
    brut = pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame(columns=["symbol", "nom_wiki", "indice"])
    sans = brut[brut["symbol"].isna()]
    brut = brut.dropna(subset=["symbol"])
    # Un même symbole dans deux indices (rare) : indices réunis
    brut = brut.groupby("symbol", as_index=False).agg({"nom_wiki": "first", "indice": lambda x: " · ".join(sorted(set(x)))})

    retenus, exclus = [], []
    for _, r in brut.iterrows():
        inf = _infos_yahoo(r["symbol"])
        time.sleep(0.3)
        if not inf:
            exclus.append((r["symbol"], r["nom_wiki"], "inconnu de Yahoo"))
            continue
        if inf.get("type") not in (None, "EQUITY"):
            exclus.append((r["symbol"], r["nom_wiki"], f"type {inf.get('type')}"))
            continue
        ok, raison = eligibilite(inf.get("pays"), inf.get("devise"), inf.get("nom") or r["nom_wiki"])
        if not ok:
            exclus.append((r["symbol"], inf.get("nom") or r["nom_wiki"], raison))
            continue
        retenus.append({"symbol": r["symbol"], "nom": inf.get("nom") or r["nom_wiki"],
                        "secteur": SECTEURS_GICS.get(inf.get("secteur_yahoo") or "", "Inconnu"),
                        "pays": inf.get("pays"), "indice": r["indice"], "place": r["symbol"].rsplit(".", 1)[-1],
                        "volume_eur": round(inf.get("volume_eur", 0.0)), "eligibilite": raison})
    df = pd.DataFrame(retenus)
    notes_doublons: list[str] = []
    if len(df):
        df, notes_doublons = dedoublonner(df)

    rapport = ["# Univers « Europe · PEA » (docs/METHODE.md § 4.40)", "",
               f"Construit le {pd.Timestamp.today().date()} : **{len(df)} titres retenus**, {len(exclus)} exclus, "
               f"{len(notes_doublons)} doublons de cotation, {len(sans)} sans symbole trouvé.", "",
               "## Pages lues", *journal, ""]
    if len(df):
        rapport += ["## Par pays", *[f"- {p} : {n}" for p, n in df["pays"].value_counts().items()], "",
                    "## Par secteur", *[f"- {p} : {n}" for p, n in df["secteur"].value_counts().items()], ""]
    rapport += ["## Exclus", *[f"- {s} ({n}) : {why}" for s, n, why in exclus], "",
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
