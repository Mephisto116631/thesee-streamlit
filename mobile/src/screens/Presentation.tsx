// Présentation d'une entreprise (docs/UX_2026-12.md § 35) : fiche d'un titre et carte d'une ligne du portefeuille.
import { useEffect, useState } from "preact/hooks";
import { api, ecrireVerdict, utilisateurCourant } from "../api";
import { useData } from "../components";
import { etatPresentation, verdictDe, type Verdict } from "../verdicts";

// Une instance par titre (key) : en passant d'une fiche à l'autre, le texte du titre précédent ne reste pas affiché pendant le
// chargement, et « Lire la suite » repart replié.
export function Presentation({ symbol, nom }: { symbol: string; nom?: string | null }) {
  return <Corps key={symbol} symbol={symbol} nom={nom} />;
}

const recherche = (q: string) => `https://fr.wikipedia.org/w/index.php?search=${encodeURIComponent(q)}`;

function Corps({ symbol, nom }: { symbol: string; nom?: string | null }) {
  const r = useData(() => api.presentation(symbol), [symbol]);
  const vs = useData(api.mesVerdicts);
  const [ouvert, setOuvert] = useState(false);
  const [connecte, setConnecte] = useState(false);
  const [local, setLocal] = useState<Verdict | null | undefined>(undefined);   // effet immédiat, avant la prochaine relecture
  const [erreur, setErreur] = useState<string | null>(null);
  useEffect(() => { utilisateurCourant().then((u) => setConnecte(Boolean(u))).catch(() => setConnecte(false)); }, []);
  const p = r.data;
  if (!p) return null;
  const verdict = local !== undefined ? local : verdictDe(vs.data, symbol, p.titre);
  const etat = etatPresentation(p, verdict);
  const juger = async (v: Verdict | null) => {
    if (!p.titre) return;
    setLocal(v); setErreur(null);
    const e = await ecrireVerdict(symbol, p.titre, v);
    if (e) { setErreur(e); setLocal(undefined); }
  };
  const texte = (
    <>
      <p class={ouvert ? "" : "trois-lignes"}>{p.texte}</p>
      {!ouvert && p.texte.length > 160 && <button class="link petit" onClick={() => setOuvert(true)}>Lire la suite</button>}
    </>
  );
  const err = erreur && <p class="hint down">Verdict non enregistré : {erreur}</p>;
  if (etat === "validee") return (
    <div class="presentation">
      {texte}
      <p class="hint">Validée par toi · <button class="link petit" onClick={() => juger(null)}>annuler</button>
        {p.url && <> · Source : <a href={p.url} target="_blank" rel="noopener">Wikipédia</a> (CC BY-SA)</>}</p>
      {err}
    </div>
  );
  if (etat === "refusee") return (
    <div class="presentation a-verifier">
      <p class="hint"><span class="badge neutral">À vérifier</span> Tu as indiqué que la page « {p.titre} » n'est pas cette entreprise.</p>
      <p class="hint"><a href={recherche(nom || symbol)} target="_blank" rel="noopener">Chercher sur Wikipédia</a> ·{" "}
        <button class="link petit" onClick={() => juger(null)}>annuler</button></p>
      {err}
    </div>
  );
  // Groupe « À vérifier » : page trouvée par la recherche sans preuve que ce soit cette entreprise, ou aucune page
  if (etat === "a_verifier" || etat === "aucune") return (
    <div class="presentation a-verifier">
      <p class="hint"><span class="badge neutral">À vérifier</span>{" "}
        {p.titre ? <>Page trouvée par la recherche, sans preuve que ce soit cette entreprise (homonyme possible).</>
          : <>Aucune page Wikipédia trouvée automatiquement pour cette entreprise.</>}</p>
      {p.titre && texte}
      {p.url && <p class="hint"><a href={p.url} target="_blank" rel="noopener">
        {p.titre ? <>Voir la page « {p.titre} » sur Wikipédia</> : <>Chercher sur Wikipédia</>}</a></p>}
      {p.titre && (connecte
        ? <div class="chips wrap" role="group" aria-label="Ton verdict sur cette page">
            <button class="chip" onClick={() => juger("juste")}>C'est la bonne entreprise</button>
            <button class="chip" onClick={() => juger("faux")}>Ce n'est pas elle</button>
          </div>
        : <p class="hint">Connecte-toi pour donner ton verdict sur cette page.</p>)}
      {err}
    </div>
  );
  return (
    <div class="presentation">
      {texte}
      <p class="hint">
        {p.langue === "en" && <>Résumé en anglais : pas de page Wikipédia en français. </>}
        {p.source === "wikipedia" && p.url
          ? <>Source : <a href={p.url} target="_blank" rel="noopener">Wikipédia</a> (CC BY-SA).</>
          : <>Présentation écrite par Thésée.</>}
      </p>
    </div>
  );
}
