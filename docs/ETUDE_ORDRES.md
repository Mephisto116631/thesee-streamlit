# Thésée — étude : passer les ordres depuis l'appli

Étude écrite le 15/12/2026 à la demande du propriétaire : « étudier le fait de passer des ordres depuis l'application, à voir selon
les API ouvertes ». **Rien n'est codé.** Cette page dit ce qui existe, ce que cela coûterait et ce qui serait risqué. La décision
revient au propriétaire.

**Limite de l'étude.** Depuis l'environnement de travail, le réseau est filtré : les sites des courtiers n'ont pas pu être ouverts.
Les faits ci-dessous viennent des extraits de leurs pages officielles remontés par la recherche web, et de quelques comparateurs
français. Chaque fait renvoie à sa source (§ 8). Avant d'écrire la moindre ligne de code, il faudra relire ces pages en entier.

---

## 1. En bref

- **Trade Republic, le courtier utilisé aujourd'hui, n'a pas d'API publique.** Les bibliothèques qui existent passent par son API
  privée, avec ton numéro et ton code. À ne pas faire (§ 3.1).
- **Parmi les courtiers ouverts aux Français, un seul a une API d'ordres ouverte aux particuliers et compatible avec le PEA : Saxo**
  (OpenAPI). Interactive Brokers a un PEA et une API, mais son API demande un petit programme qui tourne sur un ordinateur et une
  reconnexion chaque jour. Ce n'est pas faisable depuis un téléphone (§ 3.3).
- **Avec ton montant (environ 100 € dans le PEA), changer de courtier pour avoir une API coûterait plus que ce que l'API fait
  gagner.** Chez Saxo, le barème publié est d'au moins 2 € par ordre, contre 1 € chez Trade Republic (§ 4). L'API ferait gagner
  quelques minutes de recopie, quelques fois par an.
- **Recommandation : garder le parcours actuel** (Thésée prépare les ordres, tu les recopies dans Trade Republic). On peut améliorer
  la recopie sans API (§ 6). Si un jour le capital et la fréquence des ordres changent d'échelle, la voie est un essai Saxo, d'abord
  en compte de démonstration, dans l'APK seulement, avec ta propre clé et une confirmation à chaque ordre (§ 7).

---

## 2. Ce que fait l'appli aujourd'hui

Dans le plan d'achat (carte « Passer les ordres ») :
- chaque ordre est préparé : titre, quantité (actions entières dans le PEA), **prix limite** = dernier cours + 0,3 % (`MARGE_LIMITE`,
  `mobile/src/strategy.ts`) ;
- « Copier l'ordre » ou « Copier tous les ordres » met le texte dans le presse-papiers (`mobile/src/courtier.ts`) ;
- « Ouvrir Trade Republic » lance l'appli du courtier sur Android, ou son site ailleurs ;
- un pas à pas explique où taper chaque champ, et à quelle heure passer l'ordre ;
- « J'ai passé ces ordres » enregistre les positions dans Thésée.

L'appli le dit déjà : « Trade Republic n'a pas d'API publique : Thésée prépare les ordres, tu les recopies ». Le calcul tourne sur
GitHub Actions et écrit dans Supabase. L'appli ne fait que lire. **Aucune clé de courtier n'existe nulle part dans le projet**, et
c'est voulu : le dépôt est public, la PWA est sur GitHub Pages, l'APK dans les Releases.

---

## 3. Ce qui existe, courtier par courtier (décembre 2026)

