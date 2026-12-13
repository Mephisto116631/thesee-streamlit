"""Vérifications des données de marché européennes (docs/METHODE.md § 4.40), lancées par le workflow « Europe — données ».

Applique les règles écrites AVANT de voir les données :
  - indice de marché : premier candidat (dans l'ordre de préférence) avec des cours depuis le 3 janvier 2005 au plus tard,
    sur au moins 95 % des jours, et des cours récents ;
  - volatilité implicite : VSTOXX si Yahoo donne une valeur de moins de 5 jours, sinon VIX ;
  - taux sans risque : €STR (FRED) plausible et de moins de 15 jours, sinon repli 2,0 % ;
  - historique des titres de data/zone_euro.csv : part des titres qui ont 3 ans de cours (95 % des jours).
Écrit data/europe_verification.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
SORTIE = RACINE / "data" / "europe_verification.md"

# Ordre de préférence fixé au § 4.40 : (1) ETF zone euro large, (2) ETF EURO STOXX 50, (3) indice EURO STOXX 50
CANDIDATS_INDICE = [
    ("1 · ETF zone euro large", ["EXSI.DE", "CSEMU.MI", "SXRV.DE", "IQQM.DE", "SMEA.MI", "CEMU.DE"]),
    ("2 · ETF EURO STOXX 50", ["EXW1.DE", "SX5EEX.DE", "MSE.PA", "C50.PA"]),
    ("3 · indice EURO STOXX 50", ["^STOXX50E"]),
]
CANDIDATS_VSTOXX = ["^V2TX", "V2TX.DE", "^VSTOXX"]
DEBUT_MAX = pd.Timestamp("2005-01-10")       # « depuis le 3 janvier 2005 », à quelques jours fériés près
SERIE_ESTR = "ECBESTRVOLWGTTRMDMNRT"


def _telecharger(symbols: list[str], debut: str = "2004-12-01") -> pd.DataFrame:
    import yfinance as yf
    d = yf.download(symbols, start=debut, progress=False, auto_adjust=False, threads=True)
    if d is None or d.empty:
        return pd.DataFrame()
    return d


def couverture(serie: pd.Series) -> dict:
    s = serie.dropna()
    if s.empty:
        return {"debut": None, "fin": None, "part": 0.0}
    jours = pd.bdate_range(s.index.min(), s.index.max())
    return {"debut": s.index.min(), "fin": s.index.max(), "part": len(s) / max(1, len(jours))}


def regle_indice(stats: dict[str, dict], aujourdhui: pd.Timestamp) -> str | None:
    """Premier candidat qui remplit les critères du § 4.40, dans l'ordre de préférence."""
    for _, symboles in CANDIDATS_INDICE:
        for s in symboles:
            c = stats.get(s)
            if c and c["debut"] is not None and c["debut"] <= DEBUT_MAX and c["part"] >= 0.95 \
                    and (aujourdhui - c["fin"]).days <= 7:
                return s
    return None


