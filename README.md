# Thésée — Terminal quantamental

> **Avertissement.** Thésée est un projet personnel, publié en code ouvert. Ce n'est **ni un conseil en investissement
> personnalisé, ni une recommandation d'investissement** : l'outil ne connaît ni la situation, ni les objectifs, ni la tolérance au
> risque de qui le lit, et son auteur n'est pas conseiller en investissements financiers (CIF). Le « portefeuille conseillé » est le
> résultat d'une méthode décrite et testée dans [`docs/METHODE.md`](docs/METHODE.md), pas une invitation à acheter.
> - Les performances passées ne préjugent pas des performances futures. Les backtests portent sur un seul historique et sont
>   **flattés par le biais du survivant** : il manque au laboratoire une partie des sociétés faillies ou rachetées (§ 19.1).
> - Sur 2006-2026, **un simple ETF S&P 500 dans un PEA a fait au moins aussi bien** que le portefeuille conseillé tenu sur un
>   compte-titres, impôts et frais comptés (§ 56).
> - Les données viennent de sources gratuites, dont Yahoo Finance (non officielle) : elles peuvent être fausses ou incomplètes.
> - Investir en actions expose à une perte en capital. Toute décision reste celle de la personne qui la prend.

```
GitHub Actions (cron)  ──écrit──▶  Supabase  ◀──lit──  Appli Android (APK) / PWA
  calculs : prix, comptes SEC,        tables prêtes        lecture seule,
  Z-Score, modèles IA, portefeuille   à afficher           aucun calcul lourd
```

L'ancienne app Streamlit a été retirée (revue de novembre 2026, [`docs/REVUE_2026-11.md`](docs/REVUE_2026-11.md) § 10).
Elle reste dans l'historique git : `git checkout b4ce74f -- app.py pages theme.py _st_shim.py .streamlit`.

| Dossier / fichier | Rôle |
|---|---|
| `thesee/` | **Production** : tout ce que le cron et les présentations exécutent ; n'importe jamais `labo/` (ruff et un test le vérifient) |
| `labo/` | **Laboratoire** : examens et essais, lancés par `python -m labo.experiences` ; importe la production pour tester le même code |
| `thesee/cron_sync.py` | Point d'entrée du cron (`python -m thesee.cron_sync`) : synchro incrémentale, modèles, publication |
| `thesee/data_pipeline.py`, `fred.py`, `universe.py` | Collecte : Yahoo depuis 2005, Alpha Vantage, FRED (spreads de crédit, taux sans risque du jour) |
| `thesee/publish.py` | Tables pour l'appli : `titres_snapshot`, `sector_medians`, `model_runs`, `market_overview`, `portefeuille_recommande`, `suivi_volatilite` |
| `thesee/portefeuille.py` | Portefeuille conseillé : Markowitz sur tout le S&P 500, covariance factorielle, même optimiseur que l'appli |
| `docs/METHODE.md` | **Journal de la méthode** : chaque choix, ses hypothèses, ses tests et leurs résultats |
| `docs/ETAT_ACTUEL.md` | **État actuel** : ce qui est publié et sur quelle preuve, règles du laboratoire, essais en attente, limites, index du journal |
| `docs/REVUE_2026-11.md` | **Revue de code de novembre 2026** : points relevés, corrections, ce qui reste à décider |
| `docs/REVUE_2026-12.md` | **Revue de décembre 2026** : méthode, code et spécificités de la finance (constats, suites proposées et suite donnée) |
| `docs/ENTRETIEN.md` | **Entretien** : ce qui peut casser sans qu'on touche à rien (actions GitHub, Yahoo, Alpha Vantage…), comment le voir, et quoi demander pour réparer |
| `docs/PASSATION.md` | **Passation** : ce qui tourne seul, ce que le propriétaire fait lui-même, calendrier, ce qui n'est pas fait, comment reprendre le projet avec un autre assistant ou un développeur |
| `docs/ETUDE_ORDRES.md` | **Étude : passer les ordres depuis l'appli** : API des courtiers (Trade Republic, Saxo, IBKR, Trading 212…), PEA, coût à ton échelle, sécurité, cadre légal, recommandation |
| `requirements-lock.txt` | Versions figées de toutes les dépendances Python (contrainte des workflows) |
| `thesee/modele_risque.py` | **IA de volatilité à 6 mois** (seul modèle probant), bilan en conditions réelles |
| `thesee/har.py` | Modèle HAR (et HAR-X), préparation et nettoyage des données : code de production, réimporté par le laboratoire |
| `thesee/journal.py` | Journal du cron par le module `logging` : même texte qu'avant, niveau par message, réglable par `THESEE_JOURNAL` |
| `thesee/modele_horizon.py`, `modele_cnn.py` | Modèles de rendement 1 mois / 6 mois / 1 an (en test, non probants) |
| `thesee/fondamentaux_sec.py` | Comptes officiels SEC (EDGAR) : facteurs du laboratoire et valorisation de l'appli (PER, ROE…) |
| `labo/experiences.py`, `examen_risque.py`, `backtest_risque.py`, `modele_regime.py` | **Laboratoire** : essais de variantes, jugés avec un seuil corrigé du nombre d'essais |
| `data/sp500_historique.csv` | Composition historique du S&P 500 (pas de biais du survivant) |
| `ranges.json` | **Fourchettes d'interprétation** (RSI, ROE, Z-Score…), partagées par le cron et l'appli |
| `supabase_schema.sql` | Schéma complet + sécurité RLS (lecture seule pour la clé publique) |
| `mobile/` | Appli mobile (Preact + Capacitor) → APK Android et PWA |

