// Surveillance des calculs (docs/UX_2026-12.md § 56) : carte des Paramètres et carte « À surveiller » des Nouveautés.
import { useState } from "preact/hooks";
import { Card } from "../components";
import { problemes, useSurveillance, verifierWorkflows, type Constat, type Etat } from "../surveillance";

const BADGE: Record<Etat, [string, string]> = {
  ok: ["En ordre", "good"], entretien: ["Entretien à prévoir", "neutral"], panne: ["En panne", "bad"], inconnu: ["Pas de passage récent", "none"],
};
const quand = (iso: string | null) => (iso ? new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

/** Paramètres › Surveillance des calculs : une ligne par workflow, bouton « Vérifier maintenant ». */
export function CarteSurveillance() {
  const { bilan } = useSurveillance();
  const [enCours, setEnCours] = useState(false);
  const verifier = async () => { setEnCours(true); try { await verifierWorkflows(true); } finally { setEnCours(false); } };
  return (
    <Card title="Surveillance des calculs" repliable ouvert={problemes(bilan).length > 0} id="surveillance">
      <p class="hint" style={{ marginTop: 0 }}>Les calculs tournent sur GitHub. L'appli vérifie qu'ils marchent, au plus toutes les 6 heures,
        et signale dans <a href="#/nouveautes">Nouveautés</a> une panne ou un entretien à prévoir, avec la phrase à donner pour réparer.</p>
      {bilan?.constats.length ? (
        <ul class="liste-labo">
          {bilan.constats.map((c) => (
            <li class="ligne-labo">
              <div class="tete"><b>{c.nom}</b><span class={`badge ${BADGE[c.etat][1]}`}>{BADGE[c.etat][0]}</span></div>
              <p class="hint" style={{ marginTop: "4px" }}>Dernier passage : {quand(c.dernier)}{c.etat !== "ok" ? ` — ${c.raison}` : ""}.
                {c.lien && <> <a href={c.lien} target="_blank" rel="noopener">Voir sur GitHub ›</a></>}</p>
            </li>
          ))}
        </ul>
      ) : <p class="hint">Pas encore vérifié.</p>}
      {bilan?.erreur && <div class="note warn">Dernière vérification impossible ({bilan.erreur}) : les états affichés sont les derniers connus.</div>}
      <button class="more" onClick={verifier} disabled={enCours}>{enCours ? "Vérification…" : "Vérifier maintenant"}</button>
      {bilan && <p class="hint">Vérifié le {quand(bilan.verifie_le)}. Ce qu'il faut faire en cas de problème : docs/ENTRETIEN.md, dans le dépôt.</p>}
    </Card>
  );
}

function Probleme({ c }: { c: Constat }) {
  return (
    <li>
      <b>{c.nom}</b> <span class={`badge ${BADGE[c.etat][1]}`}>{BADGE[c.etat][0]}</span>
      <p>{c.raison.charAt(0).toUpperCase() + c.raison.slice(1)}.</p>
      {c.phrase && <p class="hint">À donner à qui fait l'entretien (assistant de code ou développeur) : « {c.phrase} »</p>}
      {c.lien && <a href={c.lien} target="_blank" rel="noopener">Voir sur GitHub ›</a>}
    </li>
  );
}

/** Nouveautés : en tête, tant qu'un problème existe. */
export function CarteAsurveiller() {
  const { bilan } = useSurveillance();
  const ps = problemes(bilan);
  if (!ps.length) return null;
  return (
    <Card title="À surveiller" class="tint-accent">
      <ul class="nouveautes">{ps.map((c) => <Probleme c={c} />)}</ul>
      <p class="hint"><a href="#/parametres">Surveillance des calculs (Paramètres) ›</a></p>
    </Card>
  );
}
