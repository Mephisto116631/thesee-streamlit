// Curseur du nombre de lignes (docs/UX_2026-12.md §§ 43 et 57) : 6, 8, 10 ou 12 lignes au plus, sous le choix du risque, avec ce que
// l'essai du labo a mesuré pour le cran choisi (METHODE § 51). Même réglage que « Nombre maximal de lignes » des Paramètres.
import { api } from "../api";
import { Info, useData } from "../components";
import { num, pct } from "../format";
import { CRANS_LIGNES, cranProche, fraisAchatLignes, mesuresLignes, pour100Verses, type MesureLignes } from "../lignes";
import { ecrireParametres } from "../settings";

/** `montant` : € placés en actions (achetés en lignes) ; `nLignes` : lignes du portefeuille conseillé au réglage actuel
 *  (null si inconnu : on compte alors `n`, le maximum). */
export function CurseurLignes({ n, eu, montant, fraisOrdre, nLignes }: {
  n: number; eu: boolean; montant: number; fraisOrdre: number; nLignes: number | null;
}) {
  const essai = useData(api.essaiLignes);
  const mesures = mesuresLignes(essai.data?.avec_apports);
  const horsCran = !CRANS_LIGNES.includes(n);
  const m = mesures.get(n);
  const ref = mesures.get(12);
  const choix = essai.data?.decision?.choix;
  const achat = fraisAchatLignes(nLignes ?? n, montant, fraisOrdre);
  return (
    <div class="field curseur-lignes">
      <span>Nombre de lignes : <b class="accent">au plus {n}</b>{horsCran && <small class="muted"> · réglage des Paramètres</small>}</span>
      <input type="range" min={0} max={CRANS_LIGNES.length - 1} step={1} value={cranProche(n)} aria-label="Nombre maximal de lignes"
        onInput={(ev) => ecrireParametres({ nMaxLignes: CRANS_LIGNES[Number((ev.target as HTMLInputElement).value)] })} />
      <div class="crans" aria-hidden="true">{CRANS_LIGNES.map((c) => <span class={c === n ? "on" : ""}>{c}</span>)}</div>
      {ref && (
        <div class="conseq-lignes">
          <p class="hint">Essai du labo{eu ? ", mesuré aux États-Unis (pas encore en Europe)" : ""} : versements tous les 2 mois de
            2006 à 2026, ramenés à 100 € versés.
            <Info>L'essai verse 200 € tous les 2 mois{ref.verse > 0 ? ` (${num(ref.verse, 0)} € en tout)` : ""}, 1 € par ordre ; les
              résultats sont ramenés à 100 € versés, ce qui vaut à n'importe quelle échelle, aux frais fixes près. Chaque cran rejoue la méthode avec au plus ce nombre de lignes. Moins de lignes passe moins d'ordres, mais l'écart de
              rendement pèse bien plus que les frais économisés. Une part des écarts vient du hasard des titres retenus. Il manque environ
              39 % des membres de 2008 (faillis, rachetés) : ces rendements sont flattés ; l'écart entre les crans compte plus que leur niveau.
              {choix === 12 ? " Aucun nombre plus petit n'a passé la règle du labo : 12 reste le réglage par défaut." : ""}</Info></p>
          {m ? <LigneMesure n={n} m={m} /> : <p class="hint">{n} lignes : pas mesuré.</p>}
          {n !== 12 && <LigneMesure n={12} m={ref} defaut />}
        </div>
      )}
      {achat && (
        <p class={`hint${achat.lourds ? " warn" : ""}`}>Avec tes {num(montant, 0)} € : {achat.ordres} ordre{achat.ordres > 1 ? "s" : ""}, soit
          {" "}{num(achat.frais, 2)} € de frais ({pct(achat.part, 1, false)}).
          {achat.lourds ? " C'est beaucoup : avec moins de lignes, tu passes moins d'ordres." : ""}</p>
      )}
    </div>
  );
}

function LigneMesure({ n, m, defaut }: { n: number; m: MesureLignes; defaut?: boolean }) {
  const v100 = pour100Verses(m);
  return (
    <p class={`mesure-lignes${defaut ? " muted" : ""}`}><b>{n} lignes{defaut ? " (par défaut)" : ""}</b> : {pct(m.rendement, 1, false)}/an
      {" · "}pire baisse {pct(m.pireBaisse, 0, false)}
      {v100 != null && <>{" · "}100 € versés → {num(v100, 0)} €</>}
      {m.ordresAn > 0 && <>{" · "}{num(m.ordresAn, 0)} ordres/an</>}</p>
  );
}
