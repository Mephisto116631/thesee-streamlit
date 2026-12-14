// « Nouveautés » : ce qui a changé dans l'appli, en mots simples, du plus récent au plus ancien (docs/UX_2026-12.md § 25).
import { useEffect, useState } from "preact/hooks";
import { Card } from "../components";
import { choisirMarche, lireMarche } from "../marche";
import { estNouvelle, lireVu, marquerVu, NOUVEAUTES, parJour, type Nouveaute } from "../nouveautes";
import { marquerProblemesVus } from "../surveillance";
import { CarteAsurveiller } from "./Surveillance";

const jourLong = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

export function Nouveautes() {
  // Ce qui était nouveau à l'ouverture reste marqué « Nouveau » pendant la lecture
  const [vu] = useState(lireVu);
  useEffect(() => { marquerVu(); marquerProblemesVus(); }, []);
  const ouvrir = (x: Nouveaute) => (ev: Event) => {
    if (!x.lien) return;
    if (x.marche && x.marche !== lireMarche()) { ev.preventDefault(); choisirMarche(x.marche); location.hash = x.lien; }
  };
  return (
    <div class="screen">
      <header class="screen-head">
        <a class="back" href="#/analyse" aria-label="Retour">‹</a>
        <div class="grow"><h1>Nouveautés</h1><p class="sub">Ce qui a changé dans l'appli, du plus récent au plus ancien</p></div>
      </header>
      <CarteAsurveiller />
      {parJour(NOUVEAUTES).map((g) => (
        <Card title={jourLong(g.date)}>
          <ul class="nouveautes">
            {g.items.map((x) => (
              <li>
                <b>{x.titre}</b>
                {estNouvelle(x, vu) && <span class="badge-exp">Nouveau</span>}
                {x.marche && <span class="tag-marche">{x.marche === "eu" ? "Europe" : "USA"}</span>}
                <p>{x.texte}</p>
                {x.lien && <a href={x.lien} onClick={ouvrir(x)}>Voir ›</a>}
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </div>
  );
}