## Mise en route (une seule fois)

1. **Supabase** → SQL Editor → exécuter `supabase_schema.sql` (idempotent).
2. **GitHub → Settings → Secrets and variables → Actions** :
   - `SUPABASE_URL`, `ALPHA_VANTAGE_KEY`, `FRED_API_KEY` (déjà présents)
   - `SUPABASE_KEY` = clé **service_role** (Supabase → Settings → API). Depuis RLS, la clé anon ne peut plus écrire.
   - `SUPABASE_ANON_KEY` = clé **anon** (embarquée dans l'appli, lecture seule)
   - `SEC_USER_AGENT` = « Nom adresse@exemple.com » : la SEC (Securities and Exchange Commission) exige un contact ;
     n'est envoyé qu'aux serveurs sec.gov
   - Signature de l'APK (recommandé, sinon chaque mise à jour oblige à désinstaller l'appli) :
     ```bash
     keytool -genkeypair -keystore thesee.jks -alias thesee -keyalg RSA -keysize 2048 -validity 10000
     base64 -w0 thesee.jks   # -> secret ANDROID_KEYSTORE_BASE64
     ```
     + `ANDROID_KEYSTORE_PASSWORD` et `ANDROID_KEY_ALIAS` (= `thesee`). Garder `thesee.jks` en lieu sûr.
3. **Actions** → « Sync Thésée — Supabase » → *Enable workflow* (si désactivé) puis *Run workflow*.
4. **Settings → Pages** → Source : *GitHub Actions* (pour la version ordinateur).
5. **Actions** → « Appli mobile — APK + PWA » → *Run workflow*.

## Installer l'appli

- **Android** : onglet *Releases* du dépôt → dernière « Thésée Android » → `thesee.apk` → ouvrir → autoriser l'installation.
- **Ordinateur** : `https://<utilisateur>.github.io/thesee-streamlit/` (installable comme application depuis Chrome/Edge).

## Développer l'appli en local

```bash
cd mobile
cp .env.example .env.local   # renseigner URL + clé anon
npm install
npm run dev     # http://localhost:5173
npm test
```

## Fréquence de mise à jour

| Quoi | Quand | Workflow |
|---|---|---|
| Cours, indicateurs, portefeuille, volatilité IA | 3 fois par jour ouvré : 10 h, 13 h et 16 h 30 à New York (lancés par Supabase), plus un passage de secours GitHub | `sync.yml` |
| Comptes officiels SEC (PER, ROE…) | 1 fois par semaine (option « Recharger les comptes SEC » au lancement manuel) | `sync.yml` |
| Prévision IA enregistrée pour le suivi réel | 1 fois par semaine | `sync.yml` |
| Re-test de l'IA de volatilité et de l'hybride IA + HAR | le 2 de chaque mois, et sur chaque PR qui touche aux modèles | `experiences.yml` |
| Révision du portefeuille conseillé (univers figé) | 1er passage de janvier et de juillet ; l'appli suit le rythme choisi (6 ou 12 mois) | `sync.yml` |
| Tests | à chaque PR | `tests.yml`, `mobile.yml` |

Un job *keepalive* empêche GitHub de désactiver les workflows planifiés après 60 jours sans commit.

