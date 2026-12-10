# presentations.py
# ==============================================================================
# PRÉSENTATION DES ENTREPRISES (docs/UX_2026-12.md § 35)
# Deux phrases de l'introduction Wikipédia en français (à défaut en anglais, signalé), sans parenthèses, 420 caractères au plus.
# La page est trouvée par les liens des listes déjà lues pour l'univers (S&P 500 et Nasdaq-100 sur Wikipédia anglais, pages des
# indices européens), puis par le lien de langue anglais -> français. Aucun nom n'est deviné : sans lien, pas de présentation.
# Les ETF suivis ont une ligne écrite à la main. Lancé chaque mois par le workflow « Présentations » :  python presentations.py
# ==============================================================================
from __future__ import annotations

import re
import time
import unicodedata
from io import StringIO
from pathlib import Path
from urllib.parse import quote, unquote

import pandas as pd
import requests

ENTETES = {"User-Agent": "Thesee/1.0 (outil personnel de suivi de portefeuille)"}
API = "https://{lang}.wikipedia.org/w/api.php"
PAGES_US = ("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", "https://en.wikipedia.org/wiki/Nasdaq-100")
FICHIER_EU = Path(__file__).resolve().parent / "data" / "zone_euro.csv"
MAX_CAR = 420
MIN_CAR = 40
MIN_TITRES = 300                                          # en dessous, la lecture des listes a échoué : rien n'est écrit
PAUSE = 0.2

_SECTEUR_SPDR = "ETF SPDR qui réplique les entreprises du secteur {} du S&P 500."
ETF_FR = {
    "SPY": "ETF SPDR qui réplique le S&P 500, les 500 plus grandes entreprises américaines.",
    "QQQ": "ETF Invesco qui réplique le Nasdaq-100 : les 100 plus grandes entreprises non financières cotées au Nasdaq, "
           "très orientées technologie.",
    "DIA": "ETF SPDR qui réplique le Dow Jones Industrial Average, un indice de 30 grandes entreprises américaines.",
    "IWM": "ETF iShares qui réplique le Russell 2000, environ 2 000 petites capitalisations américaines.",
    "XLK": _SECTEUR_SPDR.format("technologies de l'information (logiciels, semi-conducteurs, matériel)"),
    "XLB": _SECTEUR_SPDR.format("matériaux (chimie, mines, emballage)"),
    "XLC": _SECTEUR_SPDR.format("services de communication (Internet, médias, télécoms)"),
    "XLE": _SECTEUR_SPDR.format("énergie (pétrole, gaz)"),
    "XLF": _SECTEUR_SPDR.format("finance (banques, assurances, gestion d'actifs)"),
    "XLI": _SECTEUR_SPDR.format("industrie (aéronautique, machines, transport)"),
    "XLP": _SECTEUR_SPDR.format("consommation de base (alimentation, boissons, produits ménagers)"),
    "XLRE": _SECTEUR_SPDR.format("immobilier (foncières cotées)"),
    "XLU": _SECTEUR_SPDR.format("services aux collectivités (électricité, gaz, eau)"),
    "XLV": _SECTEUR_SPDR.format("santé (laboratoires, équipements médicaux, assurance santé)"),
    "XLY": _SECTEUR_SPDR.format("consommation discrétionnaire (distribution, automobile, loisirs)"),
    "EXSI.DE": "ETF qui sert ici de repère pour le marché des actions de la zone euro.",
}

# La page Nasdaq-100 n'a plus de tableau des composants (diagnostic du 10/12/2026) : page anglaise écrite à la main pour les titres
# du Nasdaq-100 hors S&P 500. Les liens des listes passent avant ; un titre de page inexistant ne donne rien (rien n'est deviné).
PAGES_EN_ECRITES = {
    "ARM": "Arm Holdings", "ASML": "ASML Holding", "AZN": "AstraZeneca", "CCEP": "Coca-Cola Europacific Partners",
    "GFS": "GlobalFoundries", "MELI": "Mercado Libre", "MSTR": "MicroStrategy", "PDD": "PDD Holdings", "SHOP": "Shopify",
    "TEAM": "Atlassian", "TRI": "Thomson Reuters", "TTD": "The Trade Desk", "ZS": "Zscaler",
}
# Phrase qui finit par une initiale ou une abréviation (« A. O. Smith », « J.B. Hunt », « Apple Inc. ») : on ne coupe pas là.
_ABREV = re.compile(r"(?:\b[A-ZÀ-Þ]|\b(?:Inc|Corp|Co|Ltd|Jr|Sr|St|Dr|Mr|Mrs|Mme|av|apr|env|vol|cf))\.$")


