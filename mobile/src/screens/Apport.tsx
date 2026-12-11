// « J'ajoute de l'argent » (docs/UX_2026-12.md § 39) : répartir un apport sans rien vendre, en tenant compte de mes positions.
// Cible : recalculée avec les données du jour si l'essai du labo l'a adoptée (METHODE § 4.70), sinon celle de la révision.
import { useEffect, useMemo, useState } from "preact/hooks";
import { api, lirePositions, utilisateurCourant, type Position } from "../api";
import { planApport } from "../apport";
import { Card, Info, Loading, useData } from "../components";
import { dateFr, num } from "../format";
import { infoMarche, tauxConversion } from "../marche";
import { prochaineRevision } from "../revision";
import { useParametres } from "../settings";
import { PlanAchat } from "./PlanAchat";

type Lignes = { symbol: string; poids: number }[];

export function CarteApport({ base, recalculer, partActions, poche, dateRevision, prix, eurusd, annees }: {
  base: Lignes; recalculer: () => Lignes | null; partActions: number; poche: { part: number; lignes: Lignes } | null;
  dateRevision: string | null; prix: Record<string, number | null | undefined>; eurusd: number | null; annees: number;
}) {
  const [ouvert, setOuvert] = useState(false);
  const [txt, setTxt] = useState("200");
  const [positions, setPositions] = useState<Position[] | null>(null);
  const params = useParametres();
  const ex = useData(api.examen);
  const snap = useData(api.snapshot);
  const nomDe = new Map((snap.data ?? []).map((t) => [t.symbol, t.nom]));
  const essai = (ex.data ?? []).find((r) => r.nom === "examen_apports");
  const adopte = essai?.diagnostics?.decision?.adopte === true;
  // Nombre de lignes par apport retenu par le labo pour ce marché (UX § 44, METHODE § 52) ; sans résultat : toutes les lignes
  const essaiLignes = (ex.data ?? []).find((r) => r.nom === (infoMarche().code === "eu" ? "examen_pea_entieres" : "examen_apports_lignes"));
  const choixLignes = essaiLignes?.diagnostics?.decision?.choix;
  const nLignes = typeof choixLignes === "number" && choixLignes > 0 ? choixLignes : null;
  // PEA : rythme conseillé par le labo (UX § 46, METHODE § 54) ; « G6 » = 2 fois par an, aux révisions
  const europe = infoMarche().code === "eu";
  const rythmeG6 = europe && (ex.data ?? []).find((r) => r.nom === "examen_pea_rythme")?.diagnostics?.decision?.choix === "G6";
  const prochaine = prochaineRevision(params.rythmeRevision ?? 6, new Date(), dateRevision);
  useEffect(() => {
    if (!ouvert) return;
    utilisateurCourant().then((u) => (u ? lirePositions() : [])).then(setPositions).catch(() => setPositions([]));
  }, [ouvert]);
  // Cible recalculée : calculée seulement quand la carte est ouverte et que l'essai l'a adoptée
  const recalculee = useMemo(() => (ouvert && adopte ? recalculer() : null), [ouvert, adopte, recalculer]);
  const cible = recalculee?.length ? recalculee : base;
  const fx = tauxConversion(eurusd);
  const detenu = new Map<string, number>();
  for (const x of positions ?? []) {
    const c = prix[x.symbol];
    if (c != null) detenu.set(x.symbol, (detenu.get(x.symbol) ?? 0) + x.quantite * c / fx);
  }
  const montant = Math.max(0, Number(txt.replace(",", ".")) || 0);
  const plan = planApport({ montant, base: cible, partActions, poche, detenu, fraisOrdre: params.fraisOrdre, nLignes });
  const totalActions = plan.achats.reduce((a, x) => a + x.montant, 0);
  const valeurDetenue = [...detenu.values()].reduce((a, v) => a + v, 0);
  const rev = dateRevision ? `de la révision du ${dateFr(dateRevision)}` : "de la dernière révision";
  const source = recalculee?.length ? <>Cible recalculée aujourd'hui avec les données du jour (essai du labo : adoptée).</>
    : infoMarche().code === "eu" && !essai ? <>Cible {rev} (le labo européen n'a pas fait l'essai de la cible recalculée).</>
      : essai ? <>Cible {rev} (essai du labo : la cible recalculée n'a pas fait mieux).</>
        : <>Cible {rev} (l'essai du labo n'a pas encore de résultat).</>;
  return (
    <>
      <button class="more" onClick={() => setOuvert(!ouvert)} aria-expanded={ouvert}>{ouvert ? "Masquer l'apport ▴" : "J'ajoute de l'argent ▾"}</button>
      {ouvert && (
        <Card title="J'ajoute de l'argent">
          <label class="field" style={{ marginTop: 0 }}>Montant (€)
            <input type="number" inputMode="decimal" min={0} value={txt} onInput={(ev) => setTxt((ev.target as HTMLInputElement).value)} /></label>
          <p class="hint">{source} Rien n'est vendu.</p>
          {europe && <p class="hint">PEA : 150 000 € de versements au plus (les gains ne comptent pas). Un retrait avant 5 ans ferme le
            plan, sauf exceptions prévues par la loi.</p>}
          {rythmeG6 && <p class="hint">Dans le PEA, mieux vaut verser <b>2 fois par an, au moment des révisions</b> (janvier et juillet).
            Prochaine révision : {dateFr(prochaine.toISOString().slice(0, 10))}.<Info>Essai du labo : verser 2 fois par an aux révisions
            n'a pas fait moins bien que 200 € tous les 2 mois, avec moins d'ordres. C'est un conseil : tu peux ajouter de l'argent à tout
            moment.</Info></p>}
          {positions === null ? <Loading /> : (
            <>
              <p class="hint">{positions.length
                ? <>Tient compte de tes positions ({num(valeurDetenue, 0)} € aujourd'hui) : l'argent va {nLignes
                  ? <>aux <b>{nLignes} lignes les plus en retard</b> sur la cible.<Info>Une ligne est en retard quand elle pèse moins que sa
                    part prévue, en comptant l'argent ajouté. Essai du labo : n'acheter que les {nLignes} plus en retard n'a pas fait moins
                    bien que de tout répartir, avec {nLignes} ordres au lieu d'une dizaine. Les autres lignes en retard seront servies aux
                    prochains apports ou à la révision.</Info></>
                  : "d'abord aux lignes en retard sur la cible."}</>
                : <>Aucune position enregistrée (onglet Positions, connexion) : l'apport suit les poids de la cible.</>}</p>
              {plan.achats.length > 0 && (
                <ul class="achats">
                  {plan.achats.map((a) => <li><b>{a.symbol}</b><span class="muted ellipsis">{nomDe.get(a.symbol) ?? ""}</span>
                    <span class="nowrap"><b>{num(a.montant, 0)} €</b></span></li>)}
                </ul>
              )}
              {plan.sansRisque >= 1 && <p class="hint">Poche sans risque (livret, fonds euros…) : <b>{num(plan.sansRisque, 0)} €</b>.</p>}
              {params.fraisOrdre > 0 && plan.achats.length > 0 && (
                <p class="hint">Frais d'ordres estimés : {num(plan.frais, 0)} €.{plan.petites.length
                  ? ` Pour ${plan.petites.join(", ")}, les frais dépassent 5 % du montant : tu peux les garder pour un prochain apport.` : ""}</p>
              )}
              {totalActions > 0 && (
                <PlanAchat capital={totalActions} lignes={plan.achats.map((a) => ({ symbol: a.symbol, poids: a.montant / totalActions }))}
                  prix={prix} eurusd={eurusd} annees={annees} />
              )}
            </>
          )}
        </Card>
      )}
    </>
  );
}
