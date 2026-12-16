# Thésée — entretien : ce qui peut casser sans qu'on touche à rien

Page écrite le 12/12/2026 pour le propriétaire, qui ne fait pas l'entretien lui-même. Pour chaque point : ce qui casse, comment le voir,
et la phrase à donner à un assistant de code ou à un développeur (à quiconque reprend le projet) pour le réparer. Rien ici ne
demande d'agir aujourd'hui. Pour reprendre le projet sans Claude : [`PASSATION.md`](PASSATION.md).

**L'appli surveille elle-même les workflows** (Paramètres › « Surveillance des calculs », UX § 56). Au plus toutes les 6 heures, elle lit
GitHub. Si un calcul a échoué, ne tourne plus, ou si GitHub annonce un abandon, une carte « À surveiller » apparaît en tête des
**Nouveautés** (point orange sur l'onglet Analyse), avec **la phrase exacte à donner** à qui fait l'entretien. Il suffit de la copier.

---

## 1. Les actions GitHub (les briques des workflows)

Chaque workflow (`.github/workflows/*.yml`) utilise des « actions » écrites par d'autres : télécharger le code, installer Python,
publier l'APK… Il y a deux façons de les désigner.

| Façon | Exemple | Mise à jour | Risque |
|---|---|---|---|
| **Étiquette** | `actions/checkout@v5` | Automatique : l'auteur déplace `v5` vers chaque correctif | Si le compte de l'auteur est piraté, le code piégé tourne chez nous au passage suivant, avec nos secrets (incident réel : `tj-actions/changed-files`, mars 2025) |
| **Empreinte** | `softprops/action-gh-release@76df9a0…  # v3.0.6` | Aucune : le code est figé | Aucun piratage possible de ce côté ; en échange, l'action vieillit et finit par casser |

### Ce qui est en place (décision du 12/12/2026)

- **Les 8 actions maintenues par GitHub** (`actions/checkout`, `setup-python`, `setup-node`, `setup-java`, `upload-artifact`,
  `download-artifact`, `deploy-pages`, `upload-pages-artifact`) : **étiquettes**. Le risque est celui de GitHub lui-même, à qui le
  projet fait déjà confiance.
- **`softprops/action-gh-release`** (workflow de l'appli, `mobile.yml`, étape qui publie une version de l'APK) : **empreinte**. Elle
  est maintenue par une personne hors de GitHub, et c'est elle qui publie l'APK que l'appli télécharge par sa mise à jour intégrée :
  une version piégée pourrait installer un APK modifié sur le téléphone.

### Ce qui cassera, et quand

| Quoi | Quand (estimation) | Comment on le voit | Effet | Réparation |
|---|---|---|---|---|
| `softprops/action-gh-release`, figée | Quand GitHub retirera la version de Node.js qui la fait tourner (v3.0.6 tourne sur Node 24, dont la fin de vie est annoncée pour avril 2028) | D'abord un **avertissement** dans le workflow « Appli mobile », que l'appli affiche en « Entretien à prévoir » ; plus tard, **échec** de cette seule étape | Plus de nouvelle version de l'APK publiée. Le cron, le labo, la PWA et l'appli déjà installée continuent de marcher | Dire : « Mets à jour l'empreinte de softprops/action-gh-release vers sa dernière version (docs/ENTRETIEN.md § 1) ». Deux minutes |
| Une action de GitHub sur une **vieille étiquette majeure** (`@v4`, `@v5`…) | Quand GitHub arrête cette version majeure, en général 2 à 4 ans après la suivante (exemple : `upload-artifact@v3`, arrêtée le 30/01/2025) | Avertissement d'abandon (« Entretien à prévoir » dans l'appli), puis échec du workflow concerné (« En panne ») | Selon l'action : cron, labo, tests ou appli arrêtés jusqu'à la réparation | Dire : « Passe les actions GitHub à leur dernière version majeure (docs/ENTRETIEN.md § 1) » |

**À retenir** : les étiquettes ne suppriment pas l'entretien, elles en changent seulement le rythme. Dans les deux cas, il faut un jour
quelqu'un pour changer une ligne. La seule différence pour `softprops` est **une** occasion de casse de plus, vers 2028, limitée à la
publication de l'APK.

### Si l'on veut revenir en arrière

Remplacer, dans `.github/workflows/mobile.yml`, `softprops/action-gh-release@76df9a0d4636bcedaa4271df5a97749b18adabf5  # v3.0.6` par
`softprops/action-gh-release@v3`. La mise à jour redevient automatique, et le risque de piratage décrit plus haut revient.

### Pour ne plus avoir à y penser (non activé)

Dependabot (outil de GitHub) peut proposer lui-même chaque mise à jour d'action, avec une PR fusionnée automatiquement quand les tests
passent, après un délai de quelques jours qui laisse le temps de découvrir une version piégée. Il demande un réglage dans les
paramètres du dépôt (« Allow auto-merge ») et un fichier `.github/dependabot.yml`. Non activé à ce jour : il ajoute un flux de PR
automatiques.

---

### Historique

- **13/12/2026** : premier entretien, signalé par la surveillance dès sa mise en place. Quatre actions du workflow de l'appli visaient
  Node.js 20, abandonné par GitHub (elles tournaient encore, forcées sur Node.js 24) : `upload-artifact` v4 → v7, `download-artifact`
  v5 → v8, `deploy-pages` v4 → v5, `upload-pages-artifact` v3 → v5, `softprops/action-gh-release` v2.6.2 → v3.0.6 (épinglée). Aucune
  entrée utilisée ne change de sens (notes de version relues) ; le site ne contient aucun fichier caché, que la nouvelle version
  exclut. Les autres workflows n'avaient aucun avertissement.