## Ne montrer que du fiable

Le détail de chaque choix (hypothèses, tests, résultats chiffrés, ce qui a été écarté) est tenu dans
[`docs/METHODE.md`](docs/METHODE.md).

Règle de l'appli : un chiffre ne sert à décider que s'il est **prouvé**, sinon il est présenté comme une **hypothèse**.

- **Volatilité prévue par l'IA (6 mois)** : seul modèle probant (testé sur 2013-2026, sur des années jamais vues ;
  force de la preuve ≈ 240 % du seuil). Sa preuve est entretenue :
  - re-test mensuel au laboratoire ; `publish.py` ne publie la prévision que si le **dernier** test est probant,
    sinon l'appli revient d'elle-même à la volatilité des 3 dernières années ;
  - suivi en conditions réelles : chaque semaine, la prévision de chaque titre est enregistrée (`suivi_volatilite`),
    puis comparée 6 mois plus tard au risque réellement observé (premier bilan : mai 2027).
- **Rentabilité attendue** : hypothèse de long terme (CAPM, Capital Asset Pricing Model : taux sans risque +
  bêta × prime de risque), réglable dans les Paramètres. Aucun modèle de rendement n'a passé le test.
- **Force de la preuve** : t / seuil, en % (100 % = probant). Le seuil suit la loi de Student et est relevé
  pour chaque essai fait (correction de Bonferroni), afin que le hasard ne passe pas.
