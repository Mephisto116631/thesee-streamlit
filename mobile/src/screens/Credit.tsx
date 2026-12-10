// Curseur de période du crédit (docs/METHODE.md § 4.69, docs/UX_2026-12.md § 38) : Accueil (humeur du marché) et onglet Risque.
import { ZoneBadge } from "../components";
import { CRANS, creditChoisi, useCran } from "../credit";
import { moisAn, num, pb } from "../format";

export function CurseurCredit({ o, eu }: { o: any; eu: boolean }) {
  const [cran, setCran] = useCran();
  const m = creditChoisi(o, cran);
  if (!m) return null;
  const i = Math.max(0, CRANS.findIndex((c) => c.k === cran));
  const baa = m.serie === "baa";
  const debutHy = o?.credit_depuis ? moisAn(o.credit_depuis) : null;
  const libelle = baa ? "Écart Baa américain" : eu ? "Crédit High Yield (zone euro)" : "Crédit High Yield";
  // Le cran « série » se lit par son année de début (« Depuis 2023 ») : c'est toute la série High Yield
  const etiquette = (k: string, label: string) => (k === "serie" && o?.credit_depuis ? `Depuis ${String(o.credit_depuis).slice(0, 4)}` : label);
  return (
    <div class="ligne-indic curseur-credit">
      <div class="rb-head"><span class="rb-label">{libelle}</span>
        <span class="rb-value">{pb(m.bp)} <ZoneBadge k="spread_pct" v={m.pct} /></span></div>
      <p class="hint">Plus cher qu'à {num(m.pct, 0)} % des jours {m.depuis ? `depuis ${moisAn(m.depuis)}` : "de la période disponible"}.</p>
      <input type="range" min={0} max={CRANS.length - 1} step={1} value={i} aria-label="Période de comparaison du crédit"
        onInput={(e) => setCran(CRANS[Number((e.target as HTMLInputElement).value)].k)} />
      <div class="crans" aria-hidden="true">{CRANS.map((c) => <span class={c.k === cran ? "on" : ""}>{etiquette(c.k, c.label)}</span>)}</div>
      {baa && <p class="hint">FRED ne sert le High Yield que depuis {debutHy ?? "peu"} : au-delà, on compare l'écart Baa américain
        (entreprises mieux notées), sur la même échelle de rang{eu ? ", repère mondial comme le VIX" : ""}.</p>}
      {m.repli && <p class="hint">Les autres périodes arrivent avec la prochaine mise à jour des données.</p>}
    </div>
  );
}
