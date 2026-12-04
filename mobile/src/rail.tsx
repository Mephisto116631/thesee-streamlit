// Rail de défilement latéral (docs/UX_2026-12.md) : un trait sur le bord droit qu'on fait glisser du doigt pour parcourir
// une longue page, avec une bulle qui nomme la section (ou le titre, dans la liste du Marché), et un menu ☰ des sections.
// Les sections sont les cartes (data-rail, posé par Card) ; les lignes de liste portent data-rail-item.
import { useEffect, useRef, useState } from "preact/hooks";

export interface Repere { nom: string; haut: number; cle?: string }

export const SEUIL_PAGE_LONGUE = 2.5;   // le rail n'apparaît qu'au-delà de 2,5 hauteurs d'écran
export const EVT_OUVRIR_CARTE = "thesee:ouvrir-carte";

/** Position du doigt sur le rail (0 en haut, 1 en bas) -> défilement de la page. */
export function defilementPour(fraction: number, hauteurPage: number, hauteurVue: number): number {
  const max = Math.max(0, hauteurPage - hauteurVue);
  return Math.round(Math.max(0, Math.min(1, fraction)) * max);
}

/** Place d'un repère sur le rail (0 à 1) : la section arrive en haut de l'écran quand le doigt est sur son repère. */
export function placeRepere(haut: number, hauteurPage: number, hauteurVue: number): number {
  const max = Math.max(1, hauteurPage - hauteurVue);
  return Math.max(0, Math.min(1, haut / max));
}

/** Section lue en haut de l'écran pour un défilement donné (la dernière commencée). */
export function sectionA<T extends { haut: number }>(reperes: T[], defilement: number, marge = 96): T | null {
  let r: T | null = null;
  for (const s of reperes) if (s.haut <= defilement + marge) r = s;
  return r ?? reperes[0] ?? null;
}

function mesurer(): { reperes: Repere[]; items: Repere[] } {
  const y = window.scrollY;
  const lire = (sel: string, attr: string) => Array.from(document.querySelectorAll<HTMLElement>(sel))
    .map((el) => ({ nom: el.getAttribute(attr) ?? "", haut: el.getBoundingClientRect().top + y, cle: el.getAttribute("data-rail-cle") ?? undefined }))
    .filter((r) => r.nom);
  return { reperes: lire("main [data-rail]", "data-rail"), items: lire("main [data-rail-item]", "data-rail-item") };
}

/** Saute à une section, déplie sa carte si elle est repliée. Le défilement attend le dépliage (deux images), puis remesure
 * la carte : en bas de page, la place n'existe qu'une fois la carte ouverte. */
export function allerA(r: Repere) {
  if (r.cle) window.dispatchEvent(new CustomEvent(EVT_OUVRIR_CARTE, { detail: r.cle }));
  const aller = () => {
    const el = r.cle ? document.querySelector<HTMLElement>(`[data-rail-cle="${CSS.escape(r.cle)}"]`) ?? document.getElementById(r.cle) : null;
    const haut = el ? el.getBoundingClientRect().top + window.scrollY : r.haut;
    window.scrollTo({ top: Math.max(0, haut - 8), behavior: "auto" });
  };
  requestAnimationFrame(() => requestAnimationFrame(aller));
}

