// Curseur du nombre de lignes (docs/UX_2026-12.md § 43) : 6, 8, 10 ou 12 lignes au plus, sous le choix du risque, avec ce que
// l'essai du labo a mesuré pour le cran choisi (METHODE § 51). Même réglage que « Nombre maximal de lignes » des Paramètres.
import { api } from "../api";
import { Info, useData } from "../components";
import { num, pct } from "../format";
import { CRANS_LIGNES, cranProche, mesuresLignes, type MesureLignes } from "../lignes";
import { ecrireParametres } from "../settings";

export function CurseurLignes({ n, eu }: { n: number; eu: boolean }) {
  const essai = useData(api.essaiLignes);
  const mesures = mesuresLignes(essai.data?.avec_apports);
  const horsCran = !CRANS_LIGNES.includes(n);
  const m = mesures.get(n);
  const ref = mesures.get(12);
  const choix = essai.data?.decision?.choix;
  return (
    <div class="field curseur-lignes">
      <span>Nombre de lignes : <b class="accent">au plus {n}</b>{horsCran && <small class="muted"> · réglage des Paramètres</small>}</span>
      <input type="range" min={0} max={CRANS_LIGNES.length - 1} step={1} value={cranProche(n)} aria-label="Nombre maximal de lignes"
        onInput={(ev) => ecrireParametres({ nMaxLignes: CRANS_LIGNES[Number((ev.target as HTMLInputElement).value)] })} />
      <div class="crans" aria-hidden="true">{CRANS_LIGNES.map((c) => <span class={c === n ? "on" : ""}>{c}</span>)}</div>
      {ref && (
        <div class="conseq-lignes">
          <p class="hint">Essai du labo{eu ? ", mesuré aux États-Unis (pas encore en Europe)" : ""} : 200 € tous les 2 mois de 2006
            à 2026, 1 € par ordre.
            <Info>Chaque cran rejoue la méthode avec au plus ce nombre de lignes. Moins de lignes passe moins d'ordres, mais l'écart de
              rendement pèse bien plus que les frais économisés. Une part des écarts vient du hasard des titres retenus. Il manque environ
              39 % des membres de 2008 (faillis, rachetés) : ces rendements sont flattés ; l'écart entre les crans compte plus que leur niveau.
              {choix === 12 ? " Aucun nombre plus petit n'a passé la règle du labo : 12 reste le réglage par défaut." : ""}</Info></p>
          {m ? <LigneMesure n={n} m={m} /> : <p class="hint">{n} lignes : pas mesuré.</p>}
          {n !== 12 && <LigneMesure n={12} m={ref} defaut />}
        </div>
      )}
    </div>
  );
}

function LigneMesure({ n, m, defaut }: { n: number; m: MesureLignes; defaut?: boolean }) {
  return (
    <p class={`mesure-lignes${defaut ? " muted" : ""}`}><b>{n} lignes{defaut ? " (par défaut)" : ""}</b> : {pct(m.rendement, 1, false)}/an
      {" · "}pire baisse {pct(m.pireBaisse, 0, false)} · {num(m.valeurFinale, 0)} € pour {num(m.verse, 0)} € versés · frais
      {" "}{num(m.fraisAn, 0)} €/an</p>
  );
}
