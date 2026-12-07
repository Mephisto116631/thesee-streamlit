// Ce que le risque rapporte : deux mesures côte à côte, et l'explication de l'hypothèse de rentabilité (docs/METHODE.md § 32).
import { Info, Stat } from "./components";
import { dateFr, num, pct, ratioPct, sharpe } from "./format";
import { lireTauxMarche, useParametres } from "./settings";
import { lireMarche, repereMarche, reperesRatios } from "./marche";


/** D'où vient le taux sans risque affiché. */
function origineTaux(auto: boolean): string {
  const m = lireTauxMarche();
  const nom = lireMarche() === "eu" ? "€STR, taux de la BCE au jour le jour" : "taux du Trésor américain à 3 mois";
  if (auto && m) return `${nom}${m.date ? ` du ${dateFr(m.date)}` : ""}, suivi automatiquement`;
  return "valeur réglée dans les Paramètres";
}

/** Bulle « i » : d'où vient la rentabilité de long terme (hypothèse, pas une prévision). */
export function InfoHypotheseRendement() {
  const p = useParametres();
  return (
    <Info>Hypothèse, pas une prévision. Pour chaque titre : {pct(1 - p.poidsHistorique, 0, false)} du modèle CAPM (taux sans risque
      {" "}{pct(p.tauxSansRisque, 2, false)} + bêta × prime de risque {pct(p.primeRisque, 0, false)}) et {pct(p.poidsHistorique, 0, false)} de
      {" "}son rendement des 3 dernières années. Le bêta mesure combien le titre bouge avec le marché : c'est du risque, et il se mesure bien.
      La rentabilité, elle, ne se prévoit pas : 17 modèles testés, aucun fiable. Une bonne période passée ne garantit pas la suivante.
      Réglable dans les Paramètres.</Info>
  );
}

/** Rentabilité pour 1 % de risque et ratio de Sharpe, avec leurs explications. */
export function RatiosRisque({ rendement, vol }: { rendement: number; vol: number }) {
  const p = useParametres();
  const rf = p.tauxSansRisque;
  const s = sharpe(rendement, vol, rf);
  const rep = repereMarche();
  // L'indice dans les mêmes hypothèses (bêta 1 ; repère du marché, METHODE § 4.48) : la case est verte si le portefeuille
  // fait mieux, quel que soit le niveau des taux du marché (UX § 23)
  const ref = reperesRatios(rf, p.primeRisque, rep.vol);
  const sp = ref.sharpe;
  const indice = rep.nom === "S&P 500" ? "S&P 500" : "indice";
  return (
    <>
      <Stat label="Rentabilité pour 1 % de risque" tone={rendement / vol >= ref.parRisque ? "good" : "neutral"}
        sub={<>{indice} ≈ <span class="nowrap">{ratioPct(rf + p.primeRisque, rep.vol)}</span></>}
        value={<>{ratioPct(rendement, vol)}<Info>Rentabilité de long terme ÷ risque : {pct(rendement, 1, false)} ÷ {pct(vol, 0, false)}.
          Pour chaque 1 % de risque (volatilité) supporté, {num(rendement / vol, 2)} % de rentabilité par an (hypothèse). Simple à lire,
          mais il ne retire pas ce qu'un placement sans risque rapporte déjà : il flatte un peu les portefeuilles calmes.
          Repère : {rep.nom === "S&P 500" ? "le S&P 500" : "l'indice de la zone euro"} dans les mêmes hypothèses ≈ {ratioPct(rf + p.primeRisque, rep.vol)} ;
          la case est verte au-dessus.</Info></>} />
      <Stat label="Ratio de Sharpe" tone={s >= sp ? "good" : "neutral"} sub={<>{indice} ≈ {num(sp, 2)}</>}
        value={<>{num(s, 2)}<Info>(Rentabilité − taux sans risque) ÷ risque : ({pct(rendement, 1, false)} − {pct(rf, 2, false)}) ÷
          {" "}{pct(vol, 0, false)} = {num(s, 2)}. Ce que le risque rapporte <b>en plus</b> d'un placement sans risque ({origineTaux(p.tauxSansRisqueAuto !== false)}).
          C'est la mesure de référence. Repère : {rep.nom === "S&P 500" ? "le S&P 500" : "l'indice de la zone euro"} dans les mêmes hypothèses ≈ {num(sp, 2)} ; au-dessus, le risque est
          mieux payé que l'indice (la case est verte), toujours selon l'hypothèse de rentabilité.</Info></>} />
    </>
  );
}
