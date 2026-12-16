import { useEffect, useState } from "preact/hooks";
import { ajouterPositions, utilisateurCourant } from "../api";
import { Card, Details, Info, Stat } from "../components";
import { copier, limiteDevise, ouvrirTradeRepublic, texteOrdre } from "../courtier";
import { num, pct } from "../format";
import { useParametres } from "../settings";
import { coutAnnualise, planAchat, type Reglages } from "../strategy";
import { lireMarche, tauxConversion } from "../marche";
import { guideEnCours, OrdreParOrdre } from "./OrdreParOrdre";

// Frais, change, fractions et prix limite : page Paramètres. Ici : seulement l'étalement de l'achat.
const KEY = "thesee:etalement:v1";
const charger = (): Pick<Reglages, "tranches" | "frequence"> => {
  try { return { tranches: 1, frequence: "mois", ...JSON.parse(localStorage.getItem(KEY) ?? "{}") }; } catch { return { tranches: 1, frequence: "mois" }; }
};
/** Plan d'achat : combien acheter de chaque titre, à quel prix, quand, et ce que coûtent les frais. */
export function PlanAchat({ capital, lignes, prix, eurusd, annees, seuil }: {
  capital: number; lignes: { symbol: string; poids: number }[];
  prix: Record<string, number | null | undefined>; eurusd: number | null; annees: number;
  seuil?: { hausse: number; montant: number; fraisTotal: number; mois: number | null } | null;   // seuil de rentabilité (frais d'achat et de revente)
}) {
  const params = useParametres();
  const [etal, setEtal] = useState(charger());
  const maj = (p: Partial<Pick<Reglages, "tranches" | "frequence">>) => {
    const n = { ...etal, ...p };
    setEtal(n);
    try { localStorage.setItem(KEY, JSON.stringify(n)); } catch { /* ignore */ }
  };
  // Europe (PEA) : titres cotés en euros, aucun change (taux 1, ordres en euros) ; actions entières seulement (UX § 42)
  const europe = lireMarche() === "eu";
  const r: Reglages = { ...etal, fraisOrdre: params.fraisOrdre, fraisChange: params.fraisChange, fractions: params.fractions && !europe,
    margeLimite: params.margeLimite };
  const fx = tauxConversion(eurusd);
  const devise = europe ? "EUR" : params.deviseOrdres ?? "EUR";
  const symb = devise === "EUR" ? "€" : "$";
  const [message, setMessage] = useState("");
  const [connecte, setConnecte] = useState(false);
  useEffect(() => { utilisateurCourant().then((u) => setConnecte(Boolean(u))); }, []);
  const flash = (m: string) => { setMessage(m); setTimeout(() => setMessage(""), 3500); };
  const plan = planAchat(capital, lignes, prix, fx, r);
  const coutAn = coutAnnualise(plan.partFrais, r.fraisChange, annees);
  const t0 = plan.tranches[0];
  // Un ordre à la fois (UX § 60) : rouvert tout seul si un passage est en cours (retour de Trade Republic)
  const [guide, setGuide] = useState(() => Boolean(t0 && guideEnCours(t0.ordres)));
  const enregistrer = async () => {
    if (!t0 || !confirm("Enregistrer ces ordres dans « Mes positions » ? (à faire une fois les ordres exécutés)")) return;
    const lignes = t0.ordres.filter((o) => o.quantite > 0).map((o) => ({
      symbol: o.symbol, quantite: o.quantite, prix_achat_eur: Math.round((o.limite / fx) * 100) / 100,
      frais_eur: r.fraisOrdre, date_achat: new Date().toISOString().slice(0, 10), note: "Depuis le plan d'achat",
    }));
    const err = await ajouterPositions(lignes);
    flash(err ? `Erreur : ${err}` : `${lignes.length} positions enregistrées (corrige-les si le prix exécuté diffère)`);
  };

  return (
    <>
      <Card title="Passer les ordres" class="tint-accent" repliable ouvert={false} id="ordres">
        <p class="hint" style={{ marginTop: 0 }}>
          Frais {num(r.fraisOrdre, 2)} € par ordre · {europe ? "pas de change (cotation en euros)" : <>change {pct(r.fraisChange, 2, false)}</>} ·
          {" "}{r.fractions ? "fractions d'actions" : europe ? "actions entières (PEA : pas de fractions)" : "actions entières"} ·
          prix limite + {pct(r.margeLimite ?? 0, 1, false)} — <a href="#/parametres">modifier dans Paramètres</a>
        </p>
        <div class="field" style={{ marginTop: "10px" }}>Achat en
          <div class="seg full" role="group" aria-label="Nombre de tranches">
            {[1, 2, 4, 6].map((n) => (
              <button class={r.tranches === n ? "on" : ""} onClick={() => maj({ tranches: n })}>{n === 1 ? "1 fois" : `${n} fois`}</button>
            ))}
          </div>
        </div>
        {r.tranches > 1 && (
          <div class="seg full" role="group" aria-label="Fréquence">
            <button class={r.frequence === "semaine" ? "on" : ""} onClick={() => maj({ frequence: "semaine" })}>Chaque semaine</button>
            <button class={r.frequence === "mois" ? "on" : ""} onClick={() => maj({ frequence: "mois" })}>Chaque mois</button>
          </div>
        )}
        <p class="hint">
          {r.tranches === 1
            ? "Achat en une fois : c'est en moyenne le plus rentable, car l'argent est investi plus tôt (le marché monte plus souvent qu'il ne baisse)."
            : `Achat progressif (DCA) : ${num(capital / r.tranches, 2)} € par tranche. Il ne rapporte pas plus en moyenne, mais il évite de tout acheter juste avant une baisse. Il multiplie le nombre d'ordres.`}
        </p>

        {t0 && (
          <>
            <h3 class="h3">{r.tranches > 1 ? `Tranche 1 sur ${r.tranches} — ${t0.date.toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}` : "Ordres à passer"}</h3>
            <table class="table small">
              <thead><tr><th>Titre</th><th>Quantité</th><th>Limite ({symb})</th><th>Montant</th><th></th></tr></thead>
              <tbody>{t0.ordres.map((o) => (
                <tr class={o.quantite === 0 ? "muted" : ""}>
                  <td><b>{o.symbol}</b></td>
                  <td>{o.quantite === 0 ? "—" : num(o.quantite, r.fractions ? 4 : 0)}</td>
                  <td>{o.prix ? `${num(limiteDevise(o, devise, fx), 2)} ${symb}` : "—"}</td>
                  <td>{num(o.montantEur, 2)} €</td>
                  <td>{o.quantite > 0 && <button class="copier" aria-label={`Copier l'ordre ${o.symbol}`}
                    onClick={async () => flash(await copier(texteOrdre(o, undefined, devise, fx, r.fractions)) ? `Ordre ${o.symbol} copié` : "Copie impossible")}>⧉</button>}</td>
                </tr>
              ))}</tbody>
            </table>
            <div class="actions-ordres">
              <button class="more" onClick={async () => flash(await copier(t0.ordres.filter((o) => o.quantite > 0)
                .map((o) => texteOrdre(o, undefined, devise, fx, r.fractions)).join("\n")) ? "Tous les ordres sont copiés" : "Copie impossible")}>⧉ Copier tous les ordres</button>
              <button class="more" onClick={() => ouvrirTradeRepublic()}>↗ Ouvrir Trade Republic</button>
              {t0.ordres.some((o) => o.quantite > 0) && !guide && (
                <button class="more" onClick={() => setGuide(true)}>▶ Un ordre à la fois</button>
              )}
              {connecte && (
                <button class="more" onClick={enregistrer}>✓ J'ai passé ces ordres</button>
              )}
            </div>
            {guide && (
              <OrdreParOrdre ordres={t0.ordres} devise={devise} fx={fx} fractions={r.fractions} connecte={connecte}
                enregistrer={enregistrer} fermer={() => setGuide(false)} />
            )}
            {message && <p class="hint accent">{message}</p>}
            <p class="hint">Trade Republic n'a pas d'API publique : Thésée prépare les ordres, tu les recopies dans l'appli
              (recherche par ticker ou nom). Prix en {devise === "EUR" ? "euros, comme sur Trade Republic" : "dollars"}.</p>
            {plan.lignesNonAchetees.length > 0 && (
              <div class="note warn">
                {plan.lignesNonAchetees.join(", ")} : une action entière coûte plus que le montant prévu.
                Active les fractions, augmente le capital ou retire la ligne.
              </div>
            )}
            {r.tranches > 1 && (
              <Details summary={`Calendrier des ${r.tranches} tranches`}>
                <ul class="calendrier">
                  {plan.tranches.map((t, i) => (
                    <li><b>{t.date.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</b>
                      <span class="muted"> — tranche {i + 1} : {num(capital / r.tranches, 2)} €, mêmes proportions</span></li>
                  ))}
                </ul>
                <p class="hint">Les quantités des tranches suivantes sont à recalculer le jour même : les prix auront bougé.</p>
              </Details>
            )}
          </>
        )}
      </Card>

      <Card>
        <Details summary="Passer les ordres sur Trade Republic, pas à pas">
        <ol class="etapes">
          <li><b>Choisis le compte</b> : {europe ? <>ton <b>PEA</b>. Trade Republic confirme si le titre y est éligible : c'est lui qui fait foi
            (l'appli retient les sociétés dont le siège est dans l'Union européenne ou l'EEE).</>
            : <>le <b>compte-titres</b> (les actions américaines ne vont pas dans un PEA).</>}</li>
          <li><b>Cherche le titre</b> : loupe, puis le symbole ou le nom. Vérifie que c'est la bonne société et la bonne catégorie d'action.</li>
          <li><b>Appuie sur « Acheter »</b>.</li>
          <li><b>Type d'ordre : « Limite »</b>, au prix limite indiqué (dernier cours + {num((r.margeLimite ?? 0) * 100, 1)} %) : tu ne
            paieras jamais plus. Quantité : celle du plan. Validité courte (la journée) ; s'il n'est pas exécuté, relève un peu le prix le
            lendemain. {europe ? <>Dans le PEA, <b>actions entières seulement</b>.</>
              : <>Pour un montant en euros (fractions), l'ordre passe en général « au marché » : fais-le dans le créneau calme.</>}</li>
          {europe
            ? <li><b>Quand : entre 9h30 et 17h00, heure de Paris.</b> Évite la première demi-heure après l'ouverture des bourses européennes
              (9h00) et les dernières minutes avant la clôture (17h30) : les prix sautent et l'écart entre prix d'achat et de vente est plus large.</li>
            : <li><b>Quand : entre 16h00 et 21h30, heure de Paris.</b> Évite la première demi-heure après l'ouverture de Wall Street (15h30)
              et les dernières minutes avant la clôture (22h00) : les prix sautent et l'écart entre prix d'achat et de vente est plus large.
              De mi-mars à fin mars et de fin octobre à début novembre (changements d'heure décalés), Wall Street ouvre à 14h30 : décale d'une heure.</li>}
          <li><b>Vérifie le récapitulatif</b> : prix, quantité, frais ({num(r.fraisOrdre, 2)} € par ordre), total. Glisse pour confirmer.</li>
          <li><b>Suis l'ordre</b> dans ton activité : exécuté, ou en attente.</li>
          <li><b>Dans Thésée</b>, touche « J'ai passé ces ordres » : tes positions sont enregistrées, et « J'ajoute de l'argent » en tient compte.</li>
          {!europe && <li><b>Change</b> : les actions américaines se paient en dollars. Les frais de change s'appliquent à l'achat et de nouveau à la revente.</li>}
          <li><b>Ensuite</b> : ne touche plus au portefeuille. Une fois par an, rééquilibre si une ligne dépasse {pct(params.seuilReequilibrage, 0, false)}.</li>
        </ol>
        <p class="hint">Les noms des boutons peuvent varier selon la version de l'appli Trade Republic.</p>
        </Details>
      </Card>

      <Card title="Ce que coûtent les frais" repliable ouvert={false} id="frais">
        <div class="stats">
          <Stat label="Ordres" value={String(plan.nbOrdres)} sub={`${num(plan.fraisOrdres, 2)} € de frais`} />
          {!europe && <Stat label="Change" value={`${num(plan.fraisChangeEur, 2)} €`} sub={`taux 1 € = ${num(fx, 4)} $${eurusd ? "" : " (estimé)"}`} />}
          <Stat label="Total" value={`${num(plan.totalFrais, 2)} €`} sub={`${pct(plan.partFrais, 2, false)} du capital`}
            tone={plan.partFrais > 0.02 ? "bad" : plan.partFrais > 0.005 ? "neutral" : "good"} />
        </div>
        <p class="hint">
          {<>Sur l'horizon choisi, les frais ({europe ? "achat et revente" : "entrée + change à la revente"}) retirent environ <b>{pct(coutAn, 2, false)} par an</b> à la rentabilité.</>}
          {plan.nonInvesti > 0.5 && <> {num(plan.nonInvesti, 2)} € restent non investis (actions entières).</>}
          {plan.partFrais > 0.02 && <> Au-delà de 2 %, réduis le nombre de lignes ou de tranches.</>}
        </p>
        {seuil && <p class="hint">Seuil de rentabilité : le portefeuille doit monter de <b class={seuil.hausse > 0.02 ? "down" : ""}>{pct(seuil.hausse, 1, false)}</b>
          {" "}(+{num(seuil.montant, 0)} €) pour couvrir les frais d'achat et de revente ({num(seuil.fraisTotal, 0)} € en tout)
          {seuil.mois != null && <>, soit environ <b>{seuil.mois < 1 ? "moins d'un mois" : `${num(seuil.mois, 0)} mois`}</b> à la rentabilité de long terme (hypothèse)</>}.
          {seuil.hausse > 0.02 && <> C'est beaucoup : augmente le montant ou réduis le nombre de lignes (Paramètres).</>}
          <Info>Hausse nécessaire = (mise + frais de revente) / (mise − frais d'achat) − 1. Revente comptée avec le même nombre d'ordres et le
            même coût de change. La durée suppose que le portefeuille rapporte sa rentabilité de long terme chaque année.</Info></p>}
      </Card>
    </>
  );
}