- **Valorisation SEC** : des faits publiés (comptes annuels), pas des prévisions. Une valeur hors bornes
  plausibles, ou impossible à calculer de façon sûre (plusieurs catégories d'actions), est affichée « n.d. »
  plutôt que fausse. Au laboratoire, ces ratios n'ont pas prédit la performance : ils servent à comprendre un titre.

## Connexion avec Google (comme Sysiphe)

Onglet Positions › « Continuer avec Google ». À configurer une fois :

1. **Google Cloud Console** › API et services › Identifiants : dans le client OAuth « Application Web » (celui de
   Sysiphe convient), ajouter l'URI de redirection autorisée
   `https://ommkiaoqnavcxvxsoiwg.supabase.co/auth/v1/callback`.
2. **Supabase** (projet Thésée) › Authentication › Sign In / Providers › **Google** : activer, coller l'ID client et le
   code secret de ce client OAuth.
3. **Supabase** › Authentication › URL Configuration › **Redirect URLs** : ajouter
   `com.thesee.app://login-callback` (APK) et `https://mephisto116631.github.io/thesee-streamlit/` (ordinateur).

L'APK déclare le lien `com.thesee.app://login-callback` (ajouté à `AndroidManifest.xml` par `mobile.yml`).

## Relancer le calcul depuis l'appli

Le bouton « Relancer le calcul » (Analyse › Modèles IA, Paramètres) appelle la fonction Supabase
`relancer-calcul` (`supabase/functions/relancer-calcul/`), qui déclenche le workflow
`sync.yml`. Le jeton GitHub reste dans Supabase, jamais dans l'APK :

1. GitHub → Settings → Developer settings → Fine-grained tokens → *Generate new token* :
   accès au seul dépôt `thesee-streamlit`, permission **Actions : Read and write**.
2. Supabase → projet Thésée → Edge Functions → Secrets : ajouter `GH_DISPATCH_TOKEN` = ce jeton.
3. **Obligatoire** : secret `RELANCE_EMAILS` = votre adresse (seuls ces comptes peuvent relancer ; sans ce secret, la relance
   est refusée à tous, car l'inscription est ouverte à tout compte Google).

Garde-fous : il faut être connecté (onglet Positions) ; refus si un calcul tourne déjà ou a démarré il y a moins de 10 minutes.

### Calculs automatiques à l'heure

Une tâche planifiée Supabase (`pg_cron`, `supabase_schema.sql` V16) appelle la fonction `calcul-programme`
(`supabase/functions/calcul-programme/`), qui lance `sync.yml` avec le même `GH_DISPATCH_TOKEN`. Mise en place, dans cet ordre :

1. Déployer la fonction `calcul-programme` **sans vérification JWT** : elle vérifie elle-même un secret aléatoire,
   créé et gardé dans Supabase Vault (rien à copier).
2. Supabase → SQL Editor : exécuter la section V16 de `supabase_schema.sql`.

Quand `GH_DISPATCH_TOKEN` expire, le bouton et les 3 passages s'arrêtent ; le passage de secours GitHub continue.
Arrêter la tâche : `select cron.unschedule('calcul-programme');`

## Historique des versions

| PR | Apport |
|---|---|
| #133 | Nombre de lignes ramené à 100 € versés, avec les frais d'ordre de ton montant (UX § 57) ; titres de la poche risquée cliquables (§ 58) ; « Un ordre à la fois » pour recopier les ordres dans Trade Republic (§ 60) ; surveillance d'un jeton de lancement expiré et réactivation des quatre workflows planifiés (§ 59) ; vue `market_data_last` rapide (V26, un passage passe de 25 à 4 minutes) ; étude [`docs/ETUDE_ORDRES.md`](docs/ETUDE_ORDRES.md) ; passation [`docs/PASSATION.md`](docs/PASSATION.md) |
| (revue de décembre, code) | Code rangé en `thesee/` (production) et `labo/` (laboratoire), frontière vérifiée par ruff et un test ; marché du calcul et état du passage sans variable globale (`marches.sur_le_marche`, `passage.py`) ; Pyright sur la production en CI ; fixtures communes Python / appli pour l'impôt PMP, le risque vu d'euros et la projection. Aucun calcul ne change |
| (entretien) | L'appli surveille les workflows GitHub (Paramètres › Surveillance des calculs) et signale une panne ou un abandon annoncé dans les Nouveautés, avec la phrase à donner pour réparer (UX § 56) ; actions du workflow de l'appli passées sur Node.js 24 ; page [`docs/ENTRETIEN.md`](docs/ENTRETIEN.md) |
| (revue de décembre, véracité) | Inférence EWC partout, appliquée aussi au passé par décision du propriétaire (METHODE § 4.82) : aucune décision publiée ne change, le risque à 1 an devient non probant faute de recul, le suivi réel ne conclura qu'en février 2034 ; GARCH devient la meilleure référence moyenne sans écart significatif, le niveau reste HAR (§ 58) ; Alpha Vantage : donnée manquante inconnue, jamais 0 (§ 4.83) ; journal du cron par `logging` (`journal.py`) ; action tierce de publication de l'APK épinglée par empreinte de commit ; appli : biais du survivant rappelé sur chaque niveau de backtest, probabilité de gain avec une prime de 3 %, libellé de l'examen des références (UX §§ 52 à 55) |
| (revue de décembre, suite) | HAR sorti du laboratoire (`har.py`), frontière production / laboratoire vérifiée par un test ; tests sans réseau, couverture en CI ; bug de programme nommé dans les avertissements ; fixture commune des apports (Python / appli) ; résultats : bêtas de Blume et corrélation constante non adoptés, ils n'estiment pas mieux (METHODE §§ 4.81, 57) ; part historique gardée (§ 55), un ETF S&P 500 dans un PEA a fait au moins aussi bien que le conseil sur un compte-titres (§ 56) ; appli : règles du PEA rappelées, probabilité de gain après inflation (UX §§ 50, 51) ; page [`docs/ETAT_ACTUEL.md`](docs/ETAT_ACTUEL.md) |
| (revue de décembre) | Revue ([`docs/REVUE_2026-12.md`](docs/REVUE_2026-12.md)) et suites : « Relancer le calcul » fermé si `RELANCE_EMAILS` est vide ; cours aberrants écartés avant Markowitz (METHODE § 4.77) ; bêta sans jours d'indice comptés à 0 (§ 4.78) ; règles du laboratoire : budget de 12 essais par an, effet minimal, empreinte des données (§ 4.76) ; examens « sans part historique » et « méthode contre ETF » prêts à lancer (§§ 4.79, 4.80) ; appli : autre source de risque signalée, avertissement à l'accueil, carte « Et un simple ETF ? » (UX §§ 47 à 49) |
| (IA) | Prévision de volatilité : mêmes entrées en production qu'au laboratoire (rangs parmi les membres du jour, dernier jour de cours, ETF hors IA, METHODE § 4.20) ; audit mensuel des biais par secteur, taille, bêta, volatilité et année (§ 4.21) |
| (revue, suite) | Streamlit et ancien modèle « hausse demain » retirés (cron sans Streamlit, 33 dépendances de moins) ; taux sans risque du jour (FRED, METHODE § 2.1), suivi par défaut dans l'appli ; examens du laboratoire en registre ; `publier()` découpé en étapes |
| (revue) | Revue de code ([`docs/REVUE_2026-11.md`](docs/REVUE_2026-11.md)) : passage « partiel » signalé dans l'appli au lieu d'un faux « à jour » ; plus de suppression massive de titres sur panne ; versions Python figées et enregistrées avec chaque essai ; « Relancer le calcul » réservé aux comptes connectés ; parité de l'optimiseur vérifiée côté Python ; ruff en CI |
| #34 | « Hausse ou baisse ? » : part du risque venant des jours de baisse (portefeuille et titres) ; essai : elle ne se répète pas et ne prévoit pas le sens ; écran « Bien utiliser Thésée » |
| #32 | Suivi en conditions réelles du risque du mois (prévisions enregistrées chaque semaine, garde-fou) ; rappels de révision sur le téléphone (APK) ; glossaire dans l'appli (Analyse › Glossaire, et chaque bouton « ? ») |
| #31 | Interface : plus de glissement latéral ni de texte coupé (verdicts et filtres qui passent à la ligne, noms sur deux lignes, tableaux en fiches sur téléphone) |
| #30 | Modèle figé (ordre par l'IA, niveau par HAR) ; carte « Face aux chocs » : crises 2008, 2011, 2015-16, fin 2018, 2020, 2022 rejouées sur le portefeuille (pas une prévision) et risque du mois à venir (HAR + VIX), affiché seulement s'il reste confirmé au re-test mensuel |
| #28, #29 | Laboratoire : XGBoost sur le niveau, HAR × k, multi-horizon, HAR-X (VIX), HAR étendu : rien ne bat HAR à 6 mois de façon prouvable |
| #27 | Prévision hybride (ordre des titres par l'IA, niveau par HAR) ; portefeuille révisé tous les 6 ou 12 mois ; marge de sécurité du mode « Je limite le risque » ; projection à queues épaisses (Student) |
| #26 | Examen approfondi de l'IA de volatilité : EWMA, GARCH, HAR, calibration, crises depuis 2008, placebo, autre marché, backtest avec frais, PBO |
| #25 | Markowitz sur tout le S&P 500 (fin de la présélection par momentum, non prouvée) ; covariance en 20 facteurs ; même optimiseur serveur / appli ; gain de diversification dans la Fiche de calculs ; journal `docs/METHODE.md` |
| #24 | README à jour |
| #23 | Force de la preuve en % du seuil ; ratios SEC fiabilisés (bornes, « n.d. » plutôt qu'un chiffre faux) ; option « Recharger les comptes SEC » |
| #22 | Preuve continue de l'IA de volatilité (re-test mensuel, suivi réel, garde-fou) ; valorisation SEC dans l'appli ; tri PER |
| #21 | Algorithme 4 : CNN (réseau de neurones convolutif) sur la forme des courbes de cours, au laboratoire (non probant) |
| #20 | Algorithme 3 : ensemble XGBoost prudent + linéaire, au laboratoire (non probant) |
| #19 | Algorithmes 1 et 2 : IA de risque avec les comptes SEC, régime de marché depuis 1993 ; finition du vocabulaire et nettoyage (mode court terme et modèle 1 jour retirés) |
| #18 | Lisibilité : carte de synthèse, Markowitz unique et synchronisé, « Ajuster les titres », fiche de calculs avec définitions, cartes repliables, indices en % |
| #17 | Refonte en 4 onglets (Accueil, Portefeuille, Analyse, Positions) |
| #16 | Volatilité IA en option pour le portefeuille, mode « Je limite le risque », Monte-Carlo à la volatilité retenue |
| #15 | Backtest du portefeuille mensuel 2013-2026 avec la volatilité IA |
| #14 | Laboratoire : IA de risque (volatilité et perte maximale futures) |
| #13 | Laboratoire : fondamentaux SEC publiés à chaque date |
| #12 | Laboratoire : variantes testées à part (alpha de Jensen, alpha sectoriel), seuil corrigé du nombre d'essais |
| #11 | Contrôles anti-biais : sens des facteurs volatilité et taille |
| #10 | Verdict honnête (seuil de Student corrigé), facteurs long terme |
| #9 | Historique depuis 2005, composition historique du S&P 500, mise à jour intégrée de l'APK (comme Sisyphe) |
| #8 | Trade Republic (ordres prêts à copier, prix en euros), positions en ligne, Monte-Carlo, barre de progression |