# ------------------------------------------------------------------------------
# Fonctions pures (testées sans réseau)
# ------------------------------------------------------------------------------
def resumer(texte: str, max_car: int = MAX_CAR, n_phrases: int = 2) -> str:
    """Les deux premières phrases, sans parenthèses ni espaces en trop ; coupé proprement au-delà de max_car."""
    t = str(texte or "")
    for _ in range(3):                                   # parenthèses imbriquées ; crochets (prononciation)
        t = re.sub(r"\s*\([^()]*\)", "", t)
        t = re.sub(r"\s*\[[^\[\]]*\]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;])", r"\1", t)
    phrases = []
    for m in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ«\d])", t):
        if phrases and _ABREV.search(phrases[-1]):
            phrases[-1] += " " + m
        else:
            phrases.append(m)
    out = ""
    for k, p in enumerate(phrases):
        if out and (len(out) + 1 + len(p) > max_car or k >= n_phrases):
            break
        out = f"{out} {p}".strip()
    if len(out) > max_car:
        out = out[:max_car].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return out


def titre_lien(cellule) -> str | None:
    """Cellule lue avec extract_links : (texte, '/wiki/Apple_Inc.') -> 'Apple Inc.' ; None hors article de Wikipédia anglais.
    Le lien peut être relatif ou complet (https://en.wikipedia.org/wiki/…, ce que renvoient les pages lues par le workflow)."""
    if not isinstance(cellule, tuple) or len(cellule) < 2 or not cellule[1]:
        return None
    m = re.match(r"(?:(?:https?:)?//en\.wikipedia\.org)?/wiki/([^?#]+)", str(cellule[1]))
    if not m:
        return None
    t = unquote(m.group(1)).replace("_", " ").strip()
    if not t or ":" in t:                                # Fichier:, Aide:, Special: …
        return None
    return t


def _texte(cellule) -> str:
    return str(cellule[0] if isinstance(cellule, tuple) else cellule).strip()


def _nom_col(c) -> str:
    return " ".join(map(str, c)) if isinstance(c, tuple) else str(c)


def liens_tables(tables: list[pd.DataFrame], n_min: int = 10) -> list[tuple[str, str, str]]:
    """(ticker, nom, titre de l'article) de chaque ligne des tableaux qui ont une colonne société avec liens ; ticker vide si
    le tableau n'en a pas."""
    out = []
    for t in tables:
        if len(t) < n_min or isinstance(t.columns, pd.MultiIndex):   # deux lignes d'en-tête : historique des entrées et sorties
            continue
        cols = [_nom_col(c) for c in t.columns]
        i_nom = next((i for i, c in enumerate(cols) if re.search(r"security|company|name|constituent|société", c, re.I)), None)
        if i_nom is None:
            continue
        i_tic = next((i for i, c in enumerate(cols) if re.search(r"symbol|ticker|code", c, re.I)), None)
        for _, ligne in t.iterrows():
            titre = titre_lien(ligne.iloc[i_nom])
            if titre:
                out.append((_texte(ligne.iloc[i_tic]) if i_tic is not None else "", _texte(ligne.iloc[i_nom]), titre))
    return out


def _normaliser(nom: str) -> str:
    s = unicodedata.normalize("NFKD", str(nom)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\[.*?\]", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    vides = {"nv", "n", "v", "sa", "se", "ag", "spa", "s", "p", "a", "plc", "ab", "oyj", "the", "group", "groupe", "holding",
             "holdings", "co", "kgaa", "de", "and", "inc", "corp", "corporation", "company", "ltd", "limited"}
    return " ".join(m for m in s.split() if m not in vides)