export function RailSections({ route }: { route: string }) {
  const [m, setM] = useState<{ reperes: Repere[]; items: Repere[] }>({ reperes: [], items: [] });
  const [dim, setDim] = useState({ page: 0, vue: 0, y: 0 });
  const [bulle, setBulle] = useState<{ texte: string; top: number } | null>(null);
  const [tiroir, setTiroir] = useState(false);
  const rail = useRef<HTMLDivElement>(null);

  // Mesures : au changement d'écran, au défilement, au redimensionnement et quand le contenu change (carte dépliée, données)
  useEffect(() => {
    let cadre = 0;
    const maj = () => {
      cancelAnimationFrame(cadre);
      cadre = requestAnimationFrame(() => {
        setDim({ page: document.documentElement.scrollHeight, vue: window.innerHeight, y: window.scrollY });
        setM(mesurer());
      });
    };
    // Au défilement, seule la position du curseur change, et seulement si le rail est affiché
    const surDefilement = () => { if (document.body.classList.contains("avec-rail")) setDim((d) => ({ ...d, y: window.scrollY })); };
    maj();
    const ro = new ResizeObserver(maj);
    const main = document.querySelector("main");
    if (main) ro.observe(main);
    window.addEventListener("scroll", surDefilement, { passive: true });
    window.addEventListener("resize", maj);
    return () => { cancelAnimationFrame(cadre); ro.disconnect(); window.removeEventListener("scroll", surDefilement); window.removeEventListener("resize", maj); };
  }, [route]);
  useEffect(() => setTiroir(false), [route]);

  const visible = dim.page >= SEUIL_PAGE_LONGUE * dim.vue;
  // Bande réservée au rail : le contenu se décale quand il est affiché
  useEffect(() => { document.body.classList.toggle("avec-rail", visible); }, [visible]);
  useEffect(() => () => document.body.classList.remove("avec-rail"), []);
  if (!visible) return null;

  const fractionDe = (clientY: number) => {
    const r = rail.current!.getBoundingClientRect();
    return { f: (clientY - r.top) / Math.max(1, r.height), top: Math.max(r.top, Math.min(r.bottom, clientY)) };
  };
  const suivre = (ev: PointerEvent) => {
    const { f, top } = fractionDe(ev.clientY);
    const y = defilementPour(f, dim.page, dim.vue);
    window.scrollTo(0, y);
    const s = sectionA(m.items.length ? m.items : m.reperes, y);
    setBulle(s ? { texte: s.nom, top } : null);
  };
  const debut = (ev: PointerEvent) => {
    (ev.currentTarget as HTMLElement).setPointerCapture?.(ev.pointerId);
    suivre(ev);
  };
  const fin = () => setBulle(null);

  const curseurHaut = (dim.y / Math.max(1, dim.page - dim.vue)) * 100;
  const curseurTaille = Math.max(6, (dim.vue / dim.page) * 100);
  return (
    <>
      <div class={`rail ${bulle ? "actif" : ""}`} aria-hidden="true">
        {m.reperes.length > 1 && (
          <button class="rail-menu" tabIndex={-1} onClick={() => setTiroir(true)}>☰</button>
        )}
        <div class="rail-zone" ref={rail} onPointerDown={debut} onPointerMove={(ev) => bulle && suivre(ev)}
          onPointerUp={fin} onPointerCancel={fin}>
          <div class="rail-trait" />
          {m.reperes.map((r) => <span class="rail-repere" style={{ top: `${placeRepere(r.haut, dim.page, dim.vue) * 100}%` }} />)}
          <span class="rail-curseur" style={{ top: `${Math.min(100 - curseurTaille, curseurHaut * (1 - curseurTaille / 100))}%`, height: `${curseurTaille}%` }} />
        </div>
      </div>
      {bulle && <div class="rail-bulle" style={{ top: `${bulle.top}px` }}>{bulle.texte}</div>}
      {m.reperes.length > 1 && (
        <button class="rail-menu-a11y" onClick={() => setTiroir(true)}>Sections de la page</button>
      )}
      {tiroir && (
        <div class="tiroir-fond" onClick={() => setTiroir(false)}>
          <nav class="tiroir" aria-label="Sections de la page" onClick={(e) => e.stopPropagation()}>
            <div class="tiroir-tete"><b>Sur cette page</b><button class="link" onClick={() => setTiroir(false)} aria-label="Fermer">✕</button></div>
            {m.reperes.map((r) => {
              const ici = sectionA(m.reperes, dim.y) === r;
              return (
                <button class={`tiroir-ligne ${ici ? "on" : ""}`} onClick={() => { setTiroir(false); allerA(r); }}>{r.nom}</button>
              );
            })}
          </nav>
        </div>
      )}
    </>
  );
}