## 2. Autres points d'entretien connus

| Quoi | Ce qui casse | Comment on le voit | Réparation |
|---|---|---|---|
| **Yahoo Finance** (source non officielle, bibliothèque `yfinance`) | Yahoo change son site ; les cours ne se téléchargent plus | Passage « partiel » ou « erreur » dans l'appli (date de mise à jour figée), messages `[PIPELINE]` dans le journal du cron | « Mets à jour yfinance (requirements.txt) et vérifie le cron » |
| **Alpha Vantage** (plan gratuit, 25 requêtes par jour) | Clé expirée ou offre modifiée | Avertissement « Clé Alpha Vantage absente » ou « premium » dans le journal du cron ; seuls les ratios des titres sans comptes SEC manquent | Nouvelle clé dans les secrets du dépôt (`ALPHA_VANTAGE_KEY`) |
| **Fonction « Relancer le calcul »** (Supabase) | **État au 16/12/2026** : la version déployée (n° 6, du 24/11/2026) est l'ancienne ; si le secret `RELANCE_EMAILS` est vide, **tout compte connecté** peut relancer le calcul. La base n'a qu'un compte, celui du propriétaire, mais l'inscription est ouverte à tout compte Google. La correction (revue de décembre, S1 : refus par défaut) est dans le dépôt, pas encore déployée ; une fois déployée, la relance est refusée à tous tant que `RELANCE_EMAILS` n'est pas renseigné | Message « Relance non configurée » dans l'appli (après déploiement) | Supabase › Edge Functions › Secrets : `RELANCE_EMAILS` = ton adresse ; puis redéployer `relancer-calcul` (README, ou « déploie la fonction relancer-calcul du dépôt avec le connecteur Supabase ») |
| **Tâches planifiées suspendues** | GitHub suspend les tâches planifiées d'un dépôt public sans aucune activité (commit) depuis 60 jours (cas réel : la synchro arrêtée le 23/09/2026). **Parade automatique** (UX § 59) : chaque passage du calcul quotidien réactive les quatre workflows planifiés (job `keepalive` de `sync.yml`). Ne reste exposé que le cas où le calcul quotidien lui-même ne tourne plus du tout (jeton expiré **et** passage de secours suspendu) | « En panne » dans l'appli (plus de passage réussi depuis le délai) ; avertissement « Réactivation de … impossible » dans le journal du calcul | Réactiver le workflow dans l'onglet Actions de GitHub (« Enable workflow ») : un clic, sans aide |
| **Jeton `GH_DISPATCH_TOKEN` expiré** (Supabase) | Le jeton GitHub qui permet à Supabase de lancer les 3 passages du jour et le bouton « Relancer le calcul » arrive à sa date d'expiration, choisie à sa création. Seul le passage de secours du soir continue | « Entretien à prévoir » dans l'appli : « seul le passage de secours du soir tourne… » (UX § 59) ; bouton « Relancer le calcul » refusé | Faisable sans aide, 5 minutes : GitHub › Settings › Developer settings › Fine-grained tokens › *Generate new token* (dépôt `thesee-streamlit` seul, permission **Actions : Read and write**, expiration la plus longue proposée), puis Supabase › projet Thésee › Edge Functions › Secrets › remplacer `GH_DISPATCH_TOKEN`. Noter la date d'expiration dans `docs/PASSATION.md` |
| **Versions Python figées** (`requirements*.txt`) | Une bibliothèque trop vieille finit par ne plus s'installer sur les machines de GitHub | Échec du workflow à l'étape d'installation | « Mets à jour les versions figées et relance les tests » |
| **Outils de vérification figés** (ruff, Pyright, dans `tests.yml`) | Une nouvelle version de pandas ou de numpy peut faire signaler à Pyright des lignes qui ne changent rien au calcul | Échec de l'étape « Vérification des types (Pyright) » du workflow Tests Python (une PR seulement : rien de publié n'est touché) | « Pyright signale des erreurs après la mise à jour : corrige les annotations sans changer le calcul » |
| **Migrations de la base** (`supabase_schema.sql`) | Une nouvelle version du code attend une colonne ou une vue qui n'a pas encore été créée dans Supabase. **État au 15/12/2026 : tout est appliqué.** V21 (colonne `poids_indice` : sans elle, un passage par semaine finissait « partiel », « Poids des secteurs non publiés ») et V26 (vue `market_data_last` rapide : sans elle, chaque passage réécrivait tous les cours, environ 25 minutes) ont été appliquées le 15/12/2026 avec le connecteur Supabase, à la demande du propriétaire. Vérifié sur la base : mêmes 799 titres et mêmes dates que l'ancienne vue, 1,2 s au lieu de 8,2 s (délai de Supabase : 8 s). Passage suivant : 3 min 36 s au lieu de 24 min. V21 vérifiée le 16/12/2026 par un passage avec rechargement des comptes SEC : poids des 11 secteurs écrits, sans avertissement | Passage « partiel » avec « migration … à appliquer », ou `[PIPELINE][WARN] Vue market_data_last indisponible` dans le journal du cron | Supabase › SQL Editor › coller et exécuter tout `supabase_schema.sql` (sans risque : chaque instruction peut être rejouée), ou « applique les migrations V21 et V26 avec le connecteur Supabase » |