def associer_eu(lignes: list[tuple[str, str, str]], suffixe: str, univers: pd.DataFrame) -> dict[str, str]:
    """Symbole européen -> titre d'article : par le ticker de la page (même nettoyage que l'outil d'univers), sinon par le nom."""
    from outils.univers_zone_euro import nettoyer_ticker
    par_ticker, par_nom = {}, {}
    for tic, nom, titre in lignes:
        s = nettoyer_ticker(tic, suffixe) if tic else None
        if s:
            par_ticker.setdefault(s, titre)
        if nom:
            par_nom.setdefault(_normaliser(nom), titre)
    out = {}
    for sym, nom in zip(univers["symbol"], univers["nom"]):
        if not str(sym).endswith(suffixe):
            continue
        if sym in par_ticker:
            out[sym] = par_ticker[sym]
            continue
        n = _normaliser(nom)
        if n in par_nom:
            out[sym] = par_nom[n]
            continue
        proches = [t for k, t in par_nom.items() if len(k) >= 4 and len(n) >= 4 and (k in n or n in k)]
        if len(set(proches)) == 1:
            out[sym] = proches[0]
    return out


def _resoudre(q: dict, titre: str) -> str:
    alias = {x["from"]: x["to"] for x in q.get("normalized", []) + q.get("redirects", [])}
    for _ in range(4):
        titre = alias.get(titre, titre)
    return titre


def url_page(lang: str, titre: str) -> str:
    return f"https://{lang}.wikipedia.org/wiki/{quote(titre.replace(' ', '_'))}"


# ------------------------------------------------------------------------------
# Réseau (Wikipédia) : seulement dans le workflow
# ------------------------------------------------------------------------------
def _get(url: str, params: dict | None = None) -> requests.Response:
    dernier = "aucune réponse"
    for essai in range(4):
        try:
            r = requests.get(url, params=params, headers=ENTETES, timeout=30)
            time.sleep(PAUSE)
            if r.status_code == 200:
                return r
            dernier = f"HTTP {r.status_code}, {len(r.url)} caractères d'adresse : {r.text[:300]!r}"
            if r.status_code == 429:                     # trop de demandes : on attend ce que le serveur demande
                time.sleep(min(60, int(r.headers.get("Retry-After") or 0)))
        except requests.RequestException as e:
            dernier = f"{type(e).__name__} : {e}"
        time.sleep(2 ** essai)
    raise RuntimeError(f"Wikipédia injoignable : {url} ({dernier})")


def _api(lang: str, params: dict) -> dict:
    return _get(API.format(lang=lang), {**params, "format": "json", "formatversion": 2}).json()


def _tables_liens(url: str) -> list[pd.DataFrame]:
    return pd.read_html(StringIO(_get(url).text), extract_links="body")


def _paquets(x: list, n: int):
    for i in range(0, len(x), n):
        yield x[i:i + n]


def titres_fr(titres_en: list[str]) -> dict[str, str]:
    """Titre anglais -> titre français (lien de langue), après normalisation et redirections."""
    out = {}
    for lot in _paquets(sorted(set(titres_en)), 50):
        q = _api("en", {"action": "query", "prop": "langlinks", "lllang": "fr", "lllimit": "max", "redirects": 1,
                        "titles": "|".join(lot)}).get("query", {})
        fr = {p["title"]: p["langlinks"][0]["title"] for p in q.get("pages", []) if p.get("langlinks")}
        for t in lot:
            fin = _resoudre(q, t)
            if fin in fr:
                out[t] = fr[fin]
    return out


def extraits(titres: list[str], lang: str) -> dict[str, tuple[str, str]]:
    """Titre demandé -> (titre final, introduction en texte brut)."""
    out = {}
    for lot in _paquets(sorted(set(titres)), 20):
        q = _api(lang, {"action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": 20, "redirects": 1,
                        "titles": "|".join(lot)}).get("query", {})
        txt = {p["title"]: p.get("extract") or "" for p in q.get("pages", [])}
        for t in lot:
            fin = _resoudre(q, t)
            if txt.get(fin):
                out[t] = (fin, txt[fin])
    return out