def main() -> int:
    auj = pd.Timestamp.today().normalize()
    lignes = ["# Vérification des données européennes (docs/METHODE.md § 4.40)", "", f"Le {auj.date()}.", ""]

    # 1. Indice de marché
    tous = [s for _, ss in CANDIDATS_INDICE for s in ss] + ["^STOXX"]
    d = _telecharger(tous)
    stats = {}
    lignes += ["## Indice de marché", "| Candidat | Catégorie | Début | Fin | Part des jours | Ajusté / brut au début |", "|---|---|---|---|---|---|"]
    for cat, ss in CANDIDATS_INDICE + [("info · STOXX Europe 600", ["^STOXX"])]:
        for s in ss:
            try:
                adj, close = d["Adj Close"][s], d["Close"][s]
            except Exception:
                adj = close = pd.Series(dtype=float)
            c = couverture(adj)
            stats[s] = c
            ratio = (adj.dropna() / close.dropna()).dropna()
            lignes.append(f"| {s} | {cat} | {c['debut'].date() if c['debut'] is not None else '—'} | "
                          f"{c['fin'].date() if c['fin'] is not None else '—'} | {c['part']:.1%} | "
                          f"{ratio.iloc[0]:.3f} |" if len(ratio) else
                          f"| {s} | {cat} | — | — | 0 % | — |")
    choix = regle_indice(stats, auj)
    lignes += ["", f"**Choix par la règle : {choix or 'aucun candidat ne remplit les critères'}**", ""]

    # 2. VSTOXX
    v = _telecharger(CANDIDATS_VSTOXX, debut=str((auj - pd.Timedelta(days=30)).date()))
    lignes += ["## Volatilité implicite (VSTOXX)"]
    vchoix = None
    for s in CANDIDATS_VSTOXX:
        try:
            x = v["Close"][s].dropna()
        except Exception:
            x = pd.Series(dtype=float)
        lignes.append(f"- {s} : " + (f"{x.iloc[-1]:.2f} au {x.index[-1].date()}" if len(x) else "aucune donnée"))
        if vchoix is None and len(x) and (auj - x.index[-1]).days <= 5:
            vchoix = s
    # § 4.71 : fichier historique publié par STOXX, puis le substitut (volatilité réelle de l'Euro Stoxx 50)
    from thesee import publish_europe as pe
    sx = pe.serie_vstoxx()
    lignes.append("- fichier STOXX (h_v2tx.txt) : " + (f"{sx.iloc[-1]:.2f} au {sx.index[-1].date()}, depuis {sx.index[0].date()}"
                                                       if len(sx) else "illisible ou vide"))
    vz = pe.vol_zone("vstoxx", sx, auj)
    if vchoix is None and vz:
        vchoix = "VSTOXX (fichier STOXX)"
    try:
        sub = pe.vol_zone("stoxx50_realisee", d["Close"]["^STOXX50E"].dropna())
    except Exception:
        sub = None
    lignes.append("- substitut, volatilité réelle de l'Euro Stoxx 50 sur 21 séances : "
                  + (f"{sub['valeur']:.1f} %, plus haute que {sub['pct']:.0f} % des jours depuis {sub['depuis']}" if sub else "indisponible"))
    lignes += ["", f"**Choix par la règle (§ 4.71) : {vchoix or ('substitut : volatilité réelle de l' + chr(39) + 'Euro Stoxx 50' if sub else '^VIX (affiché « VIX (États-Unis) »)')}**", ""]

    # 3. €STR
    lignes += ["## Taux sans risque (€STR)"]
    try:
        from thesee import fred
        serie = fred._fetch_fred_serie(SERIE_ESTR, start_date=str((auj - pd.Timedelta(days=40)).date()))
        t = fred.choisir_taux(serie)
        lignes.append(f"- FRED {SERIE_ESTR} : " + (f"{t[0]:.3%} au {t[1]}" if t else f"non plausible ou trop ancien ({len(serie)} valeurs)"))
    except Exception as e:
        lignes.append(f"- FRED {SERIE_ESTR} indisponible : {e}")
    lignes.append("")

    # 4. Historique des titres de l'univers
    f = RACINE / "data" / "zone_euro.csv"
    if f.exists():
        u = pd.read_csv(f)
        syms = u["symbol"].tolist()
        frames = []
        for i in range(0, len(syms), 100):
            x = _telecharger(syms[i:i + 100])
            if not x.empty:
                frames.append(x["Adj Close"] if isinstance(x.columns, pd.MultiIndex) else x[["Adj Close"]])
        px = pd.concat(frames, axis=1) if frames else pd.DataFrame()
        trois_ans = px.iloc[-757:] if len(px) else px
        ok = [s for s in syms if s in trois_ans and trois_ans[s].notna().mean() >= 0.95]
        depuis_2005 = [s for s in syms if s in px and px[s].first_valid_index() is not None
                       and px[s].first_valid_index() <= DEBUT_MAX]
        absents = [s for s in syms if s not in px or px[s].dropna().empty]
        lignes += ["## Historique des titres de l'univers",
                   f"- {len(syms)} titres dans data/zone_euro.csv",
                   f"- **{len(ok)} candidats** : 3 ans de cours sur au moins 95 % des jours",
                   f"- {len(depuis_2005)} avec des cours depuis 2005 (laboratoire)",
                   f"- sans aucun cours Yahoo : {', '.join(absents) or 'aucun'}", ""]
    SORTIE.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