| Courtier | API d'ordres pour un particulier | PEA | Depuis un téléphone | Verdict |
|---|---|---|---|---|
| **Trade Republic** | Non (API privée seulement, non officielle) | Oui, depuis le 9/1/2025 | — | Non (§ 3.1) |
| **Saxo** | **Oui** : OpenAPI, usage personnel autorisé | **Oui**, PEA accessible par l'API | Oui (OAuth avec PKCE, prévu pour les applis natives) | Seule voie réaliste (§ 3.2) |
| **Interactive Brokers** | Oui, par un programme local | Oui | Non : programme Java local, reconnexion chaque jour | Non (§ 3.3) |
| **Trading 212** | Oui, en bêta | **Non** : comptes Invest et ISA seulement | Oui (clé + secret) | Non pour le PEA (§ 3.4) |
| **eToro** | En accès anticipé, pour des utilisateurs choisis | Non trouvé | — | Non (§ 3.5) |
| **Alpaca** | API pour entreprises (fintechs, prestataires agréés) | Non | — | Non (§ 3.5) |
| **Boursorama, Fortuneo, Bourse Direct, DEGIRO** | Aucune API publique d'ordres trouvée | Oui, sauf DEGIRO | — | Non |

### 3.1 Trade Republic

- **PEA** : lancé en France le 9 janvier 2025, avec la succursale française et l'IBAN français.
- **Pas d'API officielle.** Les projets qui existent (`pytr`, `trade-republic` sur PyPI…) se présentent eux-mêmes comme des
  bibliothèques pour l'**API privée** de Trade Republic, « non affiliées » à la banque. Ils se connectent avec **ton numéro de
  téléphone et ton code**.
- **Fragile par construction.** Le README de `pytr` prévient que Trade Republic peut invalider à tout moment les identifiants de
  connexion web que la bibliothèque recopie, et qu'alors la connexion « échoue pour tout le monde » jusqu'à une nouvelle version.
  Pour une appli que tu ne maintiens pas toi-même (voir [`ENTRETIEN.md`](ENTRETIEN.md)), c'est une panne garantie.
- **Conditions d'utilisation : non vérifiées.** Le site de Trade Republic n'a pas pu être ouvert. Aucune source lue ne dit qu'un
  compte a été bloqué. Mais donner son code à un programme qui imite l'appli officielle, c'est prendre ce risque pour ton argent.

**Verdict : non.** Ni dans l'appli, ni dans le calcul. Ton code Trade Republic ne doit jamais entrer dans Thésée.

### 3.2 Saxo (OpenAPI)

- **Usage personnel autorisé.** L'aide d'OpenAPI dit que les clients particuliers en direct de Saxo peuvent utiliser l'OpenAPI pour
  leur usage personnel.
- **PEA compatible.** Les comptes à fiscalité avantageuse, dont le PEA, sont accessibles par l'OpenAPI, avec les restrictions du
  compte : actions européennes éligibles, actions entières.
- **Ouverture** : chez Saxo, un compte-titres est demandé avant d'ouvrir un PEA.
- **Environnement de démonstration gratuit** (« SIM ») : on peut tout essayer sans argent réel.
- **Connexion** : pour une appli native, Saxo prescrit le flux OAuth « Authorization Code » avec **PKCE**. Ce flux est fait pour les
  applis publiques : aucune clé secrète n'est rangée dans l'appli. Tu te connectes sur la page de Saxo, et l'appli reçoit un jeton.
- **Durée des jetons** : le jeton d'accès vit environ 20 minutes. Le jeton de renouvellement change à chaque usage, et l'ancien
  devient invalide. Les exemples de la documentation lui donnent 40 à 60 minutes. En pratique : **une connexion à Saxo à chaque
  séance d'ordres**. Pour quelques ordres par trimestre, c'est acceptable.
- **CORS : non documenté.** Aucune page trouvée ne dit que l'API accepte des appels depuis un navigateur. La PWA (GitHub Pages) ne
  pourrait sans doute pas l'appeler. Dans l'APK, les appels passeraient par le client HTTP natif de Capacitor (`CapacitorHttp`),
  qui n'est pas soumis à cette règle.
- **Adresse de retour** : l'adresse de retour de la connexion est déclarée dans le portail développeur de Saxo (un port quelconque
  est accepté). Il faut vérifier qu'un schéma d'appli (`thesee://…`) ou un lien Android vérifié est accepté.

### 3.3 Interactive Brokers

- **PEA** : proposé aux résidents français. Les sources ne donnent pas la même date de lancement (2023 ou 2024). Pas de fractions
  d'actions dans le PEA.
