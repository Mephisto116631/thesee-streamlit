// Un ordre à la fois (docs/UX_2026-12.md § 60) : Trade Republic n'a pas d'API, chaque ordre se recopie à la main.
// Un seul ordre à l'écran, quantité et prix limite copiés séparément, avancement gardé sur le téléphone.
import { useEffect, useState } from "preact/hooks";
import { type Avancement, champsOrdre, copier, ecrireAvancement, lireAvancement, ouvrirTradeRepublic, signatureOrdres } from "../courtier";
import { num } from "../format";
import type { Ordre } from "../strategy";

export function OrdreParOrdre({ ordres, devise, fx, fractions, connecte, enregistrer, fermer }: {
  ordres: Ordre[]; devise: "EUR" | "USD"; fx: number; fractions: boolean; connecte: boolean;
  enregistrer: () => void; fermer: () => void;
}) {
  const aPasser = ordres.filter((o) => o.quantite > 0);
  const cle = signatureOrdres(aPasser);
  const [av, setAv] = useState<Avancement>(() => lireAvancement(cle));
  useEffect(() => { setAv(lireAvancement(cle)); }, [cle]);
  const aller = (index: number) => { const a = { ...av, index }; setAv(a); ecrireAvancement(a); };
  const [message, setMessage] = useState("");
  const flash = (m: string) => { setMessage(m); setTimeout(() => setMessage(""), 2500); };
  const n = aPasser.length;
  const symb = devise === "EUR" ? "€" : "$";

  if (av.index >= n) {
    return (
      <div class="ordre-guide">
        <p><b>{n === 1 ? "L'ordre est passé." : `Les ${n} ordres sont passés.`}</b></p>
        {connecte
          ? <button class="more primaire" onClick={enregistrer}>✓ J'ai passé ces ordres</button>
          : <p class="hint">Connecte-toi (onglet Positions) pour enregistrer ces positions dans Thésée.</p>}
        <div class="actions-ordres">
          <button class="more" onClick={() => aller(0)}>Recommencer</button>
          <button class="more" onClick={fermer}>Fermer</button>
        </div>
      </div>
    );
  }

  const o = aPasser[av.index];
  const c = champsOrdre(o, devise, fx, fractions);
  const copie = async (texte: string, quoi: string) => flash(await copier(texte) ? `${quoi} copié${quoi === "Prix limite" ? "" : "e"}` : "Copie impossible");
  return (
    <div class="ordre-guide">
      <p class="hint" style={{ margin: 0 }}>Ordre {av.index + 1} sur {n}</p>
      <p class="ordre-guide-titre"><b>{o.symbol}</b> <span class="muted">· acheter, ordre « Limite », valable la journée</span></p>
      <div class="champ-ordre">
        <span>Quantité</span><b>{c.quantite}</b>
        <button class="copier" aria-label={`Copier la quantité de ${o.symbol}`} onClick={() => copie(c.quantite, "Quantité")}>⧉</button>
      </div>
      <div class="champ-ordre">
        <span>Prix limite</span><b>{c.limite} {symb}</b>
        <button class="copier" aria-label={`Copier le prix limite de ${o.symbol}`} onClick={() => copie(c.limite, "Prix limite")}>⧉</button>
      </div>
      <p class="hint">Montant estimé : {num(o.montantEur, 2)} €</p>
      {message && <p class="hint accent">{message}</p>}
      <div class="actions-ordres">
        <button class="more" onClick={() => ouvrirTradeRepublic()}>↗ Ouvrir Trade Republic</button>
      </div>
      <div class="actions-ordres">
        <button class="more" disabled={av.index === 0} onClick={() => aller(av.index - 1)}>← Précédent</button>
        <button class="more primaire" onClick={() => aller(av.index + 1)}>Fait, suivant →</button>
      </div>
      <button class="more" onClick={fermer}>Fermer</button>
    </div>
  );
}

/** Vrai si un passage un par un de ces ordres est en cours aujourd'hui (à rouvrir après un retour de Trade Republic). */
export const guideEnCours = (ordres: Ordre[]) => lireAvancement(signatureOrdres(ordres.filter((o) => o.quantite > 0))).index > 0;
