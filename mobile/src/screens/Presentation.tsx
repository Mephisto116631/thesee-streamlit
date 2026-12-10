// Présentation d'une entreprise (docs/UX_2026-12.md § 35) : fiche d'un titre et carte d'une ligne du portefeuille.
import { useState } from "preact/hooks";
import { api } from "../api";
import { useData } from "../components";

// Une instance par titre (key) : en passant d'une fiche à l'autre, le texte du titre précédent ne reste pas affiché pendant le
// chargement, et « Lire la suite » repart replié.
export function Presentation({ symbol }: { symbol: string }) {
  return <Corps key={symbol} symbol={symbol} />;
}

function Corps({ symbol }: { symbol: string }) {
  const r = useData(() => api.presentation(symbol), [symbol]);
  const [ouvert, setOuvert] = useState(false);
  const p = r.data;
  if (!p) return null;
  // Groupe « À vérifier » : page trouvée par la recherche sans preuve que ce soit cette entreprise, ou aucune page
  if (p.source === "a_verifier") return (
    <div class="presentation a-verifier">
      <p class="hint"><span class="badge neutral">À vérifier</span>{" "}
        {p.titre ? <>Page trouvée par la recherche, sans preuve que ce soit cette entreprise (homonyme possible).</>
          : <>Aucune page Wikipédia trouvée automatiquement pour cette entreprise.</>}</p>
      {p.titre && <p class={ouvert ? "" : "trois-lignes"}>{p.texte}</p>}
      {p.titre && !ouvert && p.texte.length > 160 && <button class="link petit" onClick={() => setOuvert(true)}>Lire la suite</button>}
      {p.url && <p class="hint"><a href={p.url} target="_blank" rel="noopener">
        {p.titre ? <>Voir la page « {p.titre} » sur Wikipédia</> : <>Chercher sur Wikipédia</>}</a></p>}
    </div>
  );
  return (
    <div class="presentation">
      <p class={ouvert ? "" : "trois-lignes"}>{p.texte}</p>
      {!ouvert && p.texte.length > 160 && <button class="link petit" onClick={() => setOuvert(true)}>Lire la suite</button>}
      <p class="hint">
        {p.langue === "en" && <>Résumé en anglais : pas de page Wikipédia en français. </>}
        {p.source === "wikipedia" && p.url
          ? <>Source : <a href={p.url} target="_blank" rel="noopener">Wikipédia</a> (CC BY-SA).</>
          : <>Présentation écrite par Thésée.</>}
      </p>
    </div>
  );
}