- **API pour un particulier** : la connexion passe par le **Client Portal Gateway**, un petit programme Java qui tourne sur ta
  machine. Il faut se reconnecter **au moins une fois par jour** après minuit, et IBKR dit ne pas prendre en charge la connexion
  automatique. L'OAuth d'IBKR est réservé aux organisations, aux conseillers et aux développeurs tiers agréés.

**Verdict : non** pour une appli de téléphone.

### 3.4 Trading 212

- API publique **en bêta**, utilisable seulement sur les comptes **Invest** (compte-titres) et **ISA** (compte britannique). **Pas
  de PEA.**
- Connexion par **clé + secret** (une seule clé par compte), avec une restriction facultative par adresse IP.
- Ordres seulement dans la devise principale du compte. Les sources ne disent pas la même chose sur les types d'ordres en réel : au
  marché seulement, ou aussi à cours limité. À vérifier. La documentation prévient qu'un ordre au marché n'est pas « idempotent » :
  renvoyé après une coupure réseau, il peut être exécuté deux fois.

**Verdict : non** pour le PEA, qui est le cœur de ton portefeuille (fiscalité, METHODE § 56).

### 3.5 eToro, Alpaca, les banques et courtiers français

- **eToro** : API publique annoncée, toujours en accès anticipé « pour des utilisateurs choisis ». Les conditions la
  décrivent comme un produit bêta, et l'utilisateur répond seul des ordres passés par un outil.
- **Alpaca** : sa filiale européenne (régulée en Espagne, autorisée en France depuis juillet 2026) vend une **API aux entreprises**
  (fintechs, prestataires agréés), pas un compte de particulier avec PEA.
- **Boursorama, Fortuneo, Bourse Direct, DEGIRO** : aucune API publique d'ordres trouvée.

---

## 4. Ce que coûterait un changement de courtier, à ton échelle

Hypothèse : environ **100 € dans le PEA**, **10 lignes**, donc 10 ordres à l'achat (c'est ce qu'affiche l'appli, UX § 57).

