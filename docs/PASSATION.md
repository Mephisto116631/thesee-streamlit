# Thésée — passation : continuer sans Claude

Page écrite le 16/12/2026, le dernier jour de l'abonnement Claude du propriétaire. Elle dit ce qui continue tout seul, ce que tu
peux faire toi-même sans aide, ce qui est prévu au calendrier, ce qui n'est pas fait, et comment un autre assistant de code ou un
développeur peut reprendre le projet. Pour ce qui peut casser et comment le réparer, voir [`ENTRETIEN.md`](ENTRETIEN.md).

---

## 1. Ce qui tourne tout seul

| Quoi | Quand | Lancé par | Si ça s'arrête |
|---|---|---|---|
| **Calcul quotidien** (`sync.yml` : cours, portefeuille, risque, US et Europe) | Jours de semaine, 3 passages à 10 h, 13 h et 16 h 30 heure de New York (16 h, 19 h et 22 h 30 à Paris la plupart de l'année) | Supabase (tâche `pg_cron` → fonction `calcul-programme` → jeton `GH_DISPATCH_TOKEN`) | L'appli affiche « entretien à prévoir » (jeton expiré) ou « en panne » |
| **Passage de secours** du calcul quotidien | Jours de semaine, 21 h 30 UTC (22 h 30 à Paris en hiver) | GitHub (tâche planifiée) | Idem |
| **Réactivation des tâches planifiées** (`keepalive`) | À chaque passage du calcul quotidien | `sync.yml` | Voir ENTRETIEN § 2 |
| **Comptes SEC** (valorisation, poids des secteurs) et **modèles de rendement** | Une fois par semaine, au premier passage après 6 jours | Le calcul quotidien | Passage « partiel » |
| **Laboratoire** (re-tests mensuels : la volatilité prévue n'est publiée que si son dernier test est probant) | Le 2 de chaque mois | GitHub | « En panne » après 35 jours |
| **Présentations des entreprises** | Le 3 de chaque mois | GitHub | « En panne » après 35 jours |
| **Univers européen** (révision de la liste des titres) | 4 janvier, avril, juillet, octobre | GitHub : **ouvre une PR à fusionner** (§ 2) | « En panne » après 100 jours |
| **Appli** (APK et version web) | À chaque changement de l'appli sur `main` | GitHub | L'appli installée continue de marcher |
| **Surveillance** des workflows | À l'ouverture de l'appli, au plus toutes les 6 heures | L'appli elle-même | — |

Rien de tout cela ne dépend de Claude. Tout tourne sur GitHub Actions (gratuit pour un dépôt public) et Supabase.

---

## 2. Ce que tu peux faire toi-même, sans aide

1. **Fusionner une PR** : GitHub › Pull requests › la PR › « Merge pull request ». Aucune PR ouverte après la #133.
2. **Noter la date d'expiration du jeton** (à faire une fois, maintenant) : GitHub › photo du profil › Settings › Developer
   settings › Personal access tokens › Fine-grained tokens. Le jeton de Thésée y figure avec sa date d'expiration.
   **Date d'expiration de `GH_DISPATCH_TOKEN` : vers le 17/11/2027** (jeton créé pour un an, d'après le propriétaire ; premiers
   lancements par jeton le 17/11/2026, jour de création de la fonction « Relancer le calcul »). La date exacte est sur la page de
   GitHub ci-dessus. Début novembre 2027 : remplace-le (ENTRETIEN § 2, « Jeton `GH_DISPATCH_TOKEN` expiré », 5 minutes).
3. **Révision trimestrielle de l'univers européen** (prochaine : 4 janvier 2027) : le workflow ouvre une PR « Univers zone euro :
   révision AAAA-MM ». Ouvre `data/zone_euro_rapport.md` dans la PR : il liste les titres entrés et sortis. Quelques entrées et
   sorties : fusionne. Des dizaines, ou une liste vide : ne fusionne pas, la source a sans doute changé ; laisse la PR ouverte.
4. **Réactiver un workflow suspendu** : GitHub › Actions › le workflow › « Enable workflow ».
5. **Remplacer la clé Alpha Vantage** : GitHub › Settings › Secrets and variables › Actions › `ALPHA_VANTAGE_KEY`.
6. **Passer tes ordres** : plan d'achat de l'appli, puis Trade Republic (pas d'API : voir [`ETUDE_ORDRES.md`](ETUDE_ORDRES.md)).

Si l'appli affiche un problème que tu ne sais pas réparer, copie la phrase qu'elle donne : elle est faite pour un assistant de code
ou un développeur.

---

## 3. Calendrier

| Date | Ce qui se passe |
|---|---|
| Semaine du 21/12/2026 | Chargement hebdomadaire des comptes SEC (le premier poids des secteurs dans le S&P 500, colonne V21, a été écrit le 16/12 par un passage lancé à la main : 99 % des membres couverts) |
| 31/12/2026 | Fin des données d'apprentissage : tout ce qui vient après est réservé à la validation (METHODE § 4.76) |
| 01/01/2027 | Le laboratoire compte ses essais : 12 par an au plus (METHODE § 4.76) |
| 02/01/2027 | Premier re-test mensuel de l'année (laboratoire) |
| 04/01/2027 | Révision trimestrielle de l'univers européen : **PR à fusionner** (§ 2) |
| Début novembre 2027 | **Remplacer le jeton `GH_DISPATCH_TOKEN`** avant son expiration, vers le 17/11/2027 (§ 2). Sinon, seul le passage de secours du soir tourne, et l'appli le signale après 4 jours |
| Avril 2028 | Fin de vie annoncée de Node.js 24 : la publication de l'APK finira par avertir puis casser (ENTRETIEN § 1) |
| Février 2034 | Première conclusion du suivi réel de la volatilité prévue (METHODE § 4.82) |

---

## 4. Ce qui n'est pas fait, et pourquoi

| Point | État | Raison |
|---|---|---|
| **F6** : borne chiffrée du biais du survivant (titres disparus à −100 % ou au rendement de l'indice) | Non fait | La mention est affichée partout ; la borne demande un essai du laboratoire |
| **D7** : un fichier par essai pour le journal de méthode | Non fait | Il casserait les renvois « § N » de tout le dépôt ; `ETAT_ACTUEL.md` sert d'index |
| Découpage de `labo/experiences.py` (2 450 lignes) | Non fait | Il ne protège rien de plus : le laboratoire ne publie rien |
| **Dependabot** (mises à jour automatiques des actions) | Non activé | Il ajoute un flux de PR à fusionner (ENTRETIEN § 1) |
| **Passer les ordres depuis l'appli** | Étudié, non retenu | Trade Republic n'a pas d'API ; changer de courtier coûterait plus que ça ne rapporte à ton échelle ([`ETUDE_ORDRES.md`](ETUDE_ORDRES.md)) |
| **Conseil titre par titre contre un ETF S&P 500 dans un PEA** | Ta décision | Sur 2006-2026, l'ETF dans un PEA a fait au moins aussi bien (METHODE § 56, carte « Et un simple ETF ? » de l'appli) |

---

## 5. Reprendre le projet avec un autre assistant ou un développeur

### Ce qu'il faut lire, dans l'ordre

1. [`README.md`](../README.md) : architecture, mise en place, historique des versions.
2. [`ETAT_ACTUEL.md`](ETAT_ACTUEL.md) : ce qui est publié, sur quelle preuve, et l'index du journal.
3. [`ENTRETIEN.md`](ENTRETIEN.md) et cette page.
4. [`METHODE.md`](METHODE.md) (journal de la méthode, §§ 4.x pour les règles) et [`UX_2026-12.md`](UX_2026-12.md) (règles de
   l'appli, § N), au besoin.

### Règles du projet

- **La règle d'abord** : chaque changement de calcul est écrit dans `docs/METHODE.md` (§ 4.x), chaque changement de l'appli dans
  `docs/UX_2026-12.md` (§ N), **avant** le code, dans un commit à part.
- **Toujours une PR**, jamais de commit direct sur `main` ; messages de commit courts, en français.
- **Tests** avant de fusionner :
  - Python : `pip install -r requirements.txt -c requirements-lock.txt`, puis `pytest`, `ruff check .`, `pyright` ;
  - appli : `cd mobile && npm ci && npx vitest run && npx tsc --noEmit`.
- **`thesee/` n'importe jamais `labo/`** (vérifié par ruff et par `tests/test_frontiere_labo.py`).
- **Chaque changement visible de l'appli** a son entrée dans `mobile/src/nouveautes.ts`.
- **Base de données** : toute modification s'ajoute à la fin de `supabase_schema.sql` (prochaine : V27), puis s'applique dans
  Supabase › SQL Editor.
- **Laboratoire** : 12 essais par an au plus, protocole écrit avant le code (METHODE § 4.76) ; un essai qui ne prouve rien ne
  change rien à l'appli.
- **Aucun secret dans le dépôt** : le dépôt, la version web et l'APK sont publics.

### Accès et secrets (noms seulement)

| Où | Secrets |
|---|---|
| GitHub › Settings › Secrets › Actions | `SUPABASE_URL`, `SUPABASE_KEY` (clé service_role), `SUPABASE_ANON_KEY`, `ALPHA_VANTAGE_KEY`, `FRED_API_KEY`, `SEC_USER_AGENT`, `ANDROID_KEYSTORE_BASE`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` |
| Supabase › projet « Thésee » › Edge Functions › Secrets | `GH_DISPATCH_TOKEN` (jeton GitHub, expire) ; `RELANCE_EMAILS` n'est plus lu (16/12/2026) |
| Supabase › Vault | `jeton_calcul_programme` (créé par la migration V16, rien à copier) |

**La clé de signature de l'APK** (`ANDROID_KEYSTORE_*`) ne peut pas être relue depuis GitHub. Si tu en as une copie, garde-la hors
de GitHub : sans elle, une nouvelle version de l'appli ne pourrait plus s'installer par-dessus l'ancienne.

### Message de reprise, à copier

> Je reprends le projet Thésée (dépôt `Mephisto116631/thesee-streamlit`). Lis d'abord README.md, docs/ETAT_ACTUEL.md,
> docs/ENTRETIEN.md et docs/PASSATION.md, et respecte les règles du projet décrites dans docs/PASSATION.md § 5 (règle écrite avant
> le code, une PR par changement, tests Python et appli, entrée dans les Nouveautés). Puis : [ce que tu veux faire, ou la phrase
> donnée par la surveillance de l'appli].
