// Marché affiché : portefeuille américain (compte-titres) ou « Europe · PEA » (zone euro), docs/METHODE.md § 4.40.
// Même méthode, mêmes réglages ; seuls changent les données lues (tables _eu, id 2), la devise et quelques libellés.
// Le choix est gardé sur le téléphone ; app.tsx remonte les écrans quand il change (toutes les données sont relues).
import { useEffect, useState } from "preact/hooks";

export type Marche = "us" | "eu";

export interface InfoMarche {
  code: Marche;
  court: string;            // texte du bouton
  nom: string;
  compte: "cto" | "pea";    // compte des positions (colonne positions.compte)
  libelleCompte: string;
  indice: string;           // repère de comparaison (scénarios, courbe)
  indiceCrises: string;     // indice sur lequel les crises sont repérées (sommet, creux)
  symboleIndice: string;
  univers: string;          // titres suivis
  candidats: string;        // titres parmi lesquels le portefeuille est choisi
  devise: "$" | "€";
  suffixe: "" | "_eu";      // tables Supabase
  id: 1 | 2;                // ligne de portefeuille_recommande et de market_overview
  vix: string;              // libellé de la volatilité implicite affichée
  heures: string;           // heures de bourse (heure de Paris)
  tauxDefaut: number;       // taux sans risque de repli (serveur)
}

export const MARCHES: Record<Marche, InfoMarche> = {
  us: {
    code: "us", court: "USA", nom: "États-Unis", compte: "cto", libelleCompte: "compte-titres", indice: "S&P 500", indiceCrises: "S&P 500",
    symboleIndice: "SPY",
    univers: "S&P 500, Nasdaq-100, ETF", candidats: "~500 titres du S&P 500", devise: "$", suffixe: "", id: 1, vix: "VIX",
    heures: "15 h 30 – 22 h", tauxDefaut: 0.0435,
  },
  eu: {
    code: "eu", court: "Europe", nom: "Europe (PEA)", compte: "pea", libelleCompte: "PEA", indice: "zone euro", indiceCrises: "EURO STOXX 50",
    symboleIndice: "EXSI.DE",
    univers: "grandes valeurs de la zone euro", candidats: "~250 grandes valeurs de la zone euro", devise: "€", suffixe: "_eu", id: 2,
    vix: "VIX (États-Unis)", heures: "9 h – 17 h 30", tauxDefaut: 0.02,
  },
};

const KEY = "thesee:marche:v1";
const EVT = "thesee:marche";

export function lireMarche(): Marche {
  try { return localStorage.getItem(KEY) === "eu" ? "eu" : "us"; } catch { return "us"; }
}

export function infoMarche(m: Marche = lireMarche()): InfoMarche {
  return MARCHES[m];
}

export function choisirMarche(m: Marche) {
  try { localStorage.setItem(KEY, m); } catch { /* ignore */ }
  window.dispatchEvent(new CustomEvent(EVT));
}

export function useMarche(): Marche {
  const [m, setM] = useState<Marche>(lireMarche());
  useEffect(() => {
    const on = () => setM(lireMarche());
    window.addEventListener(EVT, on);
    return () => window.removeEventListener(EVT, on);
  }, []);
  return m;
}

/** Clé de stockage propre au marché : inchangée pour les États-Unis (données déjà gardées sur le téléphone). */
export function cleMarche(cle: string, m: Marche = lireMarche()): string {
  return m === "eu" ? `${cle}:eu` : cle;
}

export const EURUSD_SECOURS = 1.08;

/** Taux qui convertit un cours en euros (cours / taux) : 1 en Europe (cotation en euros), EUR/USD aux États-Unis. */
export function tauxConversion(eurusd: number | null | undefined, m: Marche = lireMarche()): number {
  return m === "eu" ? 1 : eurusd ?? EURUSD_SECOURS;
}

// ---------------------------------------------------------------------------
// Repère de risque du marché (docs/METHODE.md § 4.48) : 18 % pour le S&P 500 ; en Europe, la volatilité d'EXSI.DE
// mesurée par le serveur sur tout son historique, gardée sur le téléphone. Sans valeur publiée : l'ancien repère.
// ---------------------------------------------------------------------------
export const VOL_REPERE_US = 0.18;
const KEY_REPERE = "thesee:repere:v1";

export interface Repere { vol: number; nom: string; depuis: string | null }

/** Garde le repère publié avec le portefeuille européen (valeur entre 5 % et 60 %, sinon ignorée). */
export function definirRepere(vol: number | null | undefined, depuis: string | null | undefined, m: Marche = lireMarche()) {
  if (m !== "eu" || vol == null || !Number.isFinite(vol) || vol < 0.05 || vol > 0.6) return;
  try { localStorage.setItem(cleMarche(KEY_REPERE, m), JSON.stringify({ vol, depuis: depuis ?? null })); } catch { /* ignore */ }
}

/** Repère du marché affiché : nom court et volatilité annuelle. */
export function repereMarche(m: Marche = lireMarche()): Repere {
  if (m === "eu") {
    try {
      const r = JSON.parse(localStorage.getItem(cleMarche(KEY_REPERE, m)) ?? "null");
      if (r && Number.isFinite(r.vol)) return { vol: r.vol, nom: "indice zone euro", depuis: r.depuis ?? null };
    } catch { /* ignore */ }
  }
  return { vol: VOL_REPERE_US, nom: "S&P 500", depuis: null };
}

/** Pays de chaque indice européen (filtre du Marché). */
export const PAYS_INDICE: Record<string, string> = {
  "CAC 40": "France", DAX: "Allemagne", "FTSE MIB": "Italie", "IBEX 35": "Espagne", AEX: "Pays-Bas", "BEL 20": "Belgique",
  PSI: "Portugal", ATX: "Autriche", "OMX Helsinki 25": "Finlande", "ISEQ 20": "Irlande",
};

/** Indices d'un titre : « CAC 40 · DAX » appartient aux deux. */
export const indicesDe = (indice: string | null | undefined): string[] =>
  (indice ?? "").split("·").map((x) => x.trim()).filter(Boolean);

/** Libellé d'un indice dans le filtre : « CAC 40 (France) » en Europe. */
export const libelleIndice = (indice: string): string => (PAYS_INDICE[indice] ? `${indice} (${PAYS_INDICE[indice]})` : indice);

/** Ratios de l'indice du marché dans les mêmes hypothèses (bêta 1, UX § 23) : repères qui colorent les cases « Ratio de Sharpe »
 *  (prime ÷ risque de l'indice) et « Rentabilité pour 1 % de risque » ((taux sans risque + prime) ÷ risque de l'indice). */
export function reperesRatios(tauxSansRisque: number, primeRisque: number, volIndice: number): { sharpe: number; parRisque: number } {
  if (!(volIndice > 0)) return { sharpe: Infinity, parRisque: Infinity };
  return { sharpe: primeRisque / volIndice, parRisque: (tauxSansRisque + primeRisque) / volIndice };
}