| | Trade Republic (aujourd'hui) | Saxo (barème « Classic » relevé par les comparateurs) |
|---|---|---|
| Frais par ordre | 1 € | 0,08 % du montant, **minimum 2 €** |
| 10 ordres d'achat | 10 € (10 % du capital) | 20 € (20 % du capital) |
| Offre de lancement | — | 0 € sur 70 actions européennes, pour les nouveaux PEA, **jusqu'au 31/12/2026** (dans deux semaines) |
| API | non | oui |

Deux réserves :
- **Plafond légal du PEA** : depuis le 1er juillet 2020, les frais d'un ordre en ligne dans un PEA sont plafonnés à 0,5 % du
  montant. Les sources lues ne disent pas clairement comment ce plafond s'articule avec un minimum fixe sur de très petits ordres.
  Trade Republic (1 €) et plusieurs courtiers (Bourse Direct 0,99 €, EasyBourse 2 €) affichent bien un minimum. Il faudra lire la
  grille officielle de Saxo avant de comparer au centime.
- **Changer de courtier a ses propres coûts** : ouvrir un compte-titres puis un PEA chez Saxo, transférer le PEA (un transfert
  garde sa date d'ouverture, mais les frais de sortie de Trade Republic sont à vérifier), ou bien tenir deux PEA, ce qui est
  interdit (un seul PEA par personne).

**Conclusion chiffrée** : l'API ne change rien au rendement. Elle épargne la recopie. À 100 €, les frais pèsent déjà 10 % du
capital : doubler le coût par ordre pour gagner quelques minutes n'a pas de sens.

---

## 5. Sécurité et cadre légal, si on le faisait

### 5.1 Ce qui serait obligatoire dans le code

1. **Jamais de secret dans le dépôt, la PWA, l'APK, Supabase ou les secrets GitHub.** Avec PKCE, l'appli n'a pas de secret. Seuls
   les jetons de ta connexion existent, et ils restent **sur ton téléphone**, dans le stockage chiffré d'Android (Keystore), jamais
   dans `localStorage`.
2. **Ta propre clé d'appli Saxo**, enregistrée par toi sur le portail développeur de Saxo et saisie dans Paramètres. Aucune clé ne
   serait livrée avec Thésée : l'usage personnel est autorisé, pas une appli tierce utilisée par d'autres clients (§ 5.2).
3. **Jamais d'ordre automatique.** Le calcul sur GitHub Actions ne touche pas au courtier. L'appli propose, et **tu confirmes
   chaque ordre** sur un écran récapitulatif (titre, quantité, limite, total, frais). Il n'y a pas de bouton « tout envoyer » sans
   récapitulatif.
4. **Ordres à cours limité uniquement**, au prix limite déjà calculé (dernier cours + 0,3 %), valables la journée.
5. **Pas de double ordre** : avant de renvoyer un ordre après une erreur réseau, relire les ordres en cours chez le courtier.
6. **Plafond de sécurité** : refuser un ordre plus gros que le plan, ou dont le prix s'écarte du dernier cours connu.
7. **APK seulement** : la fonction serait masquée dans la PWA (CORS, § 3.2).
8. **Essai d'abord dans l'environnement de démonstration** de Saxo, avec des tests automatiques contre des réponses enregistrées.
9. **Entretien** : une ligne de plus dans [`ENTRETIEN.md`](ENTRETIEN.md) (changement de version de l'API, expiration de la clé
   d'appli), et la surveillance des calculs (UX § 56) ne suffit plus : une panne de l'API ne se voit qu'au moment de passer un
   ordre.

### 5.2 Cadre légal (pas un avis juridique)

- **Pour toi seul**, avec ton compte et ta clé, dans les conditions de Saxo : c'est l'usage personnel prévu par le courtier.
- **Pour d'autres personnes**, c'est autre chose. Une appli publique qui transmet les ordres de ses utilisateurs à leur courtier
  touche à la **réception et transmission d'ordres pour le compte de tiers**, un service d'investissement réservé aux prestataires
  agréés (Code monétaire et financier, art. L321-1). Les courtiers imposent aussi un contrat aux applis tierces. Cela s'ajoute à la
  question du conseil en investissement déjà notée dans la revue ([`REVUE_2026-12.md`](REVUE_2026-12.md) § 5).
- Le dépôt étant public, la fonction devrait être **désactivée par défaut**, et n'utiliser que la clé que chaque personne
  enregistre elle-même. Avant d'ouvrir l'appli à d'autres, il faudrait l'avis d'un professionnel.

---

## 6. Ce qu'on peut améliorer sans API

Ces pistes ne demandent ni changement de courtier, ni clé, ni risque nouveau :

1. **Un ordre à la fois** (**fait le 16/12/2026**, UX § 60) : un mode « je passe les ordres » qui montre un seul ordre en grand. Chaque champ (quantité, limite) se
   copie séparément, comme Trade Republic les demande. Puis « Fait », et on passe au suivant. À la fin, « J'ai passé ces ordres »
   est proposé tout seul.
2. **Chercher par code ISIN** : dans Trade Republic, la recherche par ISIN tombe directement sur la bonne action (pas d'erreur de
   catégorie ou de place de cotation). Il faudrait d'abord stocker l'ISIN de chaque titre : la base n'en a pas aujourd'hui.
3. **Rappel de tranche** : pour un achat en plusieurs fois, une notification le jour de la tranche suivante, avec les quantités
   recalculées aux prix du jour.

---

## 7. Recommandation

1. **Maintenant** : garder Trade Republic et le parcours manuel. L'amélioration 1 du § 6 est faite (16/12/2026) ; les deux autres
   restent possibles.
2. **Plus tard, si le capital grandit** (par exemple quand les frais d'achat passent sous 1 % du capital avec 2 € par ordre, soit
   à partir d'environ 2 000 € pour 10 lignes) **et** que tu veux un ordre en un geste : un essai Saxo, dans cet ordre :
   ouverture d'un compte de démonstration, clé d'appli personnelle, connexion PKCE dans l'APK, lecture des positions, puis un
   seul ordre limité confirmé à la main. Tout cela en démonstration, avant de toucher au réel.
3. **Jamais** : une bibliothèque non officielle de Trade Republic, des identifiants de courtier dans Supabase ou GitHub, ou un ordre
   passé par le calcul sans ta confirmation.

---

## 8. Sources

Consultées le 15/12/2026, par la recherche web (extraits des pages ; les pages elles-mêmes n'ont pas pu être ouvertes, voir en
tête).

**Trade Republic**
- Communiqué du 9/1/2025 (lancement en France, PEA) : https://assets.traderepublic.com/assets/files/250109_TradeRepublic_PressRelease_BirthdayAnnouncement_FR_FR.pdf
- Aide « Ouverture ou transfert de PEA » : https://support.traderepublic.com/fr-fr/3295-Ouverture-de-PEA
- `pytr` (API privée, non affilié, identifiants révocables) : https://github.com/pytr-org/pytr
- `trade-republic` sur PyPI (connexion par numéro et code) : https://pypi.org/project/trade-republic/

**Saxo**
- Usage personnel de l'OpenAPI : https://openapi.help.saxo/hc/en-us/articles/4416505486481-Can-I-use-OpenAPI-for-personal-use
- PEA et OpenAPI : https://openapi.help.saxo/hc/en-us/articles/38504666600605-Is-my-ISA-PEA-ASK-ISK-account-compatiable-with-OpenAPI
- Flux OAuth avec PKCE : https://www.developer.saxo/openapi/learn/oauth-authorization-code-grant-pkce
- Applis natives : https://www.developer.saxo/openapi/learn/native-applications
- Sécurité (durée des jetons) : https://www.developer.saxo/openapi/learn/security
- PEA Saxo (compte-titres préalable, offre 2026) : https://www.home.saxo/fr-fr/accounts/pea et https://www.home.saxo/fr-fr/accounts/pea/terms-and-conditions
- Barème PEA relevé par les comparateurs : https://pea.fr/courtiers/saxo/ et https://www.ideal-investisseur.fr/pea/saxo-2.html

**Interactive Brokers**
- Authentification de la Web API (FAQ) : https://www.interactivebrokers.com/docs/web-api/authentication/faq
- Client Portal Gateway (FAQ) : https://www.interactivebrokers.com/docs/web-api/web-api-v-1-0-documentation/client-portal-gateway/client-portal-gateway-faq
- OAuth 2.0 (réservé aux organisations) : https://www.interactivebrokers.com/docs/web-api/authentication/oauth-2/introduction
- PEA IBKR : https://www.ideal-investisseur.fr/pea/interactive-brokers-12.html

**Trading 212**
- Documentation de l'API : https://docs.trading212.com/api
- Clé d'API (aide) : https://helpcentre.trading212.com/hc/en-us/articles/14584770928157-Trading-212-API-key

**eToro, Alpaca**
- eToro, API : https://www.etoro.com/help/investing-and-trading/does-etoro-offer-an-api/ et https://api-portal.etoro.com/
- eToro, conditions des développeurs : https://www.etoro.com/wp-content/uploads/2026/03/Master_eToro_Builders_Economy_Terms_17-Feb-2026-clean_R.pdf
- Alpaca Europe, Broker API : https://docs.alpaca.markets/eu/docs/about-broker-api
- Alpaca, passeport européen (juillet 2026) : https://alpaca.markets/blog/alpaca-completes-eea-passporting-to-29-countries-expanding-access-to-regulated-investment-services-across-europe/

**PEA, frais**
- AMF, plafonnement des frais du PEA : https://www.amf-france.org/fr/actualites-publications/actualites/plafonnement-des-frais-pour-le-pea-que-faut-il-retenir
- Que Choisir, frais des PEA plafonnés : https://www.quechoisir.org/actualite-frais-des-pea-plafonnes-les-banques-joue-le-jeu-mais-se-sont-rattrapees-n89710/