def _diagnostic(url: str, tables: list[pd.DataFrame]) -> None:
    """Page lue sans aucun lien : ce que pandas a vu, pour corriger sans deviner."""
    print(f"[PRÉSENTATIONS][DIAGNOSTIC] {url} : {len(tables)} tableaux")
    for t in sorted(tables, key=len, reverse=True)[:3]:
        cellules = [repr(x)[:90] for x in t.iloc[0, :4]] if len(t) else []
        print(f"    {len(t)} lignes ; en-tête sur {t.columns.nlevels} niveau(x) : {[_nom_col(c) for c in t.columns][:8]} ; "
              f"1re ligne : {cellules}")


def liens_symboles() -> dict[str, str]:
    """Symbole (format Yahoo) -> titre de l'article anglais, depuis les listes de l'univers."""
    out = {}
    for url in PAGES_US:
        tables = _tables_liens(url)
        lignes = liens_tables(tables, n_min=50)
        print(f"[PRÉSENTATIONS] {url} : {len(lignes)} lignes avec lien")
        if not lignes:
            _diagnostic(url, tables)
        for tic, _, titre in lignes:
            s = tic.replace(".", "-").upper()
            if re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s):
                out.setdefault(s, titre)
    from outils.univers_zone_euro import INDICES
    univers = pd.read_csv(FICHIER_EU)
    for _, (url, suffixe, _) in INDICES.items():
        try:
            tables = _tables_liens(url)
            assoc = associer_eu(liens_tables(tables), suffixe, univers)
            print(f"[PRÉSENTATIONS] {url} : {len(assoc)} titres associés")
            if not assoc:
                _diagnostic(url, tables)
            out.update({k: v for k, v in assoc.items() if k not in out})
        except Exception as e:                           # une page d'indice en panne ne bloque pas les autres
            print(f"[PRÉSENTATIONS][AVERTISSEMENT] {url} : {type(e).__name__} : {e}")
    return completer(out)


def completer(liens: dict[str, str]) -> dict[str, str]:
    """Ajoute les pages écrites à la main aux symboles que les listes n'ont pas liés."""
    return {**PAGES_EN_ECRITES, **liens}


def construire() -> tuple[list[dict], dict]:
    liens = {s: t for s, t in liens_symboles().items() if s not in ETF_FR}
    fr_de = titres_fr(list(liens.values()))
    res_fr = {t: (fin, resumer(x)) for t, (fin, x) in extraits(list(fr_de.values()), "fr").items()}
    res_fr = {t: v for t, v in res_fr.items() if len(v[1]) >= MIN_CAR}          # trop court : l'anglais prend la place
    sans_fr = [t for t in set(liens.values()) if fr_de.get(t) not in res_fr]
    res_en = {t: (fin, resumer(x)) for t, (fin, x) in extraits(sans_fr, "en").items()}
    res_en = {t: v for t, v in res_en.items() if len(v[1]) >= MIN_CAR}
    lignes = [{"symbol": s, "texte": t, "langue": "fr", "source": "thesee", "titre": None, "url": None} for s, t in ETF_FR.items()]
    compte = {"fr": 0, "en": 0, "sans": 0, "etf": len(ETF_FR)}
    for sym, titre_en in sorted(liens.items()):
        if fr_de.get(titre_en) in res_fr:
            titre, r = res_fr[fr_de[titre_en]]
            lang = "fr"
        elif titre_en in res_en:
            titre, r = res_en[titre_en]
            lang = "en"
        else:
            compte["sans"] += 1
            continue
        compte[lang] += 1
        lignes.append({"symbol": sym, "texte": r, "langue": lang, "source": "wikipedia", "titre": titre, "url": url_page(lang, titre)})
    return lignes, compte


def main() -> int:
    import db
    lignes, compte = construire()
    if compte["fr"] + compte["en"] < MIN_TITRES:          # pages mal lues : on n'écrit rien et le workflow passe au rouge
        print(f"[PRÉSENTATIONS][ERREUR] {compte['fr'] + compte['en']} présentations Wikipédia (attendu au moins {MIN_TITRES}) : "
              f"rien n'est écrit")
        return 1
    for x in lignes:
        x["maj"] = pd.Timestamp.now("UTC").isoformat()
    db.upsert_rows("presentations", lignes, on_conflict="symbol")
    print(f"[PRÉSENTATIONS] {len(lignes)} présentations écrites : {compte['fr']} en français, {compte['en']} en anglais, "
          f"{compte['etf']} ETF ; {compte['sans']} titres liés sans texte")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
