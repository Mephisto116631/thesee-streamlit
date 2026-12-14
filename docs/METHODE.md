# Thésée — journal de la méthode

Ce document trace **chaque choix de modélisation**, l'**hypothèse** qui le fonde, le **test** fait et son **verdict**.
Il complète l'historique des versions du [README](../README.md) : le README dit *ce qui a changé*, ce journal dit *pourquoi*.

Règle d'or : un chiffre ne sert à décider dans l'appli que s'il est **prouvé**. Sinon il est présenté comme une
**hypothèse**, ou il reste au laboratoire.

Noms de fichiers : depuis le 13/12/2026, le code de production est dans `thesee/` et le laboratoire dans `labo/`
(revue de décembre 2026, § D1). Un fichier cité sans dossier (`publish.py`, `experiences.py`…) est dans l'un des deux.

---

## 1. Comment on juge un modèle

| Notion | Définition |
|---|---|
| **IC** (Information Coefficient) | Corrélation de rang (Spearman), date par date, entre le classement prévu et le résultat réel. En %, de −100 à +100. |
| **t** (statistique de Student) | IC moyen / erreur-type, l'erreur-type tenant compte du chevauchement des périodes (variance de long terme EWC, § 4.82) : l'IC moyen se distingue-t-il du hasard ? |
| **Seuil** | Quantile de Student à 5 % bilatéral, **corrigé de Bonferroni** : divisé par le nombre d'essais déjà faits dans la même famille. Plus on essaie, plus le seuil monte. |
| **Force de la preuve** | t / seuil, en %. 100 % = probant (affiché ainsi dans l'appli depuis la PR #23). |
| **Probant** | IC > 3 %, au moins 8 périodes indépendantes (`MIN_PERIODES_SIGNAL`), et force de la preuve ≥ 100 %. |
| **Walk-forward** | 4 fenêtres de test successives ; le modèle n'est entraîné que sur le passé, avec un embargo de la durée de l'horizon. |
| **QLIKE** | Perte d'une prévision de volatilité : r/p − log(r/p) − 1 sur les variances (p prévue, r réalisée). 0 si parfaite ; robuste aux erreurs de mesure (Patton, 2011). |
| **Diebold-Mariano** | Test de l'écart de perte moyen entre deux prévisions, avec un écart-type de Newey-West (les prévisions à 6 mois se chevauchent). |
| **EWMA** | Moyenne mobile exponentielle des rendements² (λ = 0,94, méthode RiskMetrics des banques). |
| **GARCH(1,1)** | Variance de demain = ω + α·rendement² d'aujourd'hui + β·variance d'aujourd'hui : la volatilité vient par vagues, puis revient vers son niveau de long terme. |
| **HAR** | Régression de la variance future sur les variances du dernier jour, de la semaine, du mois et du trimestre (Corsi, 2009) ; réputée très dure à battre. |
| **PBO** | Probability of Backtest Overfitting (Bailey et López de Prado) : probabilité que la meilleure variante d'un backtest ne soit bonne que par chance. |
| **Biais du survivant** | **Partiellement** évité : à chaque date, seuls les membres du S&P 500 **de cette date** (`data/sp500_historique.csv`). Mais jusqu'au § 4.22, le laboratoire ne téléchargeait que les titres de l'univers **actuel** : 48 % des membres de 2008 seulement (§ 18). |

Familles d'essais (chacune a son propre seuil corrigé) : rendement, risque, portefeuille, régime de marché.

**Budget d'essais** (§ 4.76) : au plus 12 essais comptés par année civile, toutes familles confondues, à partir de 2027. Décompte 2027 :
0 sur 12. Un écart de rentabilité de moins de 0,6 point par an ne départage pas deux variantes sans test (§ 4.76, règle 2).
Tous les essais sont enregistrés dans la table Supabase `experiences` (onglet Analyse › Modèles IA › Laboratoire).

---

## 2. Hypothèses en vigueur

| Hypothèse | Valeur | Où la régler | Pourquoi |
|---|---|---|---|
| Taux sans risque | Taux des bons du Trésor US à 3 mois (FRED `DGS3MO`), lu à chaque passage ; 4,35 %/an s'il est indisponible (§ 2.1) | Paramètres (appli : « suivre le taux du marché » ou valeur fixe) ; `fred.taux_sans_risque()`, `portefeuille.RF` (repli) | Bons du Trésor US, base du CAPM ; une valeur figée devient fausse avec le temps |
| Prime de risque actions | 5 %/an | Paramètres ; `portefeuille.PRIME_RISQUE` | Moyenne historique de long terme (4 à 6 %) |
| Rendement attendu | 90 % CAPM + 10 % historique 3 ans | Paramètres (part d'historique) ; `POIDS_HISTORIQUE` | Aucun modèle ne prévoit le rendement (§ 3) : hypothèse de long terme, pas une prévision |
| Covariance | Ledoit-Wolf sur 3 ans de cours quotidiens | `JOURS_ESTIMATION` | Plus stable qu'1 an ; Ledoit-Wolf rétrécit vers une cible pour limiter l'erreur d'estimation |
| Forme de la covariance | 20 facteurs (composantes principales) + risque propre ; variance de chaque titre exacte | `N_FACTEURS` | 500 titres : 150 Ko au lieu de 3 Mo, calcul instantané sur le téléphone (§ 4.6) |
| Candidats du portefeuille | Tous les titres du S&P 500 avec 3 ans d'historique, hors Z-Score < 1,81 (sauf secteur financier, § 4.42) | `portefeuille.candidats()` | Pas de pari non prouvé (§ 4.6) |
| Contraintes | 20 % max par ligne, ≤ 12 lignes, ≥ 3 % par ligne | Paramètres ; `POIDS_MAX`, `N_MAX_LIGNES`, `POIDS_MIN` | Lisibilité et frais pour un petit capital |
| Optimiseur | FISTA (gradient projeté accéléré), 400 itérations, grille de 18 compromis λ | `optim.ts` et `portefeuille.py` (identiques) | Même résultat sur le serveur et le téléphone |
| Volatilité de chaque titre | 3 ans d'historique, ou prévision **hybride** sur 6 mois : ordre des titres par l'IA, niveau par HAR (si ses tests sont probants) | Portefeuille › « Risque mesuré avec » | Meilleure méthode en ordre et en niveau (§ 7) |
| Révision du portefeuille | Tous les 6 mois (janvier, juillet), ou tous les ans ; une liste de moins de 3 mois au changement de semestre est gardée (§ 4.51) | Paramètres | Suivre chaque mois coûtait ~180 ordres/an et 3 à 5 points de rendement (§ 6.6, § 7) |
| Marge « Je limite le risque » | On vise limite × m, m appris sur le passé (≈ 0,85 à 0,93) | Automatique (laboratoire, `model_runs.marge_risque`) | Le risque réel varie plus que prévu (§ 7) |
| Projection à l'horizon | Rendements composés, écarts selon une loi de Student à 5 degrés (échelle σ), fourchette de 90 % | Paramètres (confiance) | La loi normale sous-estimait les mauvaises années (§ 7) |
| Ratios SEC affichés | PER entre 2 et 1000, cours / valeur comptable entre 0,1 et 500 ; sinon « n.d. » | `fondamentaux_sec.PER_MIN…` | Plutôt « non disponible » qu'un chiffre faux (§ 4.5) |


### 2.1 Taux sans risque lu sur le marché (règle écrite le 24/11/2026, avant le code ; revue de code, docs/REVUE_2026-11.md)

**Constat.** Le taux sans risque était figé à 4,35 %/an à trois endroits (`portefeuille.RF`, `settings.ts`, `portfolio.ts`). Les taux
courts américains changent de plusieurs points en quelques années : une valeur figée devient fausse sans que rien ne le signale.

**Règle.**
1. **Source** : taux des bons du Trésor US à 3 mois, marché secondaire (FRED, série `DGS3MO`, en % par an), dernière valeur connue.
   C'est la mesure habituelle du « sans risque » du CAPM et de la prime de risque de long terme (5 %, mesurée au-dessus des bons).
2. **Lecture** : à chaque passage du cron (`fred.taux_sans_risque()`). Valeur retenue seulement si elle est plausible
   (entre −1 % et 20 %) et datée de moins de 15 jours ; sinon **4,35 %** (`portefeuille.RF`), et le passage est noté « partiel ».
3. **Usage serveur** : le portefeuille conseillé (CAPM, frontière, meilleur ratio de Sharpe) utilise le taux du jour. Le taux et sa
   date sont publiés avec le portefeuille (`univers_facteurs.taux_sans_risque`, `taux_sans_risque_date`).
4. **Usage appli** : par défaut, l'appli suit le taux publié (« suivre le taux du marché ») ; saisir une valeur dans les Paramètres
   la fige, comme avant. Sans taux publié (ancien serveur), 4,35 %.
5. **Ce qui ne change pas** : le laboratoire et les backtests gardent 4,35 % fixe, pour que les essais passés et futurs restent
   comparables entre eux (un essai ne doit pas changer de verdict parce que le taux du jour a bougé).

**Effet attendu.** Le rendement attendu CAPM de chaque titre bouge de 0,9 × Δtaux, le même pour tous : à compromis λ donné, les poids
optimaux ne changent pas (le décalage est le même pour tout portefeuille investi à 100 %). Seuls changent le rendement affiché, le
ratio de Sharpe et donc le point « meilleur ratio de Sharpe » retenu sur la frontière, ainsi que les projections.

---

## 3. Bilan des essais (laboratoire, novembre 2026)

| Essai | Horizon | IC | t / seuil | Verdict |
|---|---|---|---|---|
| Rendement relatif (référence) | 6 mois / 1 an | 3,7 % / 7,7 % | 1,72 / 3,14 ; 2,19 / 3,51 | non probant |
| Alpha de Jensen | 6 mois / 1 an | 3,7 % / 4,9 % | 1,70 / 3,14 ; 1,36 / 3,51 | non probant |
| Alpha sectoriel | 6 mois / 1 an | 4,8 % / 5,6 % | 2,74 / 3,14 ; 2,33 / 3,51 | non probant |
| Alpha sectoriel sans facteur taille | 6 mois / 1 an | 3,3 % / 4,3 % | 1,79 ; 1,55 | non probant |
| Cours + comptes SEC | 6 mois / 1 an | 3,5 % / 6,1 % | 1,92 ; 2,35 | non probant |
| Comptes SEC seuls (valeur, rentabilité…) | 6 mois / 1 an | 1,8 % / 1,4 % | 0,99 ; 0,56 | non probant |
| Ensemble XGBoost + linéaire | 6 mois / 1 an | 4,2 % / 7,1 % | 2,25 / 3,20 ; 2,84 / 3,59 | non probant |
| CNN sur la forme des courbes | 6 mois / 1 an | −0,4 % / 1,1 % | −0,27 ; 0,67 | non probant |
| Régime de marché (baisse > 10 % en 6 mois) | 6 mois | AUC 52,5 % (logistique), 51,3 % (XGBoost) | négatif | non probant |
| **IA de volatilité** | **6 mois** | **76,4 % (référence 72,0 %)** | **6,50 / 2,97** | **probant** |
| IA de volatilité | 1 an | 74,3 % (réf. 71,0 %) | 2,96 / 3,29 | non probant (proche) |
| IA de volatilité + comptes SEC | 6 mois | 76,4 % | 6,48 / 2,97 | probant, sans gain sur la version sans comptes |
| IA de perte maximale (avec ou sans comptes) | 6 mois / 1 an | 42,7 % (réf. 40,6 %) | 2,40 / 2,97 au mieux | non probant |
| Backtest portefeuille Hold, volatilité IA | mensuel 2013-2026 | volatilité réelle −1,6 pt | 7,16 / 2,52 | probant (moins risqué ; rendement un peu plus faible) |
| Base large (tout le S&P 500) contre 40 au momentum | mensuel 2013-2026 | écart de rendement mensuel ≈ 0 | 0,15 / 2,52 (Sharpe max) | équivalente : base large adoptée (§ 5) |

Pour l'IA de risque, l'IC compte comme gain **par rapport à la référence** (la volatilité des 3 derniers mois prévoit déjà
très bien la volatilité future) : seul ce gain est testé.

---

## 4. Journal des décisions

### 4.1 Le modèle « hausse demain » est retiré (PR #19)
- **Hypothèse de départ** : XGBoost peut prévoir la hausse à 1 jour.
- **Test** : précision comparée à la référence naïve.
- **Résultat** : aucun gain stable.
- **Décision** : retiré de l'appli (`cron_sync.MODELE_1J = False`). Le code est conservé.

### 4.2 Prévoir le rendement : 16 essais, aucun probant (PR #9 à #21)
- **Hypothèse** : avec 20 ans d'historique (depuis 2005), des facteurs de long terme, les comptes SEC et de meilleurs
  algorithmes (ensemble, CNN), on peut classer les titres du S&P 500 selon leur rendement futur.
- **Précautions** :
  - composition historique de l'indice ;
  - walk-forward avec embargo ;
  - réglage choisi sur le passé seulement ;
  - seuil corrigé du nombre d'essais.
- **Résultat** (§ 3) : les meilleurs IC (5 à 8 %) restent sous le seuil. Le signal apparent de l'alpha sectoriel venait
  en partie d'un pari sur les petites valeurs (PR #11-12).
- **Décision** : les scores de rendement restent au laboratoire, marqués « en test ». Ils ne servent à **aucune décision**
  dans l'appli. Le rendement attendu du portefeuille est une **hypothèse** CAPM (§ 2).

### 4.3 La volatilité, elle, se prévoit (PR #14 à #16)
- **Hypothèse** : le risque est plus prévisible que le rendement.
- **Test** : IC de la volatilité réalisée sur 6 mois, comparé à la volatilité des 3 derniers mois.
- **Résultat** :
  - IC 76,4 % contre 72,0 % ;
  - meilleure que la référence sur 91 % des dates et sur les 4 périodes 2013-2026 ;
  - force de la preuve ≈ 220 %.
- **Décision** : la volatilité IA est proposée en option pour construire le portefeuille.

### 4.4 La preuve doit tenir dans le temps (PR #22)
- **Hypothèse** : un modèle probant hier peut cesser de l'être.
- **Dispositif** :
  - **re-test mensuel automatique** (`experiences.yml`, le 2 du mois) ;
  - **garde-fou** dans `publish.py` : la prévision n'est publiée que si le dernier test est probant ;
  - **suivi en conditions réelles** : la prévision de chaque titre est enregistrée chaque semaine
    (table `suivi_volatilite`), puis comparée au risque réellement observé 6 mois plus tard. **Premier bilan prévu le 13/05/2027.**

### 4.5 Les ratios SEC sont des faits, pas des signaux (PR #13, #22, #23)
- **Constat** : au laboratoire, valeur, rentabilité, croissance des actifs, émissions d'actions et accruals n'ont pas
  prédit le rendement sur 2012-2026. Les titres « pas chers » ont même fait un peu moins bien.
- **Décision** : ces ratios sont affichés pour **comprendre** un titre (PER, ROE, endettement…), avec ce rappel.
- **Fiabilité** :
  - bornes de plausibilité ;
  - nombre d'actions déduit seulement du bénéfice par action publié. Le nombre en couverture ne compte souvent
    qu'une catégorie d'actions : Visa sortait à un PER de 8 au lieu de ~30.
  - Valeur douteuse → « n.d. ».

### 4.6 Markowitz sur tout le S&P 500 (PR #25)
- **Avant** : le portefeuille était optimisé parmi les **40 titres** au meilleur momentum 12-1 mois / volatilité.
- **Problèmes** :
  1. le momentum n'a pas été probant (IC « momentum seul » ≈ 0 dans les diagnostics des modèles horizon). C'était
     donc un pari non prouvé, contraire à la règle d'or ;
  2. ce groupe se ressemble : les titres qui ont le plus monté viennent des mêmes thèmes. La covariance ne pouvait
     diversifier qu'à l'intérieur, et la tech pesait 41 % du portefeuille conseillé (novembre 2026).
- **Choix de l'utilisateur** : tous les titres du S&P 500, **sans plafond par secteur**. La covariance diversifie seule.
- **Conséquence technique** :
  - **Forme factorielle** : la covariance de ~500 titres est publiée sous la forme Σ = B·Bᵀ + D (20 facteurs).
    La variance de chaque titre est exacte, les covariances sont approchées à quelques % près.
  - **Optimiseur** : SLSQP (scipy) est remplacé par le même FISTA que l'appli. La projection sur les contraintes
    se fait par Newton exact.
  - **Temps de calcul** : ~1 s pour une frontière de 500 titres sur le serveur, < 2 s sur le téléphone.
- **Compatibilité** : le nouveau format est publié dans une nouvelle colonne, `univers_facteurs` (migration V13).
  Les anciennes versions de l'appli, qui lisent `univers.cov`, trouvent `univers` vide et affichent la frontière
  calculée par le serveur. Elles n'ont pas d'« Ajuster les titres » tant que l'appli n'est pas mise à jour.
- **Hypothèse testée** : la base large ne fait pas nettement moins bien que l'ancienne base, en rendement mensuel
  apparié, sur 2013-2026, avec le même moteur.
- **Règle de décision** : adopter la base large (elle retire un pari non prouvé), **sauf** si elle est nettement moins
  bonne (force de la preuve ≥ 100 % dans le mauvais sens).
- **Résultat du backtest** : équivalente dans les 4 comparaisons ; la base large est adoptée (détail au § 5).

### 4.7 Affichage de la preuve en pourcentage (PR #23)
- **Demande de l'utilisateur** : un pourcentage est plus parlant qu'un t.
- **Décision** : « force de la preuve = t / seuil » en %, avec le t et le seuil en petit à côté.

---

### 4.8 Examen approfondi de l'IA de volatilité (PR #26)
- **Pourquoi** : l'IA de volatilité est le seul modèle probant et elle pilote le risque du portefeuille. Mais sa preuve avait des angles morts :
  - **référence facile** : la seule comparaison était la volatilité des 3 derniers mois ;
  - **ordre seulement** : le test portait sur l'ordre des titres, pas sur le niveau, alors que l'appli annonce « 15 % de risque » ;
  - **pas de 2008** : la crise n'était pas dans la période de test ;
  - **aucun placebo** ;
  - **backtest sans frais**.
- **Données** : historique depuis 1998, membres du S&P 500 à chaque date. La période de test (dernier tiers des dates, 4 fenêtres) couvre 2008.
  Limite connue : Yahoo n'a pas les titres disparus de la cote, donc un biais du survivant partiel subsiste.
- **Règles de décision, fixées AVANT les essais** :
  1. L'IA reste si elle bat la **meilleure** des trois références (EWMA, GARCH, HAR) en QLIKE, avec une force de preuve ≥ 100 % (Diebold-Mariano, seuil corrigé pour 3 comparaisons). Sinon, l'appli bascule sur cette référence, plus simple et explicable, avec le même garde-fou.
  2. Biais de niveau médian > 10 % → facteur de correction appris sur le passé seulement.
     « Je limite le risque » dépassé plus de 30 % des semestres → l'appli l'écrit en clair.
     Fourchette « mauvais cas 5 % » touchée beaucoup plus de 5 % du temps → projection à queues épaisses (loi de Student).
  3. Placebo : avec une cible mélangée, |IC| < 2 % ; avec une fuite volontaire, l'IC doit exploser (le test sait voir une fuite). Sinon, on arrête tout et on cherche la fuite.
  4. Crises, VIX, secteurs, tailles : on rapporte les résultats. Si l'IA est nettement moins bonne en crise, l'appli le dit.
  5. Sensibilité (gain positif avec les 4 réglages), autre marché (S&P MidCap 400, même signe), PBO < 50 % : en cas d'échec, c'est documenté et la décision revient à l'utilisateur.
- **Résultats** : § 6.

### 4.9 Après l'examen : hybride IA + HAR, révision semestrielle, marge de sécurité (PR #27)
- **Décisions de l'utilisateur** (§ 6.7) :
  - hybride : l'IA donne l'ordre des titres, HAR le niveau ;
  - révision du portefeuille 1 à 2 fois par an ;
  - marge de sécurité sur la limite « Je limite le risque ».
- **Hybride** : le rang prédit par l'IA est converti en niveau avec les quantiles des **niveaux HAR** du jour, au lieu des
  volatilités 3 mois. On garde ainsi l'ordre de l'IA, et le niveau suit HAR : retour vers la moyenne, prudence en crise.
- **Règles de décision, fixées AVANT les essais** :
  1. L'hybride est publié si, en walk-forward 2008-2026, (a) il n'est pas nettement moins bon que HAR en QLIKE (force de
     la preuve en faveur de HAR < 100 %), et (b) son IC bat la volatilité 3 mois avec une force ≥ 100 %. C'est le 4ᵉ
     essai de la famille « références » (seuil corrigé pour 4). En cas d'échec, on publie **HAR seul**.
  2. Révision par défaut tous les 6 mois, réglable sur 12 mois. Entre deux révisions, on ne touche au portefeuille que si
     une ligne dépasse le seuil de rééquilibrage. Le backtest avec frais compare les rythmes mensuel, semestriel et
     annuel : c'est un constat, pas une condition.
  3. Marge de sécurité m = 1 / quantile 70 % du rapport risque réel / risque prévu par semestre, apprise sur le passé
     seulement. La limite visée devient limite × m, et doit être respectée au moins 70 % des semestres au backtest ;
     sinon c'est documenté, et l'appli l'affiche.
  4. Placebo : 10 tirages de cible mélangée ; |moyenne des IC| < 2 %, sinon on arrête et on cherche une fuite.
  5. Fourchette à 1 an : si, avec les niveaux hybrides, le « mauvais cas 5 % » est touché plus de 7,5 % des fois, la
     projection passe à une loi de Student à 5 degrés de liberté.
  6. *(Ajoutée le 19/11/2026 à la demande de l'utilisateur, AVANT l'essai « examen_ia_contre_har »)*. L'IA ne reste dans
     l'hybride que si elle bat **HAR** sur l'ordre des titres : écart d'IC par date entre l'hybride et HAR, force de la
     preuve ≥ 100 % (seuil corrigé pour 5 essais de la famille « références »). Sinon, l'appli passe à **HAR seul**, plus
     simple et explicable, et l'IA retourne au laboratoire. Le backtest 2006-2026 (frais, révision semestrielle) avec
     l'hybride puis avec HAR seul est rapporté : risque réel, rendement net, limite tenue. C'est un constat, pas une condition.
- **Résultats** : § 7.

### 4.10 Essai « XGBoost sur le niveau de volatilité » (protocole écrit le 20/11/2026, AVANT tout résultat)
- **Question (demande de l'utilisateur)** : l'IA actuelle apprend le **rang** du jour (`y` = rang du risque relatif). Elle ignore donc le niveau
  global (un krach double toutes les volatilités sans changer les rangs) et emprunte celui de HAR. Un XGBoost qui prévoit directement
  le **niveau** apporte-t-il quelque chose que HAR n'a pas ?
- **Hypothèses**
  - H0 : à information égale, XGBoost n'améliore pas la QLIKE de HAR (différence nulle ou en faveur de HAR).
  - H1 : XGBoost, en corrigeant HAR à partir de variables supplémentaires, a une QLIKE plus basse que HAR.
- **Variantes** (2 essais, ajoutés à la famille « références », qui en compte déjà 5 : seuil corrigé pour **7**)
  - **B (hypothèse principale)** : cible `ln(σ réalisée 6 mois) − ln(σ HAR)`. Niveau prévu = `σ HAR × exp(prévision) × lissage`.
  - **A (diagnostic)** : cible `ln(σ réalisée 6 mois)`, sans HAR comme point de départ. Niveau prévu = `exp(prévision) × lissage`.
  - A n'est pas candidat à la publication seul. Si A ≈ B, l'ancrage sur HAR n'apporte rien ; si A ≪ B, HAR est indispensable.
- **Variables** (toutes connues à la date t) : les rangs de `modele_horizon.FEATURES`, plus des niveaux en logarithme :
  `ln σ 3 mois`, `ln σ EWMA`, `ln σ 5 jours`, `ln σ 22 jours`, `ln σ HAR`, **niveau de marché** (médiane du jour de `ln σ 3 mois`) et sa
  **dispersion** (écart-type du jour).
- **Modèle** : XGBoost « prudent » fixe (300 arbres, profondeur 2). **Aucun réglage choisi sur les données** : pas de degré de liberté en plus.
- **Lissage** : prévoir un logarithme sous-estime la variance moyenne. Facteur `sqrt(moyenne(exp(2 × résidu)))`, calculé sur les résidus
  d'entraînement de chaque fenêtre. Limite assumée : résidus d'entraînement trop petits (sur-apprentissage), donc lissage possiblement
  insuffisant. **Pas de retouche après coup** : le biais éventuel est rapporté.
- **Protocole** : identique à `examen_risque.walk_forward` (membres du S&P 500 à chaque date, 4 fenêtres de test depuis 2008, embargo de la durée
  de l'horizon, HAR ajusté sur le passé seulement, 919 dates). Mêmes dates de test que l'examen de la PR #26.
- **Règles de décision, fixées AVANT l'essai**
  1. **Niveau (primaire)** : Diebold-Mariano sur la QLIKE, B contre HAR. B bat HAR si `force = −t / seuil ≥ 100 %` (seuil de Student corrigé pour 7).
  2. **Placebo** : même modèle B entraîné sur une cible mélangée. Il ne doit pas battre HAR (force < 100 % ET écart de QLIKE ≥ 0). Sinon : fuite ou
     défaut du banc d'essai, on arrête et on cherche, et le résultat 1 est écarté.
  3. **Crises** : QLIKE de B / QLIKE de HAR en 2008-2009 et en 2020, rapport ≤ 1,10 dans les deux. Sinon B est écartée même si la règle 1 est vraie
     (le défaut connu de l'IA est la sous-estimation dans les chocs).
  4. **Ordre** : IC de B (classement des niveaux prévus) rapporté contre HAR (74,9 %) et l'hybride (78,3 %). Constat, pas condition.
  5. **Calibration** : biais médian et par décile rapportés, constat.
  6. **Publication** : les règles 1, 2 et 3 réunies rendent B *candidate* au remplacement du niveau HAR dans l'hybride. Elle ne change **rien** à
     l'appli sans une décision écrite de l'utilisateur et une PR séparée (essai de laboratoire seulement).
- **Lecture d'un échec (à l'avance)**

| Observation | Conclusion | Suite possible (nouvel essai, compté) |
|---|---|---|
| B ≈ HAR (force entre −100 % et +100 %) | HAR contient déjà l'information utile ; XGBoost n'apporte que l'ordre | Rien : HAR + IA pour l'ordre reste le meilleur choix |
| B moins bonne que HAR (force ≥ 100 % pour HAR) | Sur-apprentissage ou lissage insuffisant | Modèle de plus faible capacité (régression ridge sur les logs) |
| B meilleure en moyenne mais ratio > 1,10 en crise | Dépendance au régime | Ajouter VIX / régime de marché aux variables |
| Placebo qui gagne | Fuite ou artefact du banc d'essai | Arrêt, recherche de la fuite |
| A ≈ B | L'ancrage sur HAR ne compte pas | — |
| A ≪ B | HAR indispensable ; XGBoost seul ne sait pas poser le niveau | — |

- **Limites déclarées** : biais du survivant partiel (Yahoo ne couvre pas les titres disparus) ; cibles à 6 mois qui se chevauchent (Newey-West, décalage
  de 25 semaines) ; HAR de la phase d'entraînement évalué sur ses propres données ; une seule période de test (2008-2026).
- **Résultats** : § 8.

## 5. Résultats du backtest de la base large (PR #25)

Expérience `backtest_base_large`, lancée le 19/11/2026 :
- **Période** : 169 mois de 2013 à 2026, rééquilibrage mensuel, **avant frais**.
- **Univers** : membres du S&P 500 à chaque date.
- **Moteur** : le même que l'appli (covariance factorielle, FISTA, au plus 12 lignes, 20 % maximum par ligne).
- **Mesures** : rendement et volatilité mesurés sur les mois suivant chaque rééquilibrage.

Repère, l'indice (SPY) : **12,1 %/an**, volatilité 15,7 %, rendement / risque 0,77, perte maximale −26 %.

| Portefeuille | Base | Rendement / an | Volatilité | Rendement / risque | Perte max | 1er secteur (moyenne) | Écart de rendement mensuel : force de la preuve |
|---|---|---|---|---|---|---|---|
| Sharpe max, volatilité historique 3 ans | **S&P 500** | 16,4 % | 18,8 % | **0,87** | −34 % | 31 % | +0,03 pt/mois, 6 % du seuil |
| | momentum 40 | 15,8 % | 19,9 % | 0,79 | −32 % | 32 % | |
| Sharpe max, volatilité IA | **S&P 500** | 14,6 % | 16,2 % | **0,90** | −29 % | 31 % | +0,04 pt/mois, 6 % du seuil |
| | momentum 40 | 13,7 % | 18,1 % | 0,75 | −30 % | 34 % | |
| Variance min, volatilité historique | **S&P 500** | 7,5 % | 13,4 % | 0,56 | −26 % | 36 % | −0,24 pt/mois, 44 % du seuil |
| | momentum 40 | 10,2 % | 16,0 % | 0,64 | −30 % | 34 % | |
| Variance min, volatilité IA | **S&P 500** | 9,0 % | 12,6 % | 0,72 | −24 % | 36 % | −0,16 pt/mois, 29 % du seuil |
| | momentum 40 | 10,6 % | 15,5 % | 0,69 | −29 % | 35 % | |

Seuil : 2,52 (loi de Student, corrigée pour 4 comparaisons). Verdict : **équivalente dans les 4 cas**.
Selon la règle de décision du § 4.6, la base large est **adoptée** : elle retire un pari non prouvé sans faire
nettement moins bien.

**Lecture honnête**
- **Portefeuille conseillé (Sharpe max)** :
  - Avec tout le S&P 500, le rendement / risque est un peu meilleur : 0,87 à 0,90, contre 0,75 à 0,79 pour l'ancienne base et 0,77 pour l'indice. Le risque est aussi un peu plus faible.
  - Ces écarts **ne sont pas prouvés** : force de la preuve de 6 % seulement. Il ne faut pas en conclure que l'appli « bat le marché ».
- **Perte maximale** : avec la volatilité historique, le portefeuille Sharpe max a connu −34 %, plus que l'indice (−26 %). Le portefeuille est concentré, 12 lignes au plus.
- **Avec la volatilité IA** : la perte maximale descend à −29 % et la volatilité à 16,2 %. C'est cohérent avec le § 4.3.
- **Variance minimale** :
  - Elle est nettement plus calme (12,6 à 13,4 % de volatilité, perte maximale −24 à −26 %).
  - Elle rapporte moins : 7,5 à 9 %/an, contre 12,1 % pour l'indice.
  - Elle correspond au mode « Je limite le risque » avec un risque bas.
- **Frais non comptés** : un rééquilibrage mensuel complet coûterait plus cher. Dans l'appli, le rééquilibrage ne se
  fait qu'au-delà d'un seuil d'écart (Paramètres).

**Portefeuille conseillé avant / après (synchro du 19/11/2026)**

| | Avant (40 au momentum) | Après (494 titres du S&P 500) |
|---|---|---|
| Lignes | TRV 19 %, TRGP 13 %, STT 11 %, VTRS 9 %, GWW 8 %, MU 8 %, STX 7 %, AMD 6 %, TWLO 5 %, LITE 5 %, OKTA 5 %, FTNT 5 % | BNY 18 %, MU 12 %, WELL 11 %, CRWD 10 %, EBAY 8 %, WMT 7 %, CAH 7 %, MCK 7 %, TRV 6 %, MO 6 %, ECHO 4 %, CBOE 4 % |
| Premier secteur | Technologie 41 % | Finance 28 % |
| Secteurs représentés | 5 | 7 |
| Risque attendu (volatilité) | 20,6 % | 15,5 % |
| Rentabilité de long terme (hypothèse CAPM) | 14,1 % | 12,2 % |
| Données publiées pour l'appli | covariance 40 x 40 | 494 titres, 20 facteurs, 83 Ko |

## 6. Résultats de l'examen approfondi (PR #26)

Essais `examen_*` lancés le 19/11/2026 :
- **Données** : historique depuis 1998, test du 20/02/2008 à 2026 (919 dates hebdomadaires), membres du S&P 500 à chaque date.
- **Règles** : celles du § 4.8, fixées avant les essais.

### 6.1 Contre les méthodes reconnues : **règle 1 déclenchée (bascule sur HAR)**

| Méthode | QLIKE (plus bas = mieux) | IC (ordre des titres) |
|---|---|---|
| **HAR** | **0,332** | 74,9 % |
| GARCH(1,1) | 0,374 | 76,8 % |
| IA | 0,425 | **78,3 %** |
| Volatilité 3 mois | 0,449 | 75,4 % |
| EWMA | 0,493 | 72,7 % |

- **Niveau du risque (QLIKE)** : l'IA ne bat pas HAR ; c'est l'inverse (force de la preuve −37 %). Elle ne bat pas non plus GARCH (−43 %). Elle bat presque EWMA (95 % du seuil).
- **Ordre des titres (IC)** : l'IA reste la meilleure (78,3 %, contre 74,9 % pour HAR).
- **Pourquoi l'écart** : la perte QLIKE punit beaucoup plus une sous-estimation du risque qu'une surestimation. HAR surestime en médiane (+27 %, § 6.2) et évite ainsi les fortes sous-estimations. L'IA est juste en médiane, mais sous-estime lourdement certaines dates de choc.
  - Hors crises, l'IA fait mieux que HAR sur 68 % des dates, mais elle perd en moyenne à cause de ces dates.
- **Conséquence** : HAR prévoit mieux le **niveau** du risque (ce que l'appli affiche, et la limite du mode « Je limite le risque »). L'IA prévoit mieux l'**ordre** (ce qui compte le plus pour composer le portefeuille).

### 6.2 Calibration du niveau : IA calibrée en médiane, mais trop dispersée
- **Biais médian prévu / réel** : IA −1 % (calibrée), volatilité 3 mois −1 %, EWMA −4 %, GARCH +10 %, HAR +27 %.
- **Par décile, l'IA est trop dispersée** : elle sous-estime les titres calmes (−21 % pour le 1er décile) et surestime les plus agités (+43 % pour le dernier). Il lui manque un retour vers la moyenne.

### 6.3 Crises : l'IA est moins bonne en niveau pendant les chocs
- **Contre HAR, en QLIKE**, l'IA est meilleure dans une seule crise sur 6 (2015-2016). Elle n'a été meilleure que sur 5 % des dates du Covid et 17 % des dates de 2008.
- **En ordre des titres (IC)**, elle reste comparable ou meilleure, sauf en 2008 (84,5 % contre 85,4 %).
- **VIX** : en marché nerveux (VIX > 25), l'IA n'est meilleure que sur 48 % des dates.
- **Secteurs et tailles** : l'IC de l'IA est meilleur presque partout, sauf l'énergie (78,1 % contre 78,8 %).

### 6.4 Placebo : **règle 3 déclenchée** (|IC| avec cible mélangée = 8,8 % > 2 %)
- **Cible mélangée** : IC de −8,8 %. Le signe est **négatif** : une fuite du futur donnerait un IC positif et élevé.
- **Fuite volontaire** : IC de 95,7 %. Le test détecte bien une fuite quand il y en a une.
- **Facteur aléatoire** : classé dernier sur 15, importance 0.
- **Interprétation probable** : avec une cible mélangée, le modèle ajuste du bruit. Comme la volatilité est très persistante d'une semaine à l'autre, ce bruit garde le même signe sur toutes les dates. Un seul tirage ne suffit donc pas.
- **À confirmer** par la moyenne de plusieurs tirages avant de conclure, comme le prévoit la règle 3.

### 6.5 Sensibilité et autre marché : réussis
- **Gain d'IC sur la volatilité 3 mois** : positif avec les 4 réglages (+2,7 à +3,1 points, t de 4,6 à 7,2).
- **S&P MidCap 400**, 397 titres jamais vus : IC de 78,3 % contre 77,3 %, gain +1,0 point (t 2,3). Même signe : le modèle se généralise.

### 6.6 Backtest réel 2006-2026 : **règle 5 déclenchée (PBO 85 %)**, frais très lourds
- **Rééquilibrage chaque mois** vers la nouvelle recommandation, comme si l'on suivait l'appli à la lettre. Capital de 5 000 €, 1 € par ordre, 0,1 % d'écart de prix.

| Portefeuille | Rendement brut | Rendement net de frais | Volatilité | Ordres / an | Frais / an |
|---|---|---|---|---|---|
| Sharpe max, volatilité historique | 11,4 % | 8,3 % | 21,0 % | 171 | 238 € |
| Sharpe max, IA | 8,6 % | 4,0 % | 19,8 % | 190 | 266 € |
| Variance min, volatilité historique | 6,7 % | 4,1 % | 14,3 % | 143 | 171 € |
| Variance min, IA | 7,0 % | 1,9 % | 14,6 % | 195 | 256 € |

- **Frais** : suivre chaque mois la nouvelle recommandation parmi 500 titres change presque tout le portefeuille, avec environ 170 à 190 ordres par an. Les frais coûtent alors 3 à 5 points de rendement par an : c'est **le problème pratique n° 1**.
- **Promesse « Je limite le risque »** :
  - avec la volatilité IA, la limite de 15 % est dépassée **61 %** des semestres, et celle de 12 % **68 %** des semestres ;
  - avec la volatilité historique : 34 % et 51 %.

  Les deux dépassent la règle 2 (30 %) : l'appli doit le dire.
- **Fourchette à 1 an** : le « mauvais cas 5 % » a été touché **10,8 %** des fois avec la volatilité IA, et 5,6 % avec la volatilité historique.
- **PBO de 85 %** : parmi les 16 variantes testées, celle qui gagne sur une moitié de la période finit le plus souvent dans la moitié basse sur l'autre. Le choix de variante n'est pas robuste.

### 6.7 Décisions
L'**IA de volatilité garde sa place pour l'ordre des titres**, qu'elle prévoit mieux que toutes les références.
Les règles 1, 3 et 5, ainsi que les constats sur la promesse de risque et sur les frais, appellent des décisions de
l'utilisateur. Décisions du 19/11/2026 :

| Constat | Décision de l'utilisateur | Mise en œuvre |
|---|---|---|
| Règle 1 : HAR prévoit mieux le niveau, l'IA mieux l'ordre | **Hybride** : l'IA pour l'ordre des titres, HAR pour le niveau | Nouvel essai (compté dans le seuil), publié seulement s'il est probant, avec le même garde-fou (PR #27) |
| Frais : ~180 ordres/an en suivant chaque recommandation mensuelle | **Rééquilibrer 1 à 2 fois par an** ; entre-temps, garder les titres | Recommandation figée entre deux révisions, testée au backtest avec frais (PR #27) |
| Limite « Je limite le risque » dépassée de 34 à 68 % des semestres | **Marge de sécurité** apprise sur le passé, et fréquence réelle de dépassement affichée | PR #27 |
| Règle 3 : placebo, un seul tirage à −8,8 % | Confirmer avec plusieurs tirages, comme prévu par la règle | PR #27 |
| Règle 5 : PBO de 85 % | Ne plus choisir parmi des variantes : une seule méthode, fixée à l'avance | Conséquence des décisions ci-dessus |

## 7. Hybride, révision et marge (PR #27)

Essais du 19/11/2026 :
- **Données** : historique depuis 1998, test de 2008 à 2026.
- **Backtest** : 2006-2026, frais réels (1 € par ordre, 0,1 % d'écart de prix, 5 000 €).
- **Règles** : § 4.9, commitées avant les essais (commit e6e5fc0).

### 7.1 Hybride : **publié** (règle 1 validée)

| Méthode | QLIKE (niveau, plus bas = mieux) | IC (ordre des titres) |
|---|---|---|
| **Hybride (ordre IA, niveau HAR)** | **0,331** | **78,3 %** |
| HAR | 0,332 | 74,9 % |
| IA seule | 0,425 | 78,3 % |
| Volatilité 3 mois | 0,449 | 75,4 % |

- **(a) Niveau** : l'hybride est un peu meilleur que HAR (force de la preuve de HAR : −56 %, donc pas nettement meilleur).
- **(b) Ordre** : il bat la volatilité 3 mois avec une force de **217 %** du seuil (seuil 2,63, corrigé pour 4 essais).
- **Verdict** : publié. Il hérite de l'ordre de l'IA et du niveau de HAR.
- **Limite connue** : comme HAR, il surestime le niveau en médiane (+27 %). La perte QLIKE le préfère, car une sous-estimation du risque coûte bien plus cher qu'une surestimation.

### 7.2 Placebo : **réussi** (règle 4 validée)
- **Moyenne de 10 tirages** de cible mélangée : IC de **−1,5 %** (|moyenne| < 2 %).
- **Dispersion** : les tirages vont de −12,5 % à +10,2 % (écart-type 7,9 %). Le premier tirage (−8,8 %, § 6.4) relevait donc bien du hasard, et un seul tirage ne suffisait pas.
- **Contrôles** : la fuite volontaire donne un IC de 95,7 %, et le facteur aléatoire est classé dernier.

### 7.3 Rythme de révision : la décision de l'utilisateur est confirmée par les chiffres

| Portefeuille (hybride) | Rythme | Ordres / an | Frais / an | Rendement brut | Rendement net |
|---|---|---|---|---|---|
| Conseillé (Sharpe max) | chaque mois | 165 | 231 € | 8,8 % | 5,7 % |
| | **tous les 6 mois** | **34** | **63 €** | 10,9 % | **10,2 %** |
| | tous les ans | 21 | 49 € | 13,0 % | 12,6 % |
| « Je limite le risque » 15 % | chaque mois | 180 | 277 € | 11,4 % | 8,5 % |
| | **tous les 6 mois** | **35** | **76 €** | 12,2 % | **11,6 %** |
| | tous les ans | 21 | 51 € | 12,8 % | 12,4 % |

Réviser moins souvent divise les ordres par 5 à 8 et rend 4 à 7 points de rendement net par an. Le rythme annuel a fait
encore un peu mieux que le semestriel sur cette période. L'écart entre les deux n'est pas testé, et les deux restent proposés.

### 7.4 Marge de sécurité : **règle 3 non atteinte** (documentée et affichée)

| Limite | Marge m (actuelle) | Limite tenue avec marge | Sans marge |
|---|---|---|---|
| 10 % | 0,93 | 8 % des semestres | 8 % |
| 12 % | 0,93 | 24 % | 24 % |
| 15 % | 0,89 | 54 % | 51 % |
| 18 % | 0,85 | 62 % | 54 % |

- **Une marge ne suffit pas.** En moyenne, le risque prévu est juste (rapport réel / prévu médian ≈ 0,97 à 0,99). Mais :
  - **les limites basses sont hors d'atteinte** : avec 12 titres au plus, le portefeuille le plus calme de la frontière
    dépasse souvent 10 à 12 % ; la marge ne peut alors rien changer ;
  - **les crises** font monter le risque de tous les titres à la fois, plusieurs semestres de suite.
- **Décision** (prévue par la règle 3) : la marge est appliquée, et l'appli affiche, pour la limite choisie, la part des
  semestres où elle a été tenue (en rouge sous 70 %), avec une explication. Une limite sous ~15 % est à considérer comme
  un objectif, pas une garantie.
- **Correction du 23/11/2026 (signalée par l'utilisateur, écrite avant le nouveau calcul)** : l'appli affichait la marge et la part tenue
  de la limite testée la plus proche (10, 12, 15 ou 18 %), calculées seulement avec les niveaux **hybrides**. Pour une limite de 26 %, ou avec la source
  « Historique 3 ans », le chiffre affiché ne correspondait donc pas au choix de l'utilisateur. **Nouveau calcul** (même méthode,
  `backtest_risque.marge_walk_forward`, révision semestrielle) : pour **chaque source** (`hist_3a` et `hybride`) et pour une grille de limites de **8 à 35 %**
  (8, 10, 12, 15, 18, 20, 22, 25, 28, 30, 35 %). L'appli prend la marge et la part tenue **de la source choisie** et de la limite de la grille
  la plus proche, et nomme cette limite si elle diffère. Le verdict de la règle 3 reste calculé, comme avant, sur 10 à 18 % avec la source hybride
  (pas de changement de règle). Résultats : tableau ci-dessous, complété après le calcul.

  **Résultats (run n° 54, 23/11/2026, 37 semestres jugés depuis 2006, révision tous les 6 mois)** — part des semestres où le risque réel est resté sous la limite,
  avec la marge apprise (entre parenthèses : marge actuelle m) :

| Limite | Historique 3 ans | IA + HAR (hybride) |
|---|---|---|
| 8 % | 8 % (0,80) | 3 % (0,89) |
| 10 % | 32 % (0,81) | 5 % (0,89) |
| 12 % | 59 % (0,86) | 22 % (0,89) |
| 15 % | 65 % (0,83) | 57 % (0,89) |
| 18 % | **70 %** (0,91) | 62 % (0,87) |
| 20 % | **70 %** (0,92) | 62 % (0,86) |
| 22 % | **76 %** (0,92) | **70 %** (0,80) |
| 25 % | **70 %** (0,97) | **73 %** (0,80) |
| 28 % | **70 %** (1,04) | **76 %** (0,80) |
| 30 % | **73 %** (1,07) | **84 %** (0,81) |
| 35 % | **78 %** (1,02) | **78 %** (0,80) |

  **Lecture** :
  - En dessous de ~15 %, aucune des deux sources ne tient la limite la plupart du temps. Avec 12 titres au plus, le portefeuille ne peut pas être aussi calme.
  - **Pour les limites basses et moyennes (12 à 20 %), l'historique tient mieux la limite que la prévision IA + HAR.** La prévision juge certains titres plus calmes,
    et ils le sont moins en crise.
  - Au-delà de 22 %, les deux sources tiennent la limite 70 à 84 % des semestres. L'objectif de la règle 3 (70 %) est atteint dès 18 % avec l'historique,
    et dès 22 % avec la prévision.
  - Constat, pas une règle : il n'y a pas de test statistique de l'écart entre sources (37 semestres, fort chevauchement). L'appli affiche le chiffre de la source choisie.

### 7.5 Fourchette à 1 an : **règle 5 déclenchée**, loi de Student
- Avec les niveaux hybrides et la loi normale, le « mauvais cas 5 % » a été touché **8,8 %** des fois (seuil 7,5 %). La projection passe donc à une loi de Student à 5 degrés de liberté.
- **Précision de mise en œuvre** : à volatilité égale, une loi de Student à 5 degrés a une fourchette à 90 % **plus étroite**
  que la loi normale (±1,56 σ contre ±1,64 σ) ; ses queues ne s'épaississent qu'au-delà de ~2,5 σ. On utilise donc la
  Student d'échelle σ (±2,02 σ), qui élargit réellement la fourchette, conformément au texte de la règle (« loi de Student
  à 5 degrés »).
- **Couverture revérifiée** (251 portefeuilles gardés 1 an, 2006-2025, prévision hybride) :

  | Loi de la projection | « Mauvais cas 5 % » touché | « Bon cas 5 % » dépassé |
  |---|---|---|
  | Normale | 8,8 % | 5,2 % |
  | **Student à 5 degrés (échelle σ)** | **6,4 %** | 1,6 % |

  Avec la loi de Student, le mauvais cas repasse sous le seuil de 7,5 % : la règle 5 est satisfaite. Contrepartie
  assumée : le bon cas devient prudent (dépassé 1,6 % des fois au lieu de 5 %). La fourchette est un peu trop large
  vers le haut, ce qui est préférable pour décider.

### 7.6 L'IA bat-elle HAR sur l'ordre des titres ? **Oui, elle reste** (règle 6)
Essai `examen_ia_contre_har`, 2008-2026, 919 dates, membres du S&P 500 à chaque date :
- **Ordre des titres** : IC de l'hybride 78,3 % contre 74,9 % pour HAR (+3,4 points). L'hybride est meilleur sur
  **82 % des dates**. t = 5,67 pour un seuil de 2,72 (corrigé pour 5 essais) : force de la preuve **208 %**.
- **Effet sur le portefeuille** (backtest 2006-2026, frais réels, révision tous les 6 mois) :

  | Portefeuille | Prévision | Rendement net | Volatilité | Ordres / an | Limite 15 % dépassée |
  |---|---|---|---|---|---|
  | Conseillé (Sharpe max) | **hybride** | **10,2 %** | 25,9 % | 34 | — |
  | | HAR seul | 7,3 % | 26,4 % | 34 | — |
  | « Je limite le risque » 15 % | **hybride** | **11,6 %** | 19,1 % | 35 | 46 % des semestres |
  | | HAR seul | 9,4 % | 19,0 % | 37 | 49 % des semestres |

  À risque égal, le meilleur ordre des titres de l'IA a rapporté environ 2 à 3 points de plus par an. C'est un constat :
  cet écart de rendement n'est pas testé statistiquement.
- **Décision** : l'IA reste dans l'hybride. Cet essai est relancé chaque mois, avec `risque_volatilite` et
  `examen_hybride`. Si l'IA cessait de battre HAR, l'appli basculerait d'elle-même sur HAR seul.

### 7.7 Bilan de la PR #27
| Règle | Résultat | Conséquence dans l'appli |
|---|---|---|
| 1. Hybride | validée (niveau = HAR, ordre 217 % du seuil) | Prévision « IA + HAR » publiée |
| 2. Révision | constat : 165 → 34 ordres/an, +4,5 pts de rendement net | Portefeuille révisé tous les 6 mois (ou 12) |
| 3. Marge | non atteinte pour les limites < 18 % | Marge appliquée, part de semestres tenue affichée en clair |
| 4. Placebo | validée (moyenne −1,5 %) | — |
| 5. Fourchette | déclenchée puis satisfaite (8,8 % → 6,4 %) | Projection selon une loi de Student à 5 degrés |
| 6. IA contre HAR | validée (208 % du seuil) | L'IA reste ; HAR seul en repli automatique |

### 4.11 Essai « HAR remis à l'échelle » (protocole écrit le 20/11/2026, AVANT l'essai)
- **Origine** : le placebo de l'essai § 4.10 a gagné 0,0032 de QLIKE sur HAR en ne faisant que le remettre à l'échelle (§ 8.3). Hypothèse née
  **après** un résultat : elle est donc testée ici comme un essai neuf, sans réutiliser les chiffres du § 8.
- **Question** : un simple facteur multiplicatif, appris sur le passé, améliore-t-il la QLIKE de HAR, sans aucune IA ?
- **Hypothèses** : H0 : QLIKE(HAR × k) = QLIKE(HAR). H1 : QLIKE(HAR × k) < QLIKE(HAR).
- **Méthode** : une seule variante, un seul paramètre. Dans chaque fenêtre, HAR est ajusté sur l'entraînement (comme § 4.10), puis
  `k² = moyenne(σ_réelle² / σ_HAR²)` sur l'entraînement (c'est le facteur qui minimise la QLIKE d'entraînement, forme fermée).
  Niveau prévu = `σ_HAR × k`. Mêmes dates, mêmes fenêtres et même embargo que § 4.10. **Aucun réglage**, aucun modèle d'IA.
- **Multiplicité** : 1 essai de plus dans la famille « références » (7 déjà comptés) : seuil de Student corrigé pour **8**.
- **Règles de décision, fixées AVANT l'essai**
  1. **Niveau** : Diebold-Mariano sur la QLIKE, HAR × k contre HAR. Gain réel si `force = −t / seuil ≥ 100 %`.
  2. **Crises** : ratio de QLIKE (HAR × k) / HAR ≤ 1,10 en 2008-2009 **et** en 2020. Sinon écarté même si la règle 1 est vraie.
  3. **Stabilité** : HAR × k meilleur que HAR dans au moins 3 des 4 fenêtres de test.
  4. **Constats** (pas des conditions) : valeur de k par fenêtre, biais médian, part de sous-estimations, ratio par crise (dont 2022).
  5. **Pas de placebo** : il n'y a qu'un paramètre appris, il ne peut rien mémoriser. Le contrôle est le cas k = 1, qui est HAR.
  6. Les règles 1, 2 et 3 réunies rendent HAR × k *candidat* au remplacement de HAR dans l'hybride. Aucun changement de l'appli sans décision
     écrite de l'utilisateur et PR séparée.
- **Lecture d'un échec (à l'avance)**

| Observation | Conclusion |
|---|---|
| Règle 1 échoue (force < 100 %) | Le biais de HAR n'est pas corrigeable de façon détectable : HAR reste tel quel |
| Règle 1 réussit, règle 2 échoue | Le gain vient de périodes calmes et se paie en crise : rejeté (la sous-estimation en crise est le risque à éviter) |
| Règles 1 et 2 réussissent, règle 3 échoue | Gain concentré sur une fenêtre : non fiable, rejeté |
| k très différent d'une fenêtre à l'autre | Le biais n'est pas stable : un facteur fixe est inadapté |
- **Limites** : mêmes que § 4.10 ; n effectif ≈ 36 : un gain faible restera indétectable même s'il est réel (un échec ne prouve pas l'absence d'effet).
- **Résultats** : § 9.

### 4.12 Règles v2 de test (rédigées le 20/11/2026 ; valables pour les essais PROTOCOLÉS APRÈS cette date)
- **Origine** : demande de l'utilisateur d'améliorer les tests, après l'essai § 8 (écart de QLIKE 0,014, erreur-type 0,058). Revue de littérature
  (Patton 2011 ; Giacomini-White 2006 ; Lazarus-Lewis-Stock-Watson 2018 ; Coroneo-Iacone 2020 ; Quaedvlieg 2021 ; Holm 1979 ; Romano-Wolf 2005 ;
  Hansen 2005 ; Hansen-Lunde-Nason 2011 ; Harvey-Liu-Zhu 2016 ; Harvey-Liu 2020 ; Benjamin et al. 2018 ; Bailey-López de Prado 2014).
  Les chiffres de puissance de la revue sont des calculs de l'assistant : seule la taille du test a été vérifiée par simulation (ci-dessous).
- **Diagnostic** : avec n effectif ≈ 36, l'écart minimal détectable (80 % de puissance, 5 %) est ≈ 0,16 de QLIKE, soit 10 fois l'écart observé.
  Le t de −0,24 se lit « non informatif », **jamais** « équivalent ». Aucun changement de seuil ne corrige cela ; seule de l'information nouvelle le peut.
- **Non-rétroactivité** : ces règles ne changent aucun verdict des essais §§ 8 et 9 (leurs règles étaient fixées avant, elles restent celles qui jugent).
  Les statistiques v2 y sont ajoutées comme **constats**, dans `diagnostics.inference_v2`.

| # | Règle v2 | État |
|---|---|---|
| 1 | **Rapport systématique** pour chaque comparaison : écart, erreur-type, t, p, IC 95 %, n effectif, ν, écart minimal détectable (MDE) et écart/MDE | **Fait** (`inference.rapport_dm`) |
| 2 | **Puissance a priori** : un essai dont le MDE dépasse l'effet plausible est déclaré « sans pouvoir de conclure » avant d'être lancé ; il ne peut alors produire qu'une piste | À appliquer dans chaque protocole |
| 3 | **Variance de long terme EWC** (Lazarus et al. 2018) avec ν = min(0,4·T^(2/3), T/(2h)), loi de Student à ν degrés de liberté, au lieu de Newey-West avec loi normale | **Fait** (`inference.variance_long_terme_ewc`) |
| 4 | **Panel** : l'écart de perte est déjà moyenné sur les titres à chaque date (estimateur de type Driscoll-Kraay). Le gain de puissance du panel est donc **déjà inclus** dans l'erreur-type de 0,058 | Constat : pas de gain restant de ce côté |
| 5 | **Famille confirmatoire corrigée par Holm** (jamais moins puissant que Bonferroni) ; SPA / StepM quand on compare N variantes à une référence ; MCS pour le rapport | Holm **fait** (`inference.holm`) ; StepM et MCS : protocole § 4.57 (07/12/2026) |
| 6 | **Compteur d'essais** : t maximal attendu par hasard pour N essais (`inference.t_max_attendu`) rapporté à côté du meilleur t | **Fait** |
| 7 | **Deux niveaux de preuve** : *piste* = t ≥ 2 (p < 5 %), même signe sur ≥ 3 des 4 fenêtres ; *publication* = p corrigé < 0,5 % (t ≈ 3), effet ≥ minimum économique déclaré, **et réplication** sur des données non utilisées (autre période ou autre indice) avec t ≥ 2 | Règle écrite ; remplace « force ≥ 100 % » pour les essais futurs |
| 8 | **Référence recalibrée** : toute IA de niveau est comparée à HAR direct à 126 jours remis à l'échelle (l'essai § 9) en plus de HAR brut | Essai § 9 |
| 9 | **Test multi-horizon** (1, 5, 22, 63, 126 jours ; Quaedvlieg 2021) : la seule source nouvelle d'information (n effectif ≈ 200 à 1 mois). La décision produit reste à 126 jours | **Fait** : protocole § 4.13, résultat § 10 (sans pouvoir de conclure ; état corrigé le 07/12/2026) |
| 10 | **Test d'équivalence** (TOST, marge déclarée) quand l'objectif est de montrer « pas pire » ; exige MDE < marge | À appliquer |
| 11 | **Purge et embargo ≥ horizon (126 jours)**, placebos maintenus | Déjà en place pour l'embargo |
| 12 | **Perte primaire QLIKE, secondaire MSE**, pré-déclarées | En place (MSE à ajouter) |

- **Vérification de la taille du test** (simulation, 1 500 tirages, T = 919 dates, chevauchement de 25 dates, nulle vraie, seuil nominal 5 %) :

| Méthode | Taux de rejet à tort |
|---|---|
| Écart-type naïf (indépendance) | **70,5 %** |
| Newey-West, h−1 retards, loi normale | 13,3 % |
| EWC, ν = 0,4·T^(2/3) = 38 (Lazarus et al.) | 9,0 % |
| **EWC, ν plafonné à T/(2h) = 18 (règle v2)** | **5,9 %** |

  Lecture : le test utilisé jusque-là sur-rejette (13 % au lieu de 5 %), donc ses « échecs » ne viennent pas d'un test trop sévère : il était, au
  contraire, plutôt généreux. Le plafond ν ≤ T/(2h) ramène la taille près de 5 % ; c'est la règle heuristique de la revue, validée ici **dans ce seul
  schéma** (chevauchement pur, sans persistance supplémentaire).
- **Ce qui n'est pas résolu** : la puissance. Les règles 2, 9 et 10 sont les seules qui l'améliorent ou la rendent lisible. La règle 7 abaisse le seuil
  d'exploration mais exige une réplication avant toute publication.

### 4.13 Essai « test multi-horizon » (protocole écrit le 20/11/2026, AVANT l'essai ; règles v2 du § 4.12)
- **Question** : l'IA de niveau (variante B du § 4.10 : XGBoost corrigeant HAR) bat-elle HAR **à court et moyen terme**, là où la littérature
  (Christensen, Siggaard et Veliyev 2023 ; Bollerslev, Patton et Quaedvlieg 2016) trouve des gains, et où l'on dispose de bien plus de périodes
  indépendantes (≈ 920 × 5 / h : 184 à 22 jours, 73 à 63 jours, contre 37 à 126 jours) ?
- **Ce que l'essai ne peut PAS faire (déclaré à l'avance)** : la décision du produit reste le risque à 6 mois. Un gain à court terme **ne prouve rien** à
  126 jours. Il ne peut donner qu'une **piste** (§ 4.12, règle 7) ; toute publication exigerait un protocole séparé à 126 jours avec réplication.
- **Horizons** : 5, 22, 63, 126 jours de bourse (le jour seul est écarté : sa volatilité réalisée, une seule observation, est trop bruitée pour QLIKE).
- **Modèles** : à chaque horizon h, HAR direct (variance future de l'horizon h régressée sur v1, v5, v22, v63, ajustée sur le passé) et B (cible
  `ln σ_h − ln σ_HAR,h`, mêmes variables que § 4.10, XGBoost prudent fixe, lissage de Duan). Même procédure que § 4.10 : 4 fenêtres de test depuis 2008,
  embargo = durée de l'horizon, membres du S&P 500 à chaque date.
- **Statistique primaire (aSPA simplifié)** : `d_t = moyenne sur h de [QLIKE_B,h,t − QLIKE_HAR,h,t]`, avec **poids égaux** déclarés à l'avance, sur les dates
  communes aux 4 horizons. Test : EWC, ν = min(0,4·T^(2/3), T/(2·h_max)) avec h_max = 126 jours (le plus prudent), loi de Student (§ 4.12, règle 3).
  Le test uniforme uSPA de Quaedvlieg n'est **pas** implémenté (il exige un bootstrap par blocs) : il est remplacé, comme contrôle plus conservateur,
  par **Holm sur les 4 tests par horizon**.
- **Règles de décision, fixées AVANT l'essai**
  1. **Piste** si les trois conditions sont réunies : (a) `t_aSPA ≤ −2` (B meilleure) ; (b) `d_t` moyen < 0 dans au moins 3 des 4 blocs de dates consécutifs de même taille ;
     (c) le placebo (même modèle, cible mélangée) ne bat pas HAR de façon significative (`t_placebo > −2`).
  2. **Fuite probable** si `t_placebo ≤ −2` : arrêt, recherche d'une fuite, résultat écarté.
  3. **B pire que HAR** si `t_aSPA ≥ +2` (sur-apprentissage) : rapporté, pas de suite.
  4. **Équivalence (TOST, § 4.12 règle 10)** : marge Δ = 0,01 de QLIKE (≈ 3 % de la QLIKE de HAR). Équivalence seulement si l'IC à 90 % de `d_t` ⊂ [−Δ, +Δ].
     Elle n'est concluable que si le MDE rapporté est < Δ ; sinon on écrit « sans pouvoir de conclure ».
  5. **Constats (pas des conditions)** : t, p, erreur-type, IC 95 %, n effectif, MDE, écart/MDE **à chaque horizon** ; Holm sur les 4 horizons ; ratio en crise (2008-2009, 2020, 2022) ; IC (ordre) à chaque horizon.
- **Puissance annoncée a priori (§ 4.12, règle 2)** : à 126 jours, l'erreur-type de l'écart B − HAR était de 0,058 (Newey-West, § 8) et de 0,017 pour HAR × k (EWC, § 9) :
  la fourchette est large. Si l'on suppose un écart-type par observation comparable et un n effectif ∝ 1/h, l'erreur-type vaudrait environ 0,03 à 22 jours et 0,015 à 5 jours,
  donc un MDE de l'ordre de **0,04 à 0,08** pour l'aSPA. C'est **plus grand que les écarts plausibles à 126 jours (0,003 à 0,014)** : l'essai peut détecter des gains
  nettement plus gros à court terme (comme ceux de la littérature), mais **pas** prouver l'équivalence. Cette estimation est grossière et sera remplacée par le MDE mesuré.
- **Lecture d'un échec (à l'avance)**

| Observation | Conclusion |
|---|---|
| Piste (règle 1) | L'IA apporte quelque chose à court terme ; suite possible : protocole à 126 jours avec réplication (S&P MidCap 400), jamais une publication directe |
| t_aSPA entre −2 et +2, MDE > 0,02 | Sans pouvoir de conclure : pas de preuve, pas de preuve du contraire |
| t_aSPA entre −2 et +2, MDE < Δ et IC 90 % ⊂ [−Δ, Δ] | Équivalence démontrée : HAR suffit à toutes les échéances testées |
| Gain à 5 ou 22 jours seulement (Holm) | Gain de court terme, sans lien avec le portefeuille semestriel ; pourrait servir un suivi mensuel du risque (à protocoler) |
| Placebo significatif | Fuite ou défaut du banc d'essai : arrêt |

- **Limites** : mêmes que § 4.10 ; poids égaux arbitraires mais déclarés ; uSPA absent ; les dates communes aux 4 horizons se chevauchent entre horizons (l'EWC à ν prudent en tient compte de façon approximative) ;
  4 horizons × 4 fenêtres = peu de blocs indépendants au total.
- **Précision de lecture, ajoutée le 20/11/2026 à 13 h 20 UTC, AVANT le résultat** (run n° 42 en file, aucune donnée de l'essai vue) :
  la règle 2 n'est **pas modifiée** et s'applique à la lettre. Mais le § 8.3 a montré qu'un placebo à cible mélangée ne prévoit qu'une constante,
  donc qu'il **remet HAR à l'échelle**. À 5 et 22 jours, le test a beaucoup plus de puissance qu'à 126 jours : un simple gain d'échelle peut y devenir
  significatif et déclencher la règle 2 sans aucune fuite. Si la règle 2 se déclenche, on rapportera donc en plus, comme **constat** :
  (i) le placebo comparé à HAR × k (le facteur d'échelle du § 4.11, appris sur l'entraînement au même horizon) ;
  (ii) la lecture « effet d'échelle » si placebo ≈ HAR × k, « fuite à chercher » sinon. Le verdict à la lettre (« fuite probable »,
  donc pas de piste) reste celui qui compte ; la lecture ne sert qu'à orienter la suite.
- **Résultats** : § 10.

### 4.14 Essai « HAR-X : HAR + volatilité implicite (VIX) » (protocole écrit le 20/11/2026, AVANT tout code ; règles v2 du § 4.12)
- **Origine** : les essais §§ 8, 9 et 10 n'utilisent que les **cours passés**. HAR en extrait déjà presque tout ; le reste vient surtout des chocs
  de marché (2020, 2022), là où les IA de niveau échouent. Le § 4.12 (règles 2 et 9) dit que seule une **information nouvelle** peut changer
  la donne. La volatilité implicite (VIX) est la seule information **tournée vers l'avenir** disponible gratuitement depuis 1990. La littérature
  la trouve informative au-delà de HAR pour la volatilité de marché (Busch, Christensen et Nielsen 2011 ; Christensen et Prabhala 1998).
- **Question** : ajouter le VIX à HAR améliore-t-il la prévision du **niveau** de volatilité de chaque titre ?
- **Hypothèses** : H0 : QLIKE(HAR-X) = QLIKE(HAR). H1 : QLIKE(HAR-X) < QLIKE(HAR).
- **Modèle** (une seule variante, pas de réglage) : HAR direct du § 4.10 (variance future régressée sur v1, v5, v22, v63, moindres carrés sur le
  passé) avec **une variable de plus** : `x = β̂² × (VIX / 100)² / 252`, la variance quotidienne que le marché des options anticipe pour la part
  « marché » du titre (β̂ : bêta sur 1 an, déjà calculé, sans information future). VIX : clôture `^VIX` (Yahoo), au jour de la prévision.
  Mêmes dates, fenêtres, embargo (= horizon) et membres du S&P 500 que § 4.10. Aucune IA.
- **Horizons** : **126 jours** (primaire : c'est l'horizon du produit) et **22 jours** (secondaire). La littérature trouve l'apport du VIX
  plus fort à 1 mois, ce qui correspond à l'échéance du VIX lui-même.
- **Multiplicité** : 1 essai de plus dans la famille « références » ; famille confirmatoire de 2 tests (126 et 22 jours), corrigée par **Holm**.
- **Statistique** : `d_t = QLIKE_HAR-X − QLIKE_HAR` par date (moyenne sur les titres), `inference.rapport_dm`, EWC avec ν = min(0,4·T^(2/3), T/(2h)), loi de Student.
- **Règles de décision, fixées AVANT l'essai** (§ 4.12, règle 7)
  1. **Piste** (à chaque horizon) : t ≤ −2 et `d_t` moyen < 0 dans au moins 3 des 4 fenêtres de test.
  2. **Candidat à la publication** (126 jours seulement) : (a) p unilatéral corrigé par Holm < 0,5 % ; (b) écart ≤ **−0,01** de QLIKE (minimum économique,
     ≈ 3 % de la QLIKE de HAR, même marge Δ que le § 4.13) ; (c) ratio de QLIKE HAR-X / HAR ≤ 1,10 en 2008-2009 **et** en 2020 ; (d) **réplication** sur le
     S&P MidCap 400 (titres jamais utilisés, `universe.get_sp400_tickers`) avec t ≤ −2 dans le même sens.
  3. **Placebo** : même modèle avec un VIX **décalé de 252 jours** (vraie série, mauvais moment). Il garde la forme et l'échelle du VIX mais perd sa
     valeur de prévision. Il ne doit pas battre HAR (t > −2). Sinon le gain viendrait de la variable en plus, pas de l'information : résultat écarté.
     Ce placebo évite le défaut du § 8 : les deux modèles gardent les 5 coefficients de HAR, il n'y a aucun effet d'échelle à « remettre ».
  4. **Pire que HAR** si t ≥ +2 : rapporté, pas de suite.
  5. **Équivalence** (TOST, Δ = 0,01) concluable seulement si le MDE < Δ ; sinon « sans pouvoir de conclure ».
  6. **Constats** (pas des conditions) : coefficient du VIX par fenêtre et son signe, biais médian, part de sous-estimations, ratio par crise (dont 2022),
     IC (ordre des titres), MSE en perte secondaire, `t_max_attendu` pour le nombre total d'essais.
  7. Les règles 2 (a) à (d) réunies rendent HAR-X **candidat** au remplacement de HAR dans l'hybride (le niveau seulement ; l'ordre reste à l'IA).
     Aucun changement de l'appli sans décision écrite de l'utilisateur et PR séparée.
- **Puissance annoncée a priori (§ 4.12, règle 2)** : à 126 jours, le MDE mesuré au § 9 est ≈ 0,05. Un gain de 0,01 à 0,03 (ordre de grandeur plausible si le
  VIX aide surtout en début de crise) n'est **pas** détectable à 126 jours : l'horizon primaire risque d'être « sans pouvoir de conclure ». À 22 jours, le MDE
  attendu (≈ 0,02 à 0,03, § 4.13) rend un gain de cette taille **détectable**. C'est pourquoi une piste à 22 jours est l'issue la plus probable si le VIX aide.
  Le MDE mesuré remplacera cette estimation.
- **Lecture d'un échec (à l'avance)**

| Observation | Conclusion |
|---|---|
| Candidat (règle 2) | Le VIX apporte au niveau ce que les cours n'ont pas ; proposition de l'intégrer au niveau de l'hybride (décision de l'utilisateur) |
| Piste à 22 jours seulement | Le VIX aide à 1 mois, pas prouvé à 6 mois ; pourrait servir un risque « à court terme » affiché (à protocoler), pas le portefeuille semestriel |
| Piste à 126 jours sans réplication midcaps | Peut-être propre au S&P 500 ou à la période : non publié |
| t entre −2 et +2, MDE > 0,02 | Sans pouvoir de conclure : on ne sait pas, et les seules données publiques ne permettront pas de savoir à 6 mois |
| Placebo significatif | Le gain vient du degré de liberté, pas de l'anticipation : écarté |
| Coefficient du VIX instable ou de signe changeant selon les fenêtres | Relation non stable : écarté même si la moyenne est bonne |
| Pire en crise (règle 2 c) | Le VIX réagit trop tard ou trop fort aux chocs : écarté |

- **Limites** : un seul VIX pour tous les titres (pas de volatilité implicite par titre, payante) ; le bêta de 1 an peut changer en crise ;
  n effectif ≈ 36 à 126 jours ; les midcaps n'ont pas de composition historique (biais du survivant reconnu).
- **Additif du 20/11/2026, 14 h 10 UTC, AVANT tout code de HAR-X** (après le résultat du § 10, qui ne porte pas sur HAR-X) : le § 10 a mesuré les
  écarts minimaux détectables (MDE) entre B et HAR à chaque horizon : **0,039 à 5 jours, 0,108 à 22 jours, 0,273 à 63 jours, 0,200 à 126 jours**.
  Mon estimation a priori pour 22 jours (≈ 0,02 à 0,03) était donc **trop optimiste**. À court terme, la volatilité réalisée sur peu de jours est très
  bruitée, et la QLIKE l'est aussi. Nuance : le MDE dépend de l'écart entre les deux prévisions comparées. HAR-X ne diffère de HAR que par une
  variable : ses prévisions resteront très proches de celles de HAR, comme HAR × k au § 9 (MDE 0,051 à 126 jours, contre 0,20 pour B). On s'attend
  donc à un MDE de HAR-X nettement plus petit que celui de B, mais **non mesuré**. **Ajout au protocole** (aucune règle de décision modifiée) :
  **5 jours** devient un horizon de **constat** (le seul où le MDE mesuré est < 0,04), sans entrer dans la famille confirmatoire (126 et 22 jours).
  Le MDE de HAR-X sera rapporté à chaque horizon. Si à 126 et 22 jours il dépasse 0,03, l'essai sera déclaré « sans pouvoir de conclure »
  (§ 4.12, règle 2) quel que soit t.
  *Précision du 21/11/2026, avant tout code* : « quel que soit t » contredit la règle v2 n° 2, qui dit qu'un essai peu puissant « ne peut produire
  qu'une piste ». On applique la règle v2 : un horizon dont le MDE dépasse 0,03 ne peut être ni **candidat** ni **équivalent**, mais une **piste**
  (règle 1 du § 4.14) y reste possible. Si aucune piste n'apparaît, le verdict est « sans pouvoir de conclure ». Les autres règles sont inchangées.
  *Mise en œuvre* : la réplication sur le S&P MidCap 400 (règle 2 d) n'est calculée que si les règles 2 (a) à (c) sont réunies ; sinon elle ne
  changerait pas le verdict, et l'essai économise ~15 minutes de téléchargement.
  *Précision du 22/11/2026, 20 h 00 UTC, code écrit mais AVANT tout lancement et tout résultat* :
  (1) HAR et HAR-X sont ajustés sur les **mêmes lignes** du passé, celles où β̂ et le VIX existent. Seule la variable x les sépare.
  (2) **Défaut prévisible du placebo** (vu en test sur données simulées) : x = β̂² × VIX² porte **aussi le bêta**, une information propre au
  titre et tirée des cours. Le placebo (VIX d'un an plus tôt) garde ce bêta. Si le bêta seul aide, le placebo battra HAR et la règle 3
  écartera HAR-X **même si le VIX aide aussi**. La règle 3 reste appliquée **telle qu'écrite** (pas de changement de règle). On ajoute un
  **constat** : HAR-X contre son placebo (même bêta, VIX au bon moment ou un an trop tôt). C'est la mesure propre de l'apport du VIX.
  Lecture fixée à l'avance : placebo significatif **et** HAR-X nettement meilleur que son placebo (t ≤ −2) veut dire « le bêta aide, et le
  VIX semble aider en plus ». Cela reste écarté ici, mais c'est la question que tranche le § 4.15.
  (3) Nombre total d'essais pour `t_max_attendu` : **10** (8 jusqu'au § 9, plus le multi-horizon, plus HAR-X).
- **Résultats** : § 11.

### 4.15 Conseils externes (revue du 22/11/2026) et essai « HAR étendu » (protocole écrit AVANT tout code et tout résultat de HAR-X ; règles v2 du § 4.12)

**Revue des conseils reçus (Gemini, 22/11/2026), point par point, contre l'état du projet**

| Conseil | État chez Thésée | Décision |
|---|---|---|
| Cible = variance moyenne sur tout l'intervalle [t+1, t+h], pas un point isolé | **Déjà le cas** : `brut` = écart-type des rendements de t+1 à t+h, annualisé (`modele_risque.cible_risque`) | Rien à changer |
| Correction de Jensen si on modélise log(RV) | HAR travaille en variance (pas de log) ; seule la variante B (§ 8) travaillait en log, et elle est écartée | Rien à changer |
| Ridge / ElasticNet en panel | HAR est **déjà estimé en panel** (tous les titres ensemble). Avec ~300 000 lignes pour ~15 variables, une pénalité ne change presque rien | Moindres carrés gardés ; effets fixes de secteur **testés** (§ 4.15) |
| HAR étendu : retards 126 et 252 jours, semivariance négative, VIX, VRP, pente des taux, écart de crédit | Seul le VIX est protocolé (§ 4.14) | **Testé en un seul modèle** (§ 4.15) |
| VIX à 6 mois / 1 an (`^VIX6M`, `^VIX1Y`) | Séries qui commencent vers 2007-2008 : l'entraînement commence en 1998 | Écarté (historique trop court) ; `^VIX` seul |
| Écart de crédit à haut rendement (HY OAS, ICE) | FRED ne diffuse plus que ~3 ans d'historique de ces séries | Remplacé par `BAA10Y` (depuis 1986), déjà utilisé par le modèle de régime |
| GARCH-MIDAS | GARCH(1,1) a déjà perdu contre HAR (§ 6.1) ; la part « macro lente » est couverte par le crédit et la pente du § 4.15 | Non retenu |
| Changement de régime (Markov-Switching HAR, HMM) | Le modèle de régime de marché n'a pas battu le hasard (AUC 52 %) | Non retenu |
| Prévision itérée (pas journalier, puis itération jusqu'à h) | Résultats mitigés dans la littérature (Marcellino, Stock et Watson 2006) ; ajouterait un essai | Non retenu pour l'instant (pourrait être protocolé plus tard) |
| Horizon 252 jours | Le produit révise tous les 6 mois ; à 1 an, il n'y aurait que ~18 périodes indépendantes, donc encore moins de puissance qu'à 126 jours (MDE ≈ 0,2 pour B) | Non testé |
| Données point-in-time, normalisation dans le pli, walk-forward avec embargo = h | **Déjà le cas** (membres du S&P 500 à la date, ajustements sur le passé, embargo = horizon) ; FRED décalé d'un jour (publication) au § 4.15 | Rien à changer |
| QLIKE log σ̂² + σ²/σ̂² | Même perte à une constante près (la nôtre vaut 0 si la prévision est parfaite) : mêmes écarts, mêmes tests | Rien à changer |
| Diebold-Mariano avec Newey-West + correction de Harvey-Leybourne-Newbold | Chevauchement très fort (126 jours, une date par semaine) : Newey-West sous-estime alors l'erreur. On utilise **EWC + loi de Student** (Lazarus, Lu, Stock et Watson 2018), mieux calibré dans ce cas | Gardé |
| R² hors échantillon contre HAR, analyse calme / stress | Crises déjà rapportées | R² hors échantillon ajouté en **constat** |
| Refonte en modules (`src/models`, `backtest.py`…) | Les modules existants (`examen_risque`, `inference`, `experiences`) ont produit tous les résultats publiés ; les refondre maintenant romprait la reproductibilité | Reporté |

**Ce que ces conseils ne règlent pas** : le frein principal est la **puissance**, pas le choix du modèle. Il y a ~36 semestres indépendants
depuis 2008, et le MDE à 126 jours vaut 0,05 (modèles proches de HAR) à 0,20 (modèles éloignés). Tester cinq familles de modèles ajouterait
cinq essais (seuil plus haut, `t_max_attendu`) sans ajouter de données. D'où **un seul** modèle ci-dessous, qui regroupe les variables
proposées, et une décomposition pour savoir d'où viendrait un gain.

**Essai « HAR étendu »**
- **Question** : les cours passés au-delà de HAR (M1), puis l'information de marché tournée vers l'avenir ou macro (M2), améliorent-ils le
  niveau prévu à **126 jours** ?
- **Modèles** (moindres carrés sur le passé, en variance, cible `brut² / 252`, même garde-fou `v63 × 0,25`, aucun réglage) :
  - **HAR** : v1, v5, v22, v63.
  - **M1 = HAR + cours** : v126 et v252 (moyennes de r² sur 126 et 252 jours) ; semivariance négative sur 22 jours (moyenne de r² les jours
    de baisse ; version quotidienne de Patton et Sheppard 2015) ; `x_beta = β̂² × variance quotidienne du SPY sur 22 jours` (part « marché »
    vue par les cours) ; indicatrices de secteur (secteur actuel : limite reconnue).
  - **M2 = M1 + marché et macro** : `x_vix` du § 4.14 ; `credit × v63` et `pente × v63` (BAA10Y et T10Y2Y, FRED, valeur de la **veille**).
    La macro module ainsi le niveau propre de chaque titre. Le VRP n'est pas ajouté : β̂² × VRP = `x_vix − x_beta`, déjà combinaison des
    deux variables présentes.
- **Statistique primaire** (un seul test) : `d_t = QLIKE_M2 − QLIKE_HAR` par date, à 126 jours, `inference.rapport_dm`.
- **Règles de décision, fixées AVANT l'essai**
  1. **Piste** : t ≤ −2, et d moyen < 0 dans au moins 3 des 4 fenêtres.
  2. **Candidat** : (a) p unilatéral < 0,5 % ; (b) écart ≤ −0,01 ; (c) ratio de QLIKE M2 / HAR ≤ 1,10 en 2008-2009 **et** en 2020 ; (d) MDE ≤ 0,03 ;
     (e) réplication sur le S&P MidCap 400 avec t ≤ −2 (sans indicatrices de secteur, faute de secteurs ; calculée seulement si (a) à (d) tiennent).
  3. **Placebo** : M2 dont les seules variables de marché et macro (VIX, crédit, pente) sont **décalées de 252 jours**. Il garde la forme et les
     degrés de liberté de M2, mais l'information arrive au mauvais moment. **Règle** : le placebo ne doit pas battre M1 (t > −2). Sinon le gain
     de M2 sur M1 vient des degrés de liberté, pas de l'information : la part « marché et macro » est écartée. On garde alors au mieux M1,
     comme piste.
  4. **Pire que HAR** si t ≥ +2.
  5. **Constats** : M1 contre HAR et M2 contre M1 (DM), M2 contre son placebo, coefficients par fenêtre (signe stable ?), biais médian, IC,
     ratio par crise (dont 2022), R² hors échantillon par rapport à HAR (1 − MSE / MSE_HAR), `t_max_attendu` pour **11** essais.
  6. Un candidat est **proposé** au remplacement du niveau de l'hybride. Rien ne change dans l'appli sans décision écrite de l'utilisateur et PR séparée.
- **Puissance annoncée a priori** : M2 reste proche de HAR, donc on attend un MDE de l'ordre de 0,05 (comme HAR × k au § 9). La règle 2 (d)
  rend « candidat » improbable. L'issue la plus probable si les variables aident : une **piste**.
- **Lecture (à l'avance)**

| Observation | Conclusion |
|---|---|
| M1 bat HAR, M2 ne bat pas M1 | Les cours ont encore de l'information (retards longs, baisses, bêta) ; le marché et la macro n'ajoutent rien de visible |
| M2 bat M1, placebo ne bat pas M1 | Le VIX ou la macro apportent une vraie information d'avenir |
| Placebo bat M1 | Gain de degrés de liberté : part « marché et macro » écartée |
| Rien ne bat HAR, MDE > 0,03 | Sans pouvoir de conclure : HAR reste, et les données publiques ne permettent pas de trancher à 6 mois |
| Coefficients de signe changeant selon les fenêtres | Relation instable : écarté |

- **Limites** : secteur actuel (pas historique) ; semivariance quotidienne (pas intrajournalière) ; un seul VIX pour tous les titres ; FRED peut
  réviser `BAA10Y` (rare, données de marché) ; midcaps sans composition historique.
- **Résultats** : § 12.

### 4.16 Essai « Confirmation de HAR-X à 1 mois » (protocole écrit le 22/11/2026, AVANT tout code ; règles v2 du § 4.12)
- **Origine** : au § 11, HAR-X bat HAR à 22 jours (−8 % de QLIKE, t = −3,20, Holm < 0,5 %, 4 fenêtres sur 4, placebo propre). C'est une **piste** :
  le § 4.14 et sa grille demandent une confirmation sur des données jamais utilisées avant tout affichage. L'utilisateur veut un « risque du mois
  à venir » dans l'appli, s'il est confirmé.
- **Question** : le gain du VIX à 22 jours se retrouve-t-il sur des titres que le § 11 n'a jamais vus ?
- **Données** : **S&P MidCap 400** (`universe.get_sp400_tickers`), cours depuis 1998, sans composition historique (biais du survivant reconnu).
  Même code que le § 11 : `walk_forward_harx` (HAR et HAR-X ajustés sur les mêmes lignes, 4 fenêtres, embargo = horizon), `ajouter_x_vix`,
  bêta brut sur 1 an contre le SPY. Horizon **22 jours** seulement. Aucun réglage.
- **Multiplicité** : 12ᵉ essai de la famille « références » ; un seul test confirmatoire (les midcaps), donc pas de correction supplémentaire.
- **Règles de décision, fixées AVANT l'essai**
  1. **Confirmé** si, sur les midcaps à 22 jours, toutes ces conditions tiennent : (a) t ≤ −2 et écart moyen < 0 ;
     (b) d moyen < 0 dans au moins 3 des 4 fenêtres ; (c) placebo (VIX décalé de 252 jours) : t > −2 ; (d) coefficient du VIX de même signe dans les 4 fenêtres.
  2. Sinon : **non confirmé**. Rien n'est affiché dans l'appli, et le § 11 reste une piste.
  3. **Constats** (pas des conditions) : le même essai sur le S&P 500 (reproduction du § 11, sur des cours re-téléchargés) ; biais médian prévu / réel ;
     **couverture** : part des couples (titre, date) où la baisse réalisée sur 22 jours dépasse le « mauvais cas 5 % » de HAR-X (loi de Student à
     5 degrés, même loi que la projection de l'appli, rendement moyen supposé nul). Si cette part dépasse **7,5 %** (1,5 × 5 %, même seuil que la
     règle 5 de la PR #27), l'appli l'écrit à côté du chiffre.
  4. **Re-test mensuel** : l'essai rejoint les re-tests du laboratoire (le 2 de chaque mois). L'appli affiche le risque du mois seulement si le
     **dernier** verdict est « confirmé ».
- **Lecture (à l'avance)**

| Observation | Conclusion |
|---|---|
| Confirmé | Le VIX aide à 1 mois au-delà du S&P 500 : affichage du « risque du mois à venir », avec son test |
| Midcaps t entre −2 et 0 | Gain non retrouvé ailleurs : peut-être propre aux grandes valeurs ou à la période, pas d'affichage |
| Placebo significatif sur les midcaps | Gain de degrés de liberté : écarté |
| Couverture > 7,5 % | Affiché si confirmé, avec l'avertissement « le mauvais cas a été dépassé X % des mois » |

- **Limites** : midcaps sans composition historique ; un seul VIX pour tous ; le bêta des midcaps est estimé contre le SPY.
- **Résultats** : § 15.

### 4.17 Essai « Confirmation de HAR-X à 1 mois, données nettoyées » (protocole écrit le 22/11/2026, après le résultat du § 15 et AVANT tout code ; décision de l'utilisateur)
- **Origine** : la confirmation du § 4.16 est « non confirmée » (§ 15), mais **non informative**. Sur les midcaps, la QLIKE de HAR vaut 5,43, contre 0,36 sur
  le S&P 500, et le MDE vaut 3,77, contre ~0,03 pour l'effet attendu. Quelques cours aberrants dominent la perte. L'utilisateur demande un nouvel
  essai, avec un **nettoyage d'abord** et une normalisation seulement en second recours.
- **Honnêteté** : c'est un **13ᵉ essai compté**. La règle de nettoyage est écrite ici, avant tout code et avant de regarder les données nettoyées.
  Elle porte sur la **qualité des données**, pas sur le résultat, et s'applique à l'identique aux deux univers et à l'entraînement comme au test.
  Le résultat est **définitif** dans les deux sens : pas de 3ᵉ tentative.
- **Étape 1 — Nettoyage** : on retire un couple (titre, date) si (i) le cours de clôture à la date est < 5 $, ou (ii) un rendement quotidien du titre dépasse
  ±50 % entre t − 63 et t + 22 séances. Ces cas sont des titres en détresse, des cours aberrants ou des divisions mal ajustées. La part retirée est rapportée
  pour chaque univers.
- **Étape 2 — Normalisation (seulement si l'étape 1 reste non informative)** : elle est déclenchée **uniquement** si le MDE des midcaps après nettoyage
  dépasse **0,10**. C'est un critère de puissance, jamais le signe ou la valeur de t. La perte de chaque date devient alors la moyenne des QLIKE
  **winsorisées** aux centiles 1 % et 99 % des titres de cette date, pour HAR, HAR-X et le placebo. Une seule étape est retenue comme résultat : la
  dernière exécutée.
- **Règle de décision** (identique au § 4.16, sur les midcaps à 22 jours) : (a) t ≤ −2 et écart < 0 ; (b) d moyen < 0 dans ≥ 3 fenêtres sur 4 ;
  (c) placebo t > −2 ; (d) coefficient du VIX de même signe dans les 4 fenêtres. **Confirmé** : affichage du « risque du mois à venir ». **Sinon** :
  abandon définitif de cet affichage.
- **Constats** : reproduction sur le S&P 500 avec le même traitement ; couverture du mauvais cas 5 % ; biais médian ; part des données retirées ;
  étape retenue (1 ou 2).
- **Re-test mensuel** : cet essai remplace celui du § 4.16 dans les re-tests du laboratoire. L'appli suit son dernier verdict.
- **Résultats** : § 16.

### 4.18 Suivi en conditions réelles du risque du mois à venir (protocole écrit le 23/11/2026, AVANT tout code)
- **Pourquoi** : les §§ 15 et 16 jugent HAR-X sur le passé. La preuve la plus forte, ce sont des prévisions **enregistrées** au moment où elles sont faites,
  puis comparées à ce qui arrive : aucune donnée jugée n'a pu servir à l'ajustement. C'est la même idée que le suivi réel de l'IA à 6 mois (§ 6, `suivi_volatilite`).
- **Enregistrement** : une fois par semaine au plus, le serveur enregistre pour chaque titre publié la prévision HAR-X à 22 séances (`vol_harx`) **et**
  celle de HAR seul (`vol_har`). Les deux sont ajustées sur les mêmes lignes, et seule la variable VIX les sépare. Table `suivi_risque_mois`
  (date, titre, vol_harx, vol_har), lecture publique. Rien n'est jamais réécrit après coup.
- **Jugement** : seules les prévisions dont les 22 séances suivantes sont connues sont jugées. Volatilité réalisée des séances t+1 à t+22
  (`cible_risque`, comme au laboratoire). Par date, `d_t` = moyenne sur les titres de QLIKE(vol_harx) − QLIKE(vol_har). Test `inference.rapport_dm`, avec un
  chevauchement de 22/5 dates.
- **Règles de décision, fixées AVANT les données**
  1. Tant qu'il y a **moins de 26 dates jugées** (≈ 6 mois) : verdict « en attente », aucune conclusion.
  2. **t ≤ −2** : « HAR-X meilleur en conditions réelles ».
  3. **t ≥ +2** : « HAR-X moins bon en conditions réelles ». **Garde-fou** : le risque du mois à venir n'est plus publié, même si le re-test mensuel
     du laboratoire reste « confirmé ». Le réel prime sur le passé.
  4. Sinon : « pas de différence détectable » (on continue de publier tant que le laboratoire confirme).
- **Constats** (pas des conditions) : couverture du mauvais cas 5 % par titre (même calcul que § 4.16 : z de Student à 5 degrés, rendement moyen nul),
  biais médian, nombre de dates et de titres jugés, date du premier bilan possible.
- **Écart au plan initial, noté avant le code** : la couverture est mesurée **par titre**, comme au laboratoire, et non sur le portefeuille conseillé.
  Le portefeuille change à chaque révision et à chaque réglage de l'utilisateur, ce qui rendrait la mesure ambiguë.
- **Publication** : `model_runs`, kind `risque_mois_reel`. L'appli affiche la ligne « En conditions réelles » dans la carte « Face aux chocs ».

### 4.19 Essai « Le risque baissier se prévoit-il, et dit-il le sens ? » (protocole écrit le 23/11/2026, AVANT tout code)
- **Origine** : l'utilisateur veut savoir si la volatilité à venir sera plutôt « à la baisse » ou « à la hausse ». La volatilité ne dit pas le sens.
  Mais la **part baissière** du risque (semi-variance négative) se mesure. La littérature (Barndorff-Nielsen, Kinnebrock et Shephard 2010 ;
  Patton et Sheppard 2015) la trouve **persistante** et utile pour prévoir le niveau du risque. Elle ne la trouve pas utile pour prévoir le sens des prix.
- **Définition** : sur une fenêtre de jours, `part_baisse` = Σ r² des jours de baisse / Σ r² de tous les jours (0,5 = risque symétrique ; plus de 0,5 = le
  risque vient surtout des baisses). Rendements quotidiens de clôture, aucune estimation, aucun réglage.
- **Données** : membres du S&P 500 à chaque date, une date par semaine depuis 1999, mêmes données que l'examen (`preparer`). Passé : 126 séances avant t.
  Avenir : séances t+1 à t+h, h = **22** et **126**.
- **Tests** (4, famille corrigée par **Holm** à 5 %) : à chaque date, corrélation de rang entre titres (IC) entre la `part_baisse` passée et :
  - **A (persistance)** : la `part_baisse` future, à 22 et 126 jours ;
  - **B (sens)** : le rendement futur du titre relatif à la médiane du jour, à 22 et 126 jours.
  Moyenne des IC par date, `inference.rapport_dm` (EWC, chevauchement h/5 dates).
- **Règles de décision, fixées AVANT l'essai**
  1. **A, « le risque baissier persiste »** à un horizon si l'IC moyen > 0, p corrigé par Holm < 5 % **et** IC > 0 dans au moins 3 des 4 blocs de dates.
     Alors l'appli peut afficher la part baissière passée comme **indication** du risque baissier à venir, avec l'IC mesuré.
  2. **B, « il prévoit le sens »** à un horizon si |IC| > 0, p corrigé par Holm < 5 %, même signe dans au moins 3 des 4 blocs, **et IC ≥ 2 %** en valeur
     absolue (minimum économique : en dessous, l'avantage disparaît dans les frais). Sinon l'appli continue de dire que **le sens n'est pas prévisible**.
  3. **Placebo** : même calcul avec la `part_baisse` passée **mélangée entre titres** à chaque date. Son IC doit être non significatif (|t| < 2) pour A et B.
     Sinon : fuite ou artefact, essai écarté.
- **Constats** : marché seul (SPY), où la `part_baisse` passée est comparée au rendement futur du SPY à 126 jours. C'est un constat seulement : il y a environ 36 semestres
  indépendants, donc pas de puissance. Corrélation part passée / part future du portefeuille conseillé si disponible. `t_max_attendu` pour 15 essais.
- **Lecture (à l'avance)**

| Observation | Conclusion |
|---|---|
| A oui, B non | Résultat attendu : un titre dont le risque vient des baisses le reste un peu, mais on ne sait pas s'il va monter ou baisser |
| A oui, B oui | Indice d'une prime (ou d'une décote) liée au risque baissier ; à confirmer sur les midcaps avant tout usage pour choisir des titres |
| A non | La répartition hausse / baisse du risque passé n'informe pas sur l'avenir : l'appli la montre comme une mesure du passé, sans plus |
| Placebo significatif | Artefact : écarté |

- **Limites** : rendements de clôture (pas intrajournaliers) ; secteur et taille non contrôlés (constat seulement) ; survivants des midcaps non utilisés ici.
- **Résultats** : § 17.


### 4.20 Fidélité laboratoire / production de la prévision de volatilité (écrit le 24/11/2026, avant le code ; correction, pas un essai)
- **Constat de la revue de code** : la prévision publiée ne passait pas les mêmes données au modèle que le laboratoire qui l'a validé.
  1. **Classement des titres** : au laboratoire, chaque caractéristique est un rang **parmi les membres du S&P 500 du jour**
     (`membres_a_date`). En production, le jour de la prévision, le rang était calculé **parmi tout l'univers de l'appli** (S&P 500,
     Nasdaq-100 hors S&P 500, ETF sectoriels). Les ETF (diversifiés, donc calmes) décalaient ainsi les rangs de tous les titres.
  2. **Date des caractéristiques** : le modèle classait les titres avec la dernière date **échantillonnée** (une par semaine), jusqu'à 4 séances
     avant le dernier cours, alors que les niveaux HAR étaient ceux du dernier jour.
- **Correction** (aucune nouvelle information, aucun réglage) :
  1. Caractéristiques calculées **au dernier jour de cours**.
  2. **Membres du S&P 500 du jour** : rangs recalculés parmi eux seuls, comme au laboratoire. **Autres actions** (Nasdaq-100 hors S&P 500) : rang
     = place de leur valeur parmi les membres (aucune ne déplace celui des membres). **ETF** : pas de classement par l'IA (elle n'a appris que sur
     des actions) ; leur niveau est celui de HAR (ou la volatilité 3 mois si l'IA seule est publiée).
  3. Rang → niveau : quantile des niveaux **des membres** (la population sur laquelle le rang est défini).
- **Ce qui ne change pas** : le modèle, ses réglages, ses données d'entraînement, le laboratoire. Les verdicts passés restent valables : ils portaient
  déjà sur la version « membres du jour ».

### 4.21 Audit des biais de la prévision de risque (protocole écrit le 24/11/2026, AVANT tout code ; constats, aucun essai compté)
- **Origine** : l'utilisateur veut vérifier que l'IA de risque n'est pas biaisée. Un biais de niveau **par type de titre** a une conséquence directe :
  Markowitz **favorise** les titres dont le risque est sous-estimé. Le § 6 a déjà mesuré l'IC par secteur et par taille, et le biais médian global ;
  il manquait la **calibration par groupe** (celle qui compte pour le portefeuille) et sa stabilité dans le temps.
- **Données** : le walk-forward de l'examen (`walk_forward`, 4 fenêtres de test depuis 2008), mêmes titres et mêmes dates que `examen_hybride`.
  Prévision jugée : **l'hybride publié** (ordre de l'IA, niveau HAR), et HAR seul pour comparaison.
- **Mesures, par groupe** (secteur actuel ; quintiles de taille `liquidite`, de bêta `beta_1a`, de volatilité passée `vol_3m` ; année) :
  1. **Rapport de variance** = moyenne(σ prévue²) / moyenne(σ réalisée²) : la calibration **en moyenne**, celle que Markowitz utilise
     (1 = juste ; < 1 = risque sous-estimé). Aussi : biais médian de σ (constat seulement, car asymétrie attendue, § 9), part de sous-estimations,
     QLIKE de l'hybride et de HAR.
  2. **IC dans le groupe** (titres du groupe classés entre eux) : l'IA classe-t-elle bien **à l'intérieur** d'un secteur, ou seulement d'un secteur à l'autre ?
  3. Le rapport de variance **par fenêtre de test** (4 fenêtres), pour la stabilité.
- **Alertes, fixées AVANT l'audit** (ce ne sont pas des décisions) :
  - **Sous-estimation persistante** d'un groupe : rapport de variance < **0,85** dans au moins **3 des 4 fenêtres**.
  - **Surestimation persistante** : rapport > **1,25** dans au moins 3 des 4 fenêtres.
  - **Classement creux** : IC dans le groupe de l'IA **inférieur** à celui de HAR dans au moins 3 des 4 fenêtres.
  Une alerte ne change rien à l'appli : elle déclenche la **proposition** d'un essai de correction (protocole à écrire, accord de l'utilisateur).
- **Constats complémentaires** :
  - **Biais du survivant** : par année, part des membres du S&P 500 de la date pour lesquels Yahoo fournit un cours (les titres disparus manquent).
  - **IC dans les secteurs** (moyenne des IC calculés secteur par secteur) contre IC global, pour l'IA et HAR.
- **Fréquence** : chaque mois avec le re-test (`experiences.yml`), pour une surveillance continue.
- **Limites** : secteur **actuel** des titres (pas celui de l'époque) ; titres disparus absents (mesuré par le constat ci-dessus) ; seuils d'alerte
  choisis à l'avance mais sans test de significativité (constats).
- **Résultats** : § 18.


### 4.22 Membres historiques retrouvés : moins de biais du survivant au laboratoire (protocole écrit le 24/11/2026, AVANT tout code ; correction de données)
- **Constat (§ 18)** : le laboratoire ne téléchargeait que les titres de l'univers **actuel**. Filtrer « membres de la date » n'y change rien : un titre
  sorti de l'indice (racheté, rétrogradé, failli) n'était jamais dans les données. Part des membres de l'époque présents : 48 % en 2008, 60 % en 2014,
  72 % en 2018, 97 % en 2026. Les titres absents sont justement ceux qui ont mal fini, souvent les plus risqués.
- **Correction** : le laboratoire télécharge aussi **tous les titres ayant appartenu au S&P 500** (`data/sp500_historique.csv`, 737 symboles sortis).
  Yahoo ne fournit que ceux encore cotés sous le même symbole (rétrogradés, encore indépendants) ; les faillis et rachetés restent absents.
  Tous les examens d'un lot (`lancer_examen`) utilisent ces données : walk-forward, hybride, IA contre HAR, audit, backtests.
- **Garde-fou contre les symboles réattribués** (un symbole sorti peut avoir été repris par une autre société) : un titre n'est gardé à une date que
  s'il a un cours **au moins 80 % des séances** de son année d'appartenance précédente ; les séries qui démarrent après la sortie de l'indice sont ainsi
  écartées d'elles-mêmes (aucune donnée pendant l'appartenance).
- **Règles, fixées AVANT de voir les résultats** :
  1. Les décisions de publication restent celles des examens existants (`examen_hybride`, `examen_ia_contre_har`, règles des §§ 4.8 et 4.9), désormais
     calculées sur les données corrigées. **Si une décision change**, la nouvelle s'applique (c'est la plus honnête), et l'appli suit au passage suivant.
  2. Constats : couverture du survivant avant / après, par année ; IC et QLIKE de l'IA et de HAR avant / après ; alertes de l'audit avant / après.
- **Production** : la prévision publiée reste entraînée sur l'univers actuel (télécharger 1 200 titres trois fois par jour est trop lourd). Si les
  constats montrent un écart d'IC de l'IA > 0,02 entre les deux jeux de données, un entraînement hebdomadaire sur les membres historiques sera proposé.
- **Limites** : faillis et rachetés absents de Yahoo (biais résiduel, mesuré) ; secteur inconnu des titres sortis (groupe « ? » dans l'audit).
- **Résultats** : § 19.


### 4.23 Essai « HAR relatif au titre » (protocole écrit le 24/11/2026, AVANT tout code ; accord de l'utilisateur du 24/11/2026)
- **Origine** : § 18.1 et § 19.3 : le niveau HAR **surestime** le risque des titres calmes de façon persistante (9 alertes, aucune sous-estimation).
  Cause probable : HAR est estimé en commun pour tous les titres ; sa constante tire chaque titre vers le risque **moyen** du marché.
- **Méthode** : on divise tout par le risque habituel du titre, `L` = variance quotidienne moyenne des 252 séances passées (connue à t) :
  σ²_futur / L = c + b1·v1/L + b5·v5/L + b22·v22/L + b63·v63/L, puis prévision = L × (…). Moindres carrés sur le passé seulement (mêmes fenêtres que
  `walk_forward`), même plancher que HAR (0,25 × v63). La constante ramène désormais chaque titre vers **son propre** risque habituel. Aucun réglage.
- **Données** : celles de l'examen (§ 4.22 : univers actuel + anciens membres), horizon 126 jours, 4 fenêtres de test depuis 2008.
- **Règles de décision, fixées AVANT l'essai** (16e essai de la famille « références » ; d = QLIKE(HAR relatif) − QLIKE(HAR), < 0 : relatif meilleur) :
  1. **Niveau** : d moyen < 0 et p unilatéral (`inference.rapport_dm`, EWC) **< 0,05 / 16**.
  2. **Crises** : QLIKE(relatif) / QLIKE(HAR) ≤ **1,10** pour chacune des crises 2008, 2020 et 2022 (la sous-estimation en crise est le risque à éviter).
  3. **Stabilité** : relatif meilleur dans au moins **3 des 4** fenêtres.
  4. **Biais** (audit du § 4.21 appliqué au relatif) : **moins** d'alertes de surestimation que HAR, et **aucune** alerte de sous-estimation.
  5. **Placebo** : même calcul avec `L` d'un **autre** titre tiré au hasard à chaque date. Il ne doit pas battre HAR (t > −2) : sinon le gain viendrait
     d'une simple remise à l'échelle, pas du risque propre à chaque titre.
- **Si les 5 règles tiennent** : HAR relatif remplace HAR comme niveau de l'hybride et de « HAR seul », par une PR dédiée. Sinon, rien ne change.
- **Constats** : rapport de variance par groupe et par fenêtre (relatif contre HAR), biais médian, part de sous-estimations, coefficients par fenêtre,
  QLIKE de l'hybride construit sur le relatif.
- **Limites** : un titre récent n'a pas 252 séances (il sort de l'échantillon, comme pour les autres caractéristiques) ; secteur inconnu des anciens membres.

### 4.24 Essai « IA plus informée » (protocole écrit le 24/11/2026, AVANT tout code ; accord de l'utilisateur du 24/11/2026)
- **Origine** : l'IA classe mieux que HAR (§ 19.2), mais ne voit pas les volatilités **récentes** que HAR utilise (1 jour, 1 semaine, 1 mois), ni la
  **part baissière** du risque, que le § 17 a trouvée **persistante**.
- **Méthode** : même modèle, mêmes réglages candidats, même choix du réglage sur le passé, mêmes fenêtres. Quatre caractéristiques ajoutées, en rang du
  jour parmi les membres : `vol_1j` (|rendement| du dernier jour), `vol_1s` (5 séances), `vol_1m` (22 séances), `part_baisse` (126 séances, § 4.19).
- **Mesure** : à chaque date, IC (IA+) − IC (IA actuelle) sur la volatilité réalisée à 126 jours.
- **Règles de décision, fixées AVANT l'essai** (6e essai de la famille « classement » : seuil `seuil_t(n_effectif, 6)`) :
  1. **Preuve** : t de l'écart moyen ≥ seuil corrigé.
  2. **Taille** : écart moyen ≥ **0,005** (en dessous, le portefeuille ne change presque pas) **et** positif dans au moins **3 des 4** fenêtres.
  3. **Placebo** : les 4 caractéristiques **mélangées entre titres** à chaque date ; l'écart doit rester non significatif (|t| < 2).
- **Si les 3 règles tiennent** : la production et le re-test mensuel passent aux nouvelles caractéristiques, par une PR dédiée. Sinon, rien ne change.
- **Constats** : importance des nouvelles caractéristiques, IC par fenêtre, IC dans les secteurs, effet sur l'hybride (QLIKE, IC).
- **Limites** : rendements de clôture ; `vol_1j` très bruitée (gardée car le modèle peut l'ignorer).


### 4.25 Essai « HAR relatif protégé en crise » (protocole écrit le 25/11/2026, AVANT tout code ; accord de l'utilisateur du 25/11/2026)
- **Origine** : § 20.1. Le HAR relatif corrige la surestimation des titres calmes, mais réagit trop lentement aux chocs (Covid : QLIKE × 1,72).
  **Attention** : cette variante est proposée **après** avoir vu ce résultat. Elle est donc jugée avec la même sévérité, et son seuil compte l'essai.
- **Méthode** : niveau = HAR relatif, **sauf en cas de choc** sur le titre, où l'on prend le **plus élevé** du HAR relatif et de HAR.
  **Choc** : variance du dernier mois (`v22`) > **2 ×** le risque habituel du titre (`L`, 252 séances), soit une volatilité récente > 1,41 × l'habituelle.
  Le seuil de 2 est fixé ici, sans réglage. Tout le reste est identique au § 4.23 (mêmes données, fenêtres, coefficients estimés sur le passé).
- **Règles de décision, fixées AVANT l'essai** : les **5 règles du § 4.23**, avec un seuil de niveau corrigé pour **17** essais
  (p unilatéral < 0,05 / 17). Le placebo mélange `L` entre titres, puis applique la même protection.
- **Si les 5 règles tiennent** : il remplace HAR comme niveau publié, par une PR dédiée. Sinon, rien ne change.
- **Constats** : part des prévisions en mode « choc », QLIKE par crise, alertes de l'audit, hybride construit sur ce niveau.

### 4.26 Essai « IA + climat de marché » (protocole écrit le 25/11/2026, AVANT tout code ; accord de l'utilisateur du 25/11/2026)
- **Origine** : HAR-X (§ 16) a montré que le VIX aide à prévoir le **niveau** du risque à 1 mois. On teste s'il aide aussi l'**ordre** des titres à 6 mois.
- **Pourquoi pas VIX × bêta²** : à une date donnée le VIX est le même pour tous les titres, donc le rang de VIX × bêta² est celui du bêta, déjà connu
  de l'IA. On donne plutôt le **contexte du jour**, identique pour tous les titres de la date : `x_ln_vix` (log du VIX) et `x_vix_rel` (VIX / sa
  moyenne des 252 séances). Le modèle peut alors apprendre que l'ordre des risques ne dépend pas des mêmes signaux en marché calme et en marché nerveux.
  Un modèle linéaire ne peut pas s'en servir (un même décalage pour tous les titres ne change pas l'ordre) ; XGBoost peut.
- **Mesure** : à chaque date, IC (IA + climat) − IC (IA actuelle), comme au § 4.24.
- **Règles de décision, fixées AVANT l'essai** (7e essai de la famille « classement » : `seuil_t(n_effectif, 7)`) :
  1. **Preuve** : t de l'écart moyen ≥ seuil corrigé.
  2. **Taille** : écart moyen ≥ **0,005**, positif dans au moins **3 des 4** fenêtres.
  3. **Placebo** : le **vrai VIX, un an trop tôt** (252 séances), comme au § 4.14 ; l'écart doit rester non significatif (|t| < 2).
- **Si les 3 règles tiennent** : la production et le re-test mensuel passent à ces caractéristiques, par une PR dédiée. Sinon, rien ne change.
- **Constats** : importance des deux variables, réglages choisis, IC par fenêtre.


### 4.27 Audit des quatre autres modèles (protocole écrit le 26/11/2026, AVANT tout code ; demande de l'utilisateur ; constats et corrections, aucun nouvel essai)
- **Modèles concernés** : (1) le **modèle de rendement publié** (classement des titres à 1 mois, 6 mois et 1 an, `scores_horizon`) ;
  (2) l'**ensemble** XGBoost + linéaire (algorithme 3) ; (3) le **CNN** sur la forme des courbes (algorithme 4) ; (4) le **régime de marché**
  (probabilité d'une baisse du S&P 500 de plus de 10 % en 6 mois, algorithme 2, logistique et XGBoost). Mêmes contrôles que l'IA de risque (§§ 4.20-4.22).
- **A. Biais du survivant (§ 4.22)** : les modèles (1) à (3) sont réévalués sur l'univers actuel **et les anciens membres** du S&P 500, avec le même
  garde-fou de couverture. Horizons : (1) 1 mois, 6 mois, 1 an ; (2) 6 mois et 1 an ; (3) 6 mois seulement (coût de calcul).
  Le verdict est recalculé avec **les mêmes règles** qu'avant (`verdict_labo` : IC > 3 %, ≥ 8 périodes, t > seuil corrigé) et comparé au dernier verdict.
  Le régime (4) porte sur le seul S&P 500 : pas de biais du survivant.
- **B. Comptage des essais** : la famille « rendement » comptait aussi les examens de l'IA de risque (`examen_*`), ce qui relevait son seuil.
  **Correction** : désormais seuls les essais de rendement (`EXPERIENCES`, CNN) × horizons sont comptés. L'audit rapporte le verdict avec **les deux**
  comptages ; la correction s'applique aux essais futurs.
- **C. Placebo (fuite)** : (1) à 6 mois, (2) et (3) à 6 mois : cible **mélangée entre titres** à chaque date ; l'IC doit être non significatif (|t| < 2).
  (4) : les indicateurs décalés de **12 mois** ; le gain de log-loss doit être non significatif (t < 2). Sinon : **fuite suspectée**, le modèle est
  retiré de l'appli jusqu'à explication.
- **D. Biais par groupe** ((1) à (3)) : IC par secteur, quintile de taille, de bêta, de volatilité passée et par année. **Alerte « signal concentré »**
  si l'IC du quintile des plus petites capitalisations dépasse **2 fois** l'IC global alors que celui des plus grandes est ≤ 0 (les petites sont les
  plus touchées par le biais du survivant résiduel).
- **E. Calibration du régime** (4) : score de Brier contre celui du taux de base ; fréquence observée par quintile de probabilité prévue ; AUC **sans
  2008-2009** (alerte si < 0,55 : le résultat reposerait sur une seule crise).
- **F. Fidélité laboratoire / production** (1) : même correction qu'au § 4.20 pour les scores publiés (caractéristiques au dernier jour de cours,
  rangs parmi les membres du jour, autres titres placés parmi eux).
- **Ce qui peut changer dans l'appli** : seulement en cas de fuite suspectée (C), ou si un verdict change (A). La correction F s'applique dans tous les cas.
- **Résultats** : § 22.


### 4.28 Rentabilités dividendes compris (protocole écrit le 26/11/2026, AVANT tout code ; correction de données, pas un essai)
- **Constat (§ 23)** : toutes les rentabilités venaient du cours de clôture Yahoo, ajusté des divisions mais **pas des dividendes**
  (`auto_adjust=False`). Une action qui verse 3 à 4 % par an paraissait sous-performer d'autant : la cible des modèles de rendement était biaisée
  contre les secteurs à dividende, et les rendements du portefeuille (part historique de `mu`, backtests) étaient sous-estimés.
- **Correction** : on garde aussi le cours **ajusté des dividendes** (`Adj Close`) et on l'utilise pour toutes les **rentabilités** :
  1. cibles des modèles de rendement (`modele_horizon.cible`, CNN) ;
  2. rendements du portefeuille : `portefeuille._matrice_rendements` (donc `mu_hist`, covariance et `stats_portefeuille`) ;
  3. rendements réalisés des backtests (`backtest_risque` : `backtest`, `backtest_reel`, marge).
- **Ce qui ne change pas** : les **volatilités** et les caractéristiques des modèles restent calculées sur le cours de clôture. Un dividende pèse peu
  sur la volatilité, et changer les caractéristiques ferait un nouveau modèle. Le cours affiché dans l'appli reste le cours coté.
- **Stockage** : le cron télécharge tout l'historique à chaque passage et calcule en mémoire. Le cours ajusté n'est **pas** écrit dans Supabase :
  pas de migration de la base. Repli sur le cours de clôture si Yahoo ne le fournit pas.
- **Ensuite** : relancer `audit_rendement`, `audit_ensemble`, `examen_ia_contre_har`, `examen_marge` et `examen_audit_biais`, puis comparer avant et
  après (§ 24). Les verdicts sont recalculés avec les règles existantes.


### 4.29 Re-test mensuel aligné et allègement des calculs (écrit le 26/11/2026, avant le code ; corrections et rangement, aucun essai)
- **Re-test mensuel de l'IA de risque (§ 23.4, étape 2)** : `risque_volatilite` décide si la prévision est publiée (`publish.source_volatilite`).
  Il tournait sur l'univers **actuel** seulement, alors que l'examen inclut les anciens membres (§ 4.22). Désormais, la famille « risque » du
  laboratoire utilise l'univers actuel **et** les anciens membres, avec le garde-fou de couverture (80 %). Mêmes règles de verdict qu'avant.
  Les autres familles gardent leurs données.
- **Modèles de rendement en production (étape 3)** : ils étaient réentraînés à chaque passage du cron (3 fois par jour, 3 horizons), alors que
  l'appli n'en affiche que la carte (hypothèse non probante, § 22). Ils sont désormais réentraînés **une fois par semaine**, comme les comptes SEC.
  Le lancement manuel « Recharger les comptes SEC » force aussi ce réentraînement.
- **CNN et régime de marché (étape 3)** : ils ne sont plus lancés par défaut (`EXPERIENCES=toutes`) et PyTorch n'est plus installé dans les
  workflows. Le code et les tests sont gardés. Pour les relancer, il faut les nommer explicitement ; PyTorch s'installe alors seulement pour le CNN.
  Raison : § 22.4 et § 22.5 (aucun signal, coût de calcul).


### 4.30 Vérification de la marge de « Je limite le risque » (protocole écrit le 26/11/2026, AVANT tout code ; constat, aucun essai)
- **Origine (§ 24.3)** : avec les anciens membres, la marge apprise passe de 0,89 à 0,70 (mesure IA + HAR, limite 15 %), et la volatilité réelle du
  portefeuille « limite 15 % » du backtest de 19 % à 27 %. Il faut savoir si cela vient de **vrais krachs** de titres sortis de l'indice, ou de
  **cours erronés** sur d'anciens symboles.
- **Trois calculs de la marge**, identiques à `examen_marge` (mêmes portefeuilles, révision 6 mois, dividendes compris) :
  - (a) **actuel** : univers actuel + anciens membres ;
  - (b) **survivants** : univers actuel seulement (isole l'effet des anciens membres) ;
  - (c) **nettoyé** : comme (a), sans les **pics aberrants**.
- **Pic aberrant** (signature d'une erreur de cours, fixée ici) : un rendement quotidien de plus de **50 %** en valeur absolue, **effacé à 80 %
  au moins dans les 5 séances suivantes**. Les séances du pic sont retirées. Un vrai krach (faillite, chute durable) ne revient pas aussi vite :
  il reste dans les données.
- **Règle de décision, fixée AVANT le calcul** : si la marge nettoyée (c) dépasse la marge actuelle (a) de **plus de 0,05** (mesure IA + HAR,
  limite 15 %), les erreurs de cours pèsent : le nettoyage devient la règle de `examen_marge` (et des backtests), par une PR, et la marge
  publiée est recalculée. Sinon, la baisse est réelle et la marge de 0,70 reste.
- **Constats** : marges et part des semestres tenus par source et par limite ; volatilité et rendement réels des portefeuilles « limite 15 % »
  et « meilleur ratio » ; nombre de pics trouvés et titres concernés. Ce calcul n'écrit **pas** la marge publiée.
- **Résultats** : § 25.


### 4.31 Confirmation de l'ensemble sur le S&P MidCap 400 (protocole écrit le 26/11/2026, AVANT tout code ; **un essai compté**, le 17e)
- **Pourquoi** : l'ensemble XGBoost + linéaire est le seul modèle de rendement qui approche du seuil (§ 24.2 : 6 mois, IC 4,3 %, t = 2,47 contre
  3,25). Ajouter des variantes serait du sur-ajustement (§ 23.2, point 5). La seule façon honnête de gagner en puissance est d'appliquer la
  **même recette** à des titres **jamais utilisés**, comme pour HAR-X (§ 4.16-4.17).
- **Univers** : membres actuels du S&P MidCap 400 (`universe.get_sp400_tickers`), **sans** aucun titre qui est ou a été membre du S&P 500
  (fichier de composition) : ces titres n'ont jamais servi à juger l'ensemble. Secteurs : ceux de la liste du S&P 400 (même nomenclature GICS).
- **Modèle, appliqué tel quel** : configuration `ensemble` forcée (pas de sélection), cible alpha sectoriel, caractéristiques de cours et comptes SEC,
  mêmes réglages, même validation glissante avec embargo, rentabilités **dividendes compris** (§ 4.28), garde-fou de couverture 80 % (§ 4.22).
  Le modèle est réentraîné sur les midcaps (c'est la recette qui est testée, pas les poids appris sur le S&P 500). Indice de référence inchangé.
- **Un seul horizon, un seul essai** : **6 mois**. C'est l'horizon qui offre le plus de périodes indépendantes (un an n'en a que la moitié).
  L'essai compte dans la famille « rendement » : **17 essais**, seuil t corrigé `seuil_t(n_effectif, 17)`.
- **Règle de décision, fixée AVANT le calcul** : **confirmé** si, à la fois :
  1. IC moyen > 3 % ;
  2. au moins `MIN_PERIODES_SIGNAL` périodes indépendantes ;
  3. t > seuil corrigé pour 17 essais ;
  4. placebo (cible mélangée entre titres à chaque date) avec |t| < 2. Sinon, une fuite est suspectée et l'essai est invalide.

  Sinon : **non confirmé**.
- **Limite connue** : il n'existe pas d'historique gratuit de la composition du S&P 400. Seuls ses membres **actuels** sont testés, donc biais du
  survivant, dans un sens inconnu pour un classement : les titres sortis par le bas (faillites) manquent, ceux montés dans le S&P 500 aussi.
  Il est signalé dans le résultat ; la règle de décision ne change pas.
- **Constats (non décisifs)** : IC par groupe (taille, secteur, bêta, volatilité, année), alerte de concentration sur les petites (§ 4.27 D),
  couverture des comptes SEC, IC et t de l'ensemble au S&P 500 rappelés pour comparaison.
- **Un seul passage** : l'essai est lancé une fois, en le nommant (`confirmation_ensemble_midcap`), jamais par la liste par défaut. Si une ligne
  existe déjà dans `experiences`, le laboratoire refuse de le relancer. Si les comptes SEC ou la liste du S&P 400 sont indisponibles, rien n'est
  écrit : l'essai n'a pas eu lieu, et il peut être relancé.
- **Conséquences** :
  - **confirmé** : l'ensemble devient le classement de rendement publié, présenté avec sa preuve (PR séparée, à documenter) ;
  - **non confirmé** : la recherche sur le rendement est **close**. Aucune nouvelle variante ; le modèle publié reste une hypothèse affichée comme
    telle, et le CAPM reste le seul rendement utilisé par le portefeuille.
- **Résultats** : § 26.


### 4.32 Correction de Holm dans les familles « rendement » et « risque » (écrit le 27/11/2026, AVANT le code ; changement de règle, aucun essai)
- **Décision de l'utilisateur (27/11/2026)** : remplacer Bonferroni par Holm. Si un re-test rend un essai significatif, on le verra.
- **Champ** : familles « rendement » (variantes de `EXPERIENCES`, CNN, confirmation) et « risque » (`EXPERIENCES_RISQUE`), dont le nombre d'essais
  augmente. Les examens et les backtests gardent leurs règles et leur nombre d'essais fixés à l'avance.
- **Procédure, à chaque passage du laboratoire** :
  - pour chaque famille, on réunit le **dernier** résultat de chaque essai (nom × horizon) : ceux du passage en cours, et ceux des passages
    précédents pour les essais non relancés ;
  - p-value unilatérale de Student à partir de t et du nombre de périodes indépendantes ;
  - les essais sont classés du plus petit p au plus grand. Le k-ième (k = 1, 2, …) doit dépasser `seuil_t(n_effectif, n − k + 1)`, avec n le
    nombre d'essais de la famille ;
  - au **premier échec**, tous les suivants sont non significatifs, même si leur t dépasse leur propre seuil ;
  - un essai sans t, ou déclaré contaminé (la confirmation sur les midcaps, § 26), **compte dans n** mais ne peut pas être significatif. Il ne
    fait donc pas baisser le seuil des autres.
- **Verdict** : inchangé par ailleurs (IC > 3 % et au moins 8 périodes pour le rendement ; gain > `GAIN_MIN` pour le risque), avec
  « significatif selon Holm » à la place de « t > seuil de Bonferroni ».
- **Ce qui est enregistré** : `seuil_t_global` reçoit le seuil de Holm. Les diagnostics gardent le rang, le seuil de Bonferroni et le drapeau
  « significatif ».
- **Propriétés** :
  - le seuil de Holm n'est jamais plus haut que celui de Bonferroni. Un verdict ne peut donc que s'améliorer, à risque global identique (5 %) ;
  - le premier rang a exactement le seuil de Bonferroni ;
  - l'ordre de passage des essais ne compte plus.
- **Effet attendu** (calculé au § 27) : une seule variante change, « IA de volatilité avec les comptes SEC, 1 an », qui n'est pas publiée.
  Rien de visible dans l'appli. Le garde-fou de publication de l'IA de risque lit toujours le verdict de `risque_volatilite` à 6 mois.


### 4.33 Le Monte Carlo de l'appli dit-il vrai ? Vérification et deux corrections (protocole écrit le 29/11/2026, AVANT tout code ; réglage d'un outil, aucun essai de prévision)
- **Origine** : question de l'utilisateur sur les processus stochastiques (Heston, Merton). Deux défauts possibles du Monte Carlo de l'appli :
  - la volatilité est **fixe** sur toute la durée, alors qu'en réalité les périodes agitées durent (idée de Heston) ;
  - il tire ses journées dans la **seule dernière année** : si elle a été calme, les krachs n'y figurent pas (idée de Merton).
- **Mesure** : backtest de l'appli depuis 2006, source « hybride », portefeuilles « meilleur ratio » et « limite 15 % », révisés toutes les
  4 semaines, rentabilités dividendes compris.
  - À chaque date, le portefeuille est gardé tel quel. On simule 1 000 trajectoires **comme l'appli** et on note où tombe le résultat réel
    parmi les trajectoires (rang entre 0 et 1).
  - Horizons : **6 mois, 1 an, 3 ans**.
  - Si le Monte Carlo dit vrai, le résultat réel tombe dans la bande 5 %-95 % **90 % du temps**, et dans la bande 25 %-75 % 50 % du temps.
- **Trois versions, fixées ici** (même tendance : la rentabilité de long terme supposée ; même volatilité visée : le risque prévu) :
  - **A, actuelle** : journées tirées au hasard dans la dernière année du portefeuille, recentrées et ramenées au risque prévu ;
  - **B, long historique par blocs** : blocs de 21 jours consécutifs tirés dans tout l'historique du portefeuille disponible à la date
    (krachs compris, avec leurs enchaînements), ramenés en moyenne au risque prévu ;
  - **C, volatilité variable** (type GJR-GARCH, simulation historique filtrée) :
    - variance du jour = ω + 0,03 × choc² + 0,09 × choc² si le choc est une baisse + 0,90 × variance de la veille ;
    - variance de long terme = risque prévu² ; départ à ce niveau ;
    - chocs tirés dans la dernière année, standardisés ;
    - paramètres **fixés, pas ajustés** : persistance 0,975, effet de levier (les baisses font monter la volatilité, comme le ρ de Heston).
- **Règle de décision, fixée AVANT le calcul** (critère principal : bande 5 %-95 % à **1 an**, moyenne des deux portefeuilles) :
  - si A est déjà entre 85 % et 95 %, **A reste** ;
  - sinon, on adopte la version (B ou C) qui rapproche le plus la couverture de 90 %, à condition de gagner **au moins 5 points**. À écart égal,
    B, plus simple ;
  - sinon, A reste, et l'appli signale que la bande est trop étroite (ou trop large) de tant de points.
- **Constats rapportés** : couvertures 90 % et 50 % pour les trois horizons, part des résultats sous la bande (trop optimiste) et au-dessus,
  nombre de dates et nombre de périodes indépendantes (dates qui se chevauchent).
- **Si une version est adoptée** : elle est portée dans l'appli par une PR séparée, documentée. Ce calcul n'écrit rien dans l'appli.
- **Résultats** : § 33.


### 4.34 Poche sans risque dans « Je limite le risque » (écrit le 04/12/2026, AVANT le code ; règle de construction, aucun essai)
- **Constat** : 100 % du montant va en actions. Avec 12 titres au plus, le portefeuille le plus calme possible a un risque d'environ 11 %, ce qui
  correspond à une limite d'environ 16 % avec la marge (zone hachurée, § 31). En dessous, l'appli ne pouvait plus rien faire.
- **Règle** (séparation de Tobin, appliquée seulement là où elle manque) : en mode « Je limite le risque », si le risque visé (limite × marge)
  est **sous** celui du portefeuille d'actions le plus calme (σ_min), l'appli place :
  - la part x = risque visé ÷ σ_min dans ce portefeuille d'actions le plus calme ;
  - le reste (1 − x) dans une **poche sans risque en euros** (livret A, fonds euros, ETF monétaire), au rendement r_poche.
- **Pourquoi le portefeuille le plus calme, et pas celui au meilleur ratio** : il ne dépend que du risque, qui se prévoit (§ 24), et non de
  l'hypothèse de rentabilité (§ 29). La théorie mélangerait le portefeuille au meilleur ratio, mais ce ratio repose sur la rentabilité supposée.
- **Mélange** : risque = x × σ_min (la poche ne bouge pas) ; rentabilité = x × μ_min + (1 − x) × r_poche.
- **Marge** : le risque réel du mélange vaut exactement x fois celui du portefeuille d'actions. Le rapport risque réel ÷ risque prévu est donc le
  même, et la marge apprise (§ 25) s'applique telle quelle. Pas de nouveau test : c'est une identité.
- **Réglages** (Paramètres) :
  - poche activée par défaut, désactivable ;
  - r_poche = 2 % par an par défaut (ordre de grandeur du livret A et des fonds monétaires en euros fin 2026), modifiable.
- **Affichage** :
  - part en actions et montant de la poche ;
  - le plan d'achat ne porte que sur la part en actions ;
  - risque, rentabilité, ratios, projection et Monte Carlo portent sur le **mélange** ;
  - la zone hachurée devient « une poche sans risque complète les actions ».
- **Hors champ pour l'instant** : le mode « Je vise une rentabilité » (cibles basses rares) et le risque de change euro-dollar (étape suivante).


### 4.35 Scénarios de marché bull / flat / bear, par le bêta (écrit le 04/12/2026, AVANT le code ; affichage, aucun essai)
- **Demande de l'utilisateur** : voir, en courbes, ce que deviendraient le portefeuille et chaque action si le marché montait, stagnait ou
  baissait, comme dans une analyse de scénarios classique.
- **Scénarios**, rentabilité annuelle du S&P 500 : **bull +20 %**, **flat 0 %**, **bear −20 %**. Valeurs réglables dans les Paramètres ;
  ±20 % ≈ ±1 écart-type annuel du marché (18 %).
- **Action i** (CAPM conditionnel au marché) :
  - formule : r_i = rf + β_i × (r_marché − rf), avec β_i le bêta mesuré sur 3 ans (déjà publié) et rf le taux sans risque des Paramètres ;
  - courbe : V_i(t) = montant_i × (1 + r_i)^t, de 0 à l'horizon choisi, un point par mois.
- **Écart propre au titre**, pour ne pas laisser croire que l'action suit exactement le marché :
  - σ_rés,i = √max(0, variance totale du titre − β_i² × σ_marché²), avec la variance du modèle factoriel publié et σ_marché = 18 % ;
  - bande autour de la courbe flat : V(t) × e^(±σ_rés √t), ce qui fait environ 2 chances sur 3 d'être dedans si seul l'écart propre jouait.
- **Portefeuille** :
  - part en actions : r_p = Σ w_i r_i = rf + β_p (r_marché − rf), avec β_p = Σ w_i β_i ;
  - bande : σ_rés,p = √max(0, wᵀΣw − β_p² σ_marché²) ;
  - poche sans risque (§ 4.34) : V(t) = capital × [x (1 + r_p)^t + (1 − x)(1 + r_poche)^t], et la bande est multipliée par x.
- **Statut** : des « et si… », pas des prévisions. Aucune probabilité n'est attachée aux scénarios. Le flat à 0 % est une hypothèse de travail,
  pas une attente. Les probabilités restent dans le Monte Carlo (§ 28, § 33).
- **Affichage** :
  - un graphique dans la réponse du Portefeuille ;
  - une mini-courbe par action, en touchant sa ligne dans « Ce que j'achète » ;
  - une carte dans la fiche du titre (pour 100 €) ;
  - le Monte Carlo est remonté juste sous la réponse, sous le titre « Probabilités ».
- **Résultats** : § 35.


### 4.36 Courbe « Ce qu'aurait donné la méthode » (écrit le 04/12/2026 ; publication d'un backtest existant, aucun essai)
- **Demande de l'utilisateur** : voir des courbes, et pas seulement des chiffres, pour juger la méthode lui-même.
- **Source** : le backtest déjà utilisé pour la marge (§§ 7.4, 25) :
  - source hybride, anciens membres compris, révision tous les 6 mois, frais et dividendes compris ;
  - portefeuilles « limite 15 % » et « meilleur ratio ».
- **Courbe** : valeur nette jour par jour, base 100 au départ, un point par fin de mois. S&P 500 (SPY, dividendes compris) sur la même période.
- **Indicateurs** : rendement annuel net, volatilité réalisée et perte maximale du sommet au creux, pour chaque courbe.
- **Publication** : dans les diagnostics de `model_runs` « marge_risque », que l'appli lit déjà. Mise à jour à chaque passage de `examen_marge`.
- **Affichage** : dans la carte « Fiabilité du risque », en échelle logarithmique.
- **Statut** : vérification de la méthode sur le passé, pas une promesse.
- **Résultats** : § 36.


### 4.37 Présomption de sens par la durée : probabilité d'être en gain (écrit le 04/12/2026, AVANT le code ; affichage, aucun essai)
- **Question de l'utilisateur** : peut-on avoir au moins un faisceau de présomption sur le **sens** de la rentabilité, même large, sans valeur
  précise ?
- **Réponse du calcul stochastique** :
  - la tendance μ est une **entrée** des modèles (GBM, Heston, Merton), pas une sortie ;
  - en revanche, pour une tendance positive, la probabilité d'être en gain monte avec la durée T. La tendance s'accumule comme T et le bruit
    comme √T : P(gain) = F((ln(1 + μ) − σ²/2) √T / σ) ;
  - la seule présomption solide de sens est donc la **prime de risque des actions**, positive sur plus d'un siècle et dans de nombreux pays,
    combinée à la **durée**.
- **Calcul** : la projection de l'appli (`strategy.projection`, loi de Student à 5 degrés, § 4.9), avec P(gain) = 1 − probabilité de perte.
  - Portefeuille : rentabilité et risque du mélange (poche comprise).
  - Action : rentabilité supposée de l'action (90 % CAPM, 10 % historique, `rendementsAttendus`) et son risque (prévision IA si elle est
    probante, sinon historique 3 ans).
  - Horizons : 6 mois, 1, 3, 5 et 10 ans.
- **Limites, écrites dans l'appli** : la présomption tient à l'hypothèse de prime positive. Le Japon est resté 34 ans sous son sommet de 1989. Ce
  n'est pas une prévision du sens de l'année à venir.
- **Affichage** :
  - carte « Probabilités » du Portefeuille : barres par horizon, celui choisi en évidence ;
  - ligne dépliée de « Ce que j'achète » et fiche titre : une ligne de probabilités par horizon.

### 4.38 Faisceau de signaux par titre, mesuré (écrit le 04/12/2026, AVANT le code ; constat affiché, aucun essai, pas d'usage dans le portefeuille)
- **Demande de l'utilisateur** : l'équivalent des avis d'analystes (Bloomberg), un signal pas forcément fiable mais qui existe, à condition de
  savoir **à quel point** il est fiable.
- **Cinq signaux**, classés chaque semaine parmi les membres du S&P 500 de la date (anciens membres compris, garde-fou de couverture 80 %) :

  | Signal | Caractéristique | Favorable | Défavorable |
  |---|---|---|---|
  | Momentum | `mom_12_1` | tiers haut | tiers bas |
  | Tendance | `ecart_mm200` | tiers haut | tiers bas |
  | Valorisation | `fd_rendement_benef` (bénéfice ÷ cours, SEC) | tiers haut | tiers bas |
  | Rentabilité | `fd_rentabilite` (SEC) | tiers haut | tiers bas |
  | Calme | `vol_3m` | tiers **bas** | tiers **haut** |

  Une valeur au milieu est neutre. Une valeur SEC manquante est neutre aussi.
- **Mesure, sur 2006-2026, dividendes compris** :
  - taux de réussite = part des cas où le titre fait mieux que la médiane du S&P 500 sur les **6 mois suivants** ;
  - cette part est calculée séparément pour « favorable » et pour « défavorable » ;
  - **intervalle de confiance à 95 %** sur la série des taux par date, avec le nombre de périodes **indépendantes** (dates × 5 jours ÷ 126) ;
  - **écart médian** : rendement relatif médian sur 6 mois quand le signal est favorable.
- **Publication** : le laboratoire (`examen_faisceau`) écrit dans `model_runs` « faisceau_signaux » les statistiques de chaque signal et l'état
  du jour de chaque titre actuel, calculés avec **les mêmes définitions**.
- **Affichage**, fiche titre, carte « Le faisceau (comme les avis d'analystes) » :
  - pour chaque signal : l'état du jour, et « a battu la médiane X % du temps (intervalle a-b %) » ;
  - un résumé : n favorables sur 5 ;
  - la mention « faible : ne pas s'y fier seul ».
- **Garde-fous** :
  - le faisceau **n'entre pas** dans le choix du portefeuille. La clôture de la recherche sur le rendement (§ 29) tient : ce n'est pas un
    nouvel essai de décision ;
  - si l'intervalle d'un signal contient 50 %, l'appli écrit « pas différent du hasard » ;
  - la mesure est relancée chaque mois avec le reste du laboratoire.
- **Résultats** : § 37.

### 4.39 Imposer un titre hors S&P 500 (écrit le 04/12/2026, en même temps que le code ; règle de construction, aucun essai)
- **Demande de l'utilisateur** : pouvoir chercher dans toutes les actions suivies et en inclure d'autres, pas seulement trier celles du
  S&P 500.
- **Titres suivis** : les membres du S&P 500, plus les actions du Nasdaq-100 qui n'y sont pas et les ETF déjà téléchargés par la
  synchronisation. Un titre jamais téléchargé ne peut pas être ajouté depuis l'appli.
- **Ce qui ne change pas** :
  - le conseil par défaut reste calculé sur le seul S&P 500, avec la même méthode (§ 4.9) ;
  - l'univers du S&P 500 publié (`univers_facteurs`) est inchangé ; seule s'y ajoute une clé `hors_sp500`, que les anciennes versions de
    l'appli ignorent ;
  - les autres titres sont publiés à part (bloc `hors_sp500`) et n'entrent dans le calcul **que si l'utilisateur les impose**.
- **Covariance des titres ajoutés** : ils sont exprimés sur les facteurs du S&P 500, pour que l'optimiseur de l'appli reste le même.
  - Les facteurs publiés valent B = V·√λ (composantes principales de la covariance Ledoit-Wolf, § 4.12). Le portefeuille R·B_k suit le
    facteur k jour par jour.
  - Exposition d'un titre ajouté j au facteur k : b_jk = 252 · cov(r_j, R·B_k) / λ_k, avec λ_k = |B_k|². D'où cov(j, i) ≈ b_j·B_i pour un
    titre i du S&P 500, et b_j·b_l entre deux titres ajoutés.
  - Risque propre : d_j = 252 · var(r_j) − |b_j|², donc la variance du titre est conservée exactement.
  - Rendement historique et bêta (face au SPY) : calculés comme pour les autres titres. Le rendement attendu suit donc le même CAPM (§ 4.9).
- **Vérification** (test automatique, 60 titres tirés d'un modèle à 3 facteurs, 10 projetés) : variance exacte ; covariances avec les
  50 autres à moins de 1 % près (écart relatif mesuré 0,7 %, seuil du test 5 %).
- **Limites, affichées ou documentées** :
  - la covariance entre deux titres ajoutés ne passe que par les facteurs ;
  - pas de rétrécissement Ledoit-Wolf pour leur variance, qui reste brute ;
  - le risque du mois à venir (HAR-X) n'a pas été testé hors S&P 500 ; l'appli garde pour eux le risque habituel ;
  - un ETF imposé suit lui aussi le CAPM : un ETF calme (bêta faible) a donc un rendement attendu proche du taux sans risque ;
  - quand la révision figée (§ 4.9) ne contient pas le titre imposé, l'appli prend l'univers du jour pour tout le portefeuille.


### 4.40 Second portefeuille « Europe · PEA » (zone euro), même méthode (protocole écrit le 05/12/2026, AVANT tout code ; règle de construction, aucun essai)
- **Demande de l'utilisateur** : deux portefeuilles séparés, l'actuel (États-Unis, compte-titres) et un portefeuille européen logeable dans
  un PEA. Objectifs : la fiscalité du PEA et l'absence d'effet de change. La méthode et l'appli ne changent pas ; un bouton « USA | Europe »
  choisit le portefeuille affiché.
- **Règle d'or** : le portefeuille américain ne change en rien (mêmes tables, mêmes clés, mêmes résultats, mêmes tests). L'Europe s'écrit dans
  des tables à part (`titres_snapshot_eu`, `sector_medians_eu`, `revisions_portefeuille_eu`, `suivi_*_eu`), dans `portefeuille_recommande` et
  `market_overview` à l'id 2, et sous des noms suffixés `_eu` (`model_runs.kind`, `experiences.nom`). Les anciennes versions de l'appli
  ne voient rien de l'Europe. L'étape européenne vient après toute la publication américaine ; un échec ne touche jamais l'US.

#### Univers
- **Source** : la composition actuelle des grands indices de la zone euro : CAC 40, DAX 40, FTSE MIB, IBEX 35, AEX, BEL 20, PSI, ATX,
  OMX Helsinki 25, ISEQ 20 (pages Wikipedia, lues par un outil manuel relancé chaque trimestre). La liste est commitée
  (`data/zone_euro.csv`) : la synchronisation ne lit pas de pages web.
- **Éligibilité PEA** (règle fixée avant de voir la liste) :
  - siège dans l'Union européenne ou l'EEE (pays donné par Yahoo), avec une liste d'exceptions écrite et justifiée quand le siège
    statutaire diffère du siège opérationnel (exemple : STMicroelectronics N.V., immatriculée aux Pays-Bas) ;
  - cotation en euros sur la place retenue ;
  - **exclus** : Royaume-Uni et Suisse (hors UE/EEE), Suède, Danemark et Norvège (autre monnaie, donc un effet de change).
  - L'appli rappelle de vérifier l'éligibilité dans Trade Republic avant d'acheter : c'est le courtier qui la confirme.
- **Doublons** : une société cotée sur deux places (exemple : Airbus à Paris et à Madrid) garde sa place principale, celle qui a le
  plus gros volume moyen en euros sur un an.
- **Candidats** : comme aux États-Unis, 3 ans d'historique (95 % des jours) ; pas de filtre Z-Score (comptes Alpha Vantage indisponibles).

#### Données de marché (critères fixés avant toute vérification)
- **Indice de marché** (bêta, crises rejouées, courbe de comparaison) : le premier candidat qui remplit les deux critères suivants, dans
  cet ordre de préférence : (1) un ETF sur un indice large de la zone euro (MSCI EMU ou EURO STOXX), (2) un ETF EURO STOXX 50,
  (3) l'indice EURO STOXX 50 lui-même.
  - Critère 1 : cours quotidiens Yahoo depuis le 3 janvier 2005 au plus tard, sur au moins 95 % des jours.
  - Critère 2 : dividendes compris (cours ajusté d'un ETF). Le candidat (3) ne les comprend pas : s'il est retenu, c'est écrit à côté de
    la courbe de comparaison (le bêta et la chute d'une crise en dépendent à peine).
- **Volatilité implicite** (« Humeur du marché ») : le VSTOXX si Yahoo donne une valeur de moins de 5 jours ; sinon le VIX, affiché
  « VIX (États-Unis) ». Le risque du mois à venir (HAR-X, § 4.16) n'est **pas** publié pour l'Europe : il faudrait d'abord sa confirmation
  européenne (voir plus bas).
- **Taux sans risque** : l'€STR quotidien (FRED `ECBESTRVOLWGTTRMDMNRT`), avec les règles du § 2.1 : entre −1 % et 20 %, moins de
  15 jours. Repli et taux fixe du laboratoire européen : **2,0 %**. La prime de risque reste à 5 %.

#### Méthode : identique
- CAPM pondéré à 90 % plus 10 % d'historique, covariance Ledoit-Wolf à 20 facteurs, plafonds de 20 % par ligne, 12 lignes au plus,
  3 % au moins, révisions semestrielles figées (§ 4.9), poche sans risque (§ 4.34), scénarios par le bêta face à l'indice européen
  (§ 4.35), probabilités de gain (§ 4.37), crises rejouées sur l'indice européen (§ 14, mêmes plages de recherche).
- **Rendement** : aucun modèle de rendement européen (§ 29 : la recherche est close).

#### Ce qui est publié tant que le laboratoire européen n'a pas tranché
- **Volatilité** : la covariance historique sur 3 ans, sans IA. C'est le comportement de l'appli quand l'IA n'est pas probante.
- **Marge** de « Je limite le risque » : celle que le laboratoire a apprise aux États-Unis avec la volatilité historique sur 3 ans.
- Pas de risque du mois à venir. Pas de faisceau.

#### Laboratoire européen (étape suivante)
- Mêmes examens, noms suffixés `_eu`, mêmes règles de décision (§ 4.12) : `examen_marge_eu`, `risque_volatilite_eu`,
  `examen_hybride_eu`, `examen_ia_contre_har_eu`, `examen_faisceau_eu` (seulement les 3 signaux de cours : pas de comptes SEC).
- **Familles d'essais** : les essais européens forment leurs propres familles, corrigées de Holm entre eux. Ils portent sur des données
  indépendantes des essais américains, qu'ils ne relèvent pas.
- **Prudence contre le biais du survivant** : il n'existe pas de composition historique gratuite des indices européens, et Yahoo n'a
  presque plus les cours des sociétés radiées. Le laboratoire européen ne voit donc que les survivants. Aux États-Unis, ce biais rendait la
  marge trop optimiste (0,90 au lieu de 0,70, § 25). Règle : **marge européenne publiée = min(marge mesurée en Europe, marge américaine)**.
  L'IA de volatilité européenne n'est publiée que si ses examens sont probants, et chaque résultat européen porte la mention
  « survivants seulement ».

#### Limites
- Pas de comptes SEC ni de Z-Score pour les titres européens ; la fiche d'un titre européen n'a donc pas de valorisation.
- L'éligibilité au PEA est une règle approchée (pays du siège donné par Yahoo) : seul le courtier fait foi.
- Les avantages fiscaux du PEA (exonération d'impôt sur le revenu après 5 ans, prélèvements sociaux dus, plafond de versements) dépendent
  de la loi en vigueur : l'appli les décrit sans chiffrer d'impôt.

#### Écarts et ajouts après la vérification des données (05/12/2026, avant tout calcul de portefeuille européen)
La vérification (workflow « Europe — données », `data/europe_verification.md`) a montré que deux critères ne pouvaient pas être
tenus, et la première liste (`data/zone_euro_rapport.md`, 249 titres) avait des défauts de lecture. Aucune des décisions
ci-dessous n'utilise de rendement ni de résultat de portefeuille.
- **Indice de marché : écart.** Aucun candidat n'a de cours Yahoo depuis 2005. Les ETF commencent au plus tôt le 2 janvier 2008
  (EXSI.DE, EXW1.DE, MSE.PA) et l'indice EURO STOXX 50 le 30 mars 2007.
  - **Règle appliquée** : le premier candidat de l'ordre de préférence qui a des cours depuis le 3 janvier 2008, sur au moins
    95 % des jours, avec les dividendes. C'est **EXSI.DE** (iShares EURO STOXX, indice large de la zone euro) : 97,3 % des jours,
    cours ajusté des dividendes. Il sert au bêta, au CAPM et à la courbe de comparaison.
  - **Crises rejouées** : la recherche de la crise de 2008 commence le 1er octobre 2007 (§ 14), avant le premier cours d'EXSI.DE.
    Les sommets et creux des crises sont donc repérés sur l'indice **EURO STOXX 50** (^STOXX50E), qui couvre octobre 2007.
    Il est sans dividendes, mais la chute d'une crise de quelques mois en dépend à peine (déjà écrit plus haut).
  - Conséquence pour le laboratoire européen : sa période de test commence en 2008, pas en 2005.
- **VSTOXX** : Yahoo ne le donne sous aucun symbole (^V2TX, V2TX.DE, ^VSTOXX). Règle appliquée telle quelle : VIX, affiché
  « VIX (États-Unis) ».
- **€STR** : 2,445 % au 3 décembre 2026, plausible et récent. Il est utilisé.
- **Lecture des compositions** : trois défauts, corrigés par des règles techniques, puis la liste est reconstruite.
  - *BEL 20* : le tableau lu était celui des anciens membres (41 lignes, colonne « Period in BEL 20 »). L'outil retient désormais
    le tableau sans colonne de période (ou seulement ses lignes à période ouverte) dont la taille est la plus proche de celle de
    l'indice. Un rapport décrit tous les tableaux de chaque page.
  - *Symboles* : des codes de page ne sont pas des symboles Yahoo (Ryanair), et sept noms de l'ATX sont introuvables par la
    recherche Yahoo (Erste, Raiffeisen, EVN, Post, Schoeller-Bleckmann, Immofinanz, DO & CO). Des symboles vérifiés à la main sont
    utilisés, puis contrôlés comme les autres (devise, pays, type).
  - *Pays absent chez Yahoo* (Michelin) : une seconde lecture, puis le pays de la place de cotation. C'est écrit dans le CSV
    (colonne `eligibilite`).
- **Ajout : liquidité minimale de 1 M€ échangé par jour** (volume moyen Yahoo × cours). Ajout décidé après avoir vu la liste.
  - Raison : un titre très peu échangé a des cours figés certains jours. Son risque et son bêta en sont sous-estimés, et
    l'optimisation le favoriserait à tort. Exemple : Malin Corporation, environ 300 € échangés par jour.
  - Sur la première liste, le seuil écartait 18 titres (BEL 20, ISEQ 20, PSI). Aucun ne venait du CAC 40 ni du DAX, dont le
    titre le moins échangé dépasse 15 M€ par jour.
  - Aucune règle équivalente aux États-Unis : le S&P 500 exige déjà une forte liquidité.

### 4.41 La date des données publiées ne recule jamais (protocole écrit le 06/12/2026, AVANT le code ; règle de construction, aucun essai)

- **Constat** : le 5 décembre 2026, le passage de 01 h 14 UTC a reçu de Yahoo des cours qui s'arrêtaient au 3 décembre, alors
  que la base contenait déjà la séance du 4. L'instantané, la vue d'ensemble et le portefeuille publiés ont reculé d'un jour.
  Ce qui s'est passé : Yahoo sert parfois, juste après la clôture ou la nuit, une version plus ancienne de ses données. Le passage
  recalcule tout à partir de ce qu'il vient de recevoir, sans relire les cours déjà en base.
- **Règle** : avant de publier ce qui dérive des cours, on compare la dernière séance reçue à la date déjà publiée
  (`market_overview.date` de la ligne du marché : 1 États-Unis, 2 Europe).
  - **Si elle est antérieure**, rien n'est remplacé : instantané, médianes, vue d'ensemble, valorisation, modèles, volatilité,
    portefeuille, révision, suivis. L'appli garde les chiffres de la veille, qui sont les plus récents.
  - Un avertissement est donné (« données reçues au 3 décembre, plus anciennes que celles publiées au 4 : rien n'est
    remplacé »), donc le passage est marqué « partiel ». Le passage suivant reprend normalement.
  - **Si elle est égale ou postérieure**, la publication est normale (c'est le cas de tous les passages ordinaires).
  - Si la date publiée ne peut pas être lue (table vide, erreur réseau), on publie normalement : la règle ne doit jamais
    bloquer une première publication.
- **Ce qui n'est pas concerné** : l'écriture des cours eux-mêmes (`market_data`). Elle se fait ligne par ligne, par symbole et date,
  et n'efface donc jamais la séance plus récente déjà en base.
- **Chaque marché est jugé à part** : un recul côté États-Unis n'empêche pas l'Europe de publier, et inversement.

### 4.42 Le filtre Z-Score ne s'applique pas au secteur financier (protocole écrit le 06/12/2026, AVANT le code ; règle de construction, aucun essai)

- **Constat** : en préparant la recherche de titres (UX § 13), JPMorgan Chase est apparu hors du calcul alors qu'il a tout son
  historique. Seule cause : son Z-Score d'Altman vaut 0,62, sous le seuil de 1,81 qui écarte les titres « en détresse ».
- **Pourquoi c'est une erreur** : le Z-Score d'Altman a été construit sur des entreprises industrielles. Ses ratios (fonds de
  roulement, chiffre d'affaires sur actif, fonds propres sur dettes) n'ont pas de sens pour une banque ou un assureur, dont le
  bilan est fait de dettes par nature. Altman lui-même exclut les sociétés financières de son échantillon. Une grande banque
  saine obtient donc mécaniquement un score « en détresse ».
- **Biais** : sur les 12 titres qui ont un Z-Score publié aujourd'hui, seul JPMorgan est sous le seuil. Le filtre n'écartait
  donc pas un risque, mais un titre au hasard de la disponibilité des comptes.
- **Règle** : le filtre Z-Score ne s'applique plus aux titres du secteur **Financials** (GICS). Il reste en place pour les
  autres secteurs, sans changement de seuil.
- **Effet attendu** : JPMorgan revient parmi les candidats (environ 492 titres au lieu de 491). Le conseil peut ou non le
  retenir, selon la même optimisation. Aucune autre règle ne change, et la règle n'a pas d'effet en Europe (pas de Z-Score).
- **Fiche d'un titre** : le Z-Score d'une société financière reste affiché tel quel, avec la mention qu'il n'est pas adapté aux
  banques et assureurs.

### 4.43 Le portefeuille américain vu d'euros : change, risque et rentabilité (protocole écrit le 06/12/2026, AVANT le code)

- **Constat** : tout le portefeuille américain est calculé en dollars, alors que l'utilisateur investit et compte en euros.
  - En euros, un titre américain rapporte (1 + r)(1 + f) − 1, où r est sa variation en dollars et f la variation de la valeur
    du dollar en euros.
  - Aujourd'hui, rien de cela n'est mesuré : les montants en euros supposent un change fixe.
- **Données** : le cours EUR/USD quotidien de Yahoo (`EURUSD=X`).
  - Profondeur : depuis 2005 pour la synchro (crises), depuis fin 2003 (premier cours Yahoo) pour le laboratoire.
  - Formule : f_t = EURUSD_{t−1} / EURUSD_t − 1.
  - Jours sans cotation du change : on reprend le dernier cours, sur 5 jours au plus.
  - Limite : Yahoo relève le change à une autre heure que la clôture de New York (quelques heures d'écart). La corrélation
    quotidienne en est un peu sous-estimée ; l'examen la mesure aussi sur des rendements hebdomadaires (constat).
- **Mesures publiées** (règles de construction, aucun pari) :
  1. σ_f : la volatilité annuelle du change, sur les 3 ans du calcul (les mêmes jours que la covariance des titres).
  2. c_i = cov(r_i, f) annualisée, pour chaque titre du calcul et du bloc hors S&P 500.
  3. **Risque vu d'euros** d'un portefeuille de poids w (somme 1) : σ²_€ = σ²_$ + 2 Σ w_i c_i + σ_f².
     Le terme croisé r × f est négligé (moins de 0,1 point).
  4. **Rentabilité attendue vu d'euros** : μ_€ = μ_$ − (taux sans risque américain − taux sans risque euro) + Σ w_i c_i.
     - Hypothèse : le change ne rapporte rien en moyenne, au-delà de l'écart des taux (parité des taux d'intérêt).
     - Pourquoi : c'est exactement ce qu'obtient un investisseur couvert contre le change. Compter sur un gain de change (un
       dollar qui ne baisserait pas malgré des taux plus hauts) serait un pari non prouvé (§ 4.6).
     - Conséquence aujourd'hui : environ 1,7 point de moins par an (taux de 3,7 % contre 2,0 %).
     - L'autre hypothèse, un change stable en moyenne, est citée dans l'aide, mais n'est pas utilisée.
  5. **Crises rejouées en euros** : pour chaque crise, on mesure la variation du dollar en euros entre le sommet et le creux de
     l'indice. La perte en euros vaut (1 + perte en dollars)(1 + f) − 1.
  6. La poche sans risque est déjà en euros : elle ne change pas.
- **Ce qui change tout de suite dans l'appli** (affichage seulement) :
  - sous le risque du portefeuille américain, une ligne « Vu d'euros » donne le risque et la rentabilité ;
  - dans « Face aux chocs », la perte de chaque crise est aussi donnée en euros ;
  - les chiffres principaux, la limite de « Je limite le risque » et le choix du portefeuille restent en dollars, tels qu'éprouvés.
- **Examen `examen_change`** (laboratoire, même backtest que la marge du § 7.4 : composition historique du S&P 500, depuis 2006,
  révision tous les 6 mois, sources hist_3a et hybride, limites de 10, 15 et 20 %). Trois variantes :
  - **A** : prévision en dollars, marge apprise en dollars (l'appli d'aujourd'hui), risque réel mesuré en euros ;
  - **B** : prévision en dollars, marge apprise sur le risque réel en euros ;
  - **C** : prévision en euros (formule 3, avec σ_f et c_i des 3 ans précédant chaque révision), marge apprise en euros.
  - Pour chaque variante, on mesure la part des semestres où le risque réel en euros reste sous la limite, une fois la marge apprise
    (comme au § 7.4).
  - **Constats, qui ne décident de rien** : la volatilité du S&P 500 en dollars et en euros depuis 2006 ; la corrélation du
    S&P 500 et du dollar (quotidienne et hebdomadaire) ; les pertes des crises en dollars et en euros.
- **Règles de décision** (écrites avant l'examen) :
  - **R1** : si A tient au moins 70 % des semestres pour chaque limite et chaque source, la limite en dollars protège aussi en
    euros. Le calcul ne change pas.
  - **R2** : sinon, si C tient au moins 70 % partout et fait au moins aussi bien que B (moyenne des parts sur les 6 cas :
    3 limites × 2 sources), la limite passe en euros. La prévision
    et la marge sont alors en euros (publiées sous `marge_risque_eur`), et les chiffres principaux passent en euros.
  - **R3** : sinon, si B tient au moins 70 % partout, la marge est apprise en euros, sur la prévision en dollars.
  - **R4** : sinon, rien ne change, et le constat est écrit.
  - Ce n'est pas un test statistique : la règle de construction est vérifiée comme au § 7.4. Pas de famille Holm.
  - Précision ajoutée le même jour, avant tout lancement de l'examen : « aussi bien » se juge sur cette moyenne ; une révision
    dont le change manque sur plus de 10 % des 3 ans précédents est sautée pour la variante C (comptée dans le résultat).
- **Europe** : non concerné, les cours sont déjà en euros.

### 4.44 Suivi réel du portefeuille conseillé depuis la révision, contre l'indice (protocole écrit le 06/12/2026, AVANT le code)

- **Constat** : l'appli montre ce que la méthode aurait donné par le passé (backtest, § 4.36), mais rien de ce que le portefeuille
  conseillé a vraiment fait depuis qu'il est conseillé. C'est pourtant la seule preuve sans aucun recul : des prix que personne ne
  connaissait au moment du conseil.
- **Ce qu'on mesure** (règle de construction, aucun pari) :
  - Pour chaque révision enregistrée (les deux plus récentes du marché, § 4.9), le serveur publie la rentabilité de **chaque titre
    suivi** entre la clôture du jour de la révision et la dernière séance reçue. On utilise les **cours ajustés des dividendes et des
    divisions** (§ 4.28). Les cours stockés ne le sont pas : un fractionnement d'action fausserait une comparaison directe.
  - Il publie aussi la rentabilité de l'indice sur la même période (SPY aux États-Unis, EXSI.DE en Europe, dividendes compris), la
    volatilité de l'indice sur les 3 ans précédant la révision et, aux États-Unis, la variation du dollar en euros (§ 4.43).
  - L'appli applique **les poids du portefeuille qu'elle conseille** (calculé sur cette révision, avec les réglages de l'utilisateur),
    achetés le jour de la révision et gardés sans rééquilibrage : rentabilité = Σ w_i r_i pour la part en actions, plus la poche sans
    risque à son taux. Un titre sans cours depuis la révision est compté à 0 et signalé (part du portefeuille concernée).
- **Ce qu'on attendait, vu ce qu'a fait le marché** (même modèle que les scénarios du § 4.35) :
  - attendu = rf·t + β_p (r_indice − rf·t) pour la part en actions, t = séances / 252, β_p = Σ w_i β_i ;
  - zone habituelle : attendu ± 1,645 σ_propre √t, σ²_propre = σ²_p − β_p² σ²_indice (le risque qui ne vient pas du marché, mesuré sur
    les 3 ans du calcul) ; c'est la zone à 90 % si ce risque propre suit une loi normale ;
  - l'appli dit si l'écart réel est dans cette zone, au-dessus ou en dessous, et rappelle qu'un écart de quelques semaines ne juge pas la
    méthode.
- **Vérification de la zone** (`examen_suivi`, laboratoire ; mesure, aucune décision) :
  - même backtest que la marge (§ 7.4) : composition historique du S&P 500, depuis 2006, variante hybride, portefeuilles
    `sharpe_max`, `risque_12` et `risque_15`, une date toutes les 4 semaines ;
  - à chaque date : β_p, σ_p et σ_indice sur les 3 ans précédents (rentabilités quotidiennes du portefeuille de la date, contre SPY),
    puis rentabilité réelle du portefeuille gardé tel quel et de l'indice sur 21, 63 et 126 séances (1, 3 et 6 mois) ;
  - taux sans risque pris à 0 dans l'examen (pas d'historique du taux au laboratoire ; effet inférieur à 0,5 point sur 6 mois, à
    comparer à une zone de plusieurs points) ;
  - résultat : la part des cas où l'écart réel tombe dans la zone, par horizon et par portefeuille (attendu : 90 %), et la moyenne des
    trois portefeuilles par horizon.
  - **Pas de règle de décision** : l'appli affiche la part mesurée telle quelle (« au backtest, l'écart est resté dans cette zone X fois
    sur 10 »), pour l'horizon le plus proche de la durée écoulée (1 mois jusqu'à 2 mois, 3 mois jusqu'à 4 mois et demi, 6 mois
    au-delà). Si l'examen n'a pas tourné, l'appli dit « zone selon le modèle, pas encore vérifiée ».
- **Limites** : dividendes compris pour les titres comme pour l'indice ; frais d'achat ignorés (comptés au § 4.9) ; l'utilisateur a pu
  acheter un autre jour que la révision (ses vrais gains sont dans l'onglet Positions) ; sur quelques semaines, l'écart avec l'indice
  vient surtout du hasard.

### 4.45 L'impôt des révisions sur le compte-titres, et rééquilibrer avec de l'argent neuf (protocole écrit le 06/12/2026, AVANT le code)

- **Constat** : le portefeuille américain se tient sur un compte-titres. Chaque vente en plus-value y est imposée l'année même : flat
  tax de **31,4 %** en 2026 (12,8 % d'impôt sur le revenu + 18,6 % de prélèvements sociaux, LFSS 2026 ; 30 % avant). Le rythme des
  révisions (§ 4.9) a été choisi avec les frais d'ordres, **sans l'impôt**. Le PEA (Europe) n'est pas concerné : vendre et racheter à
  l'intérieur n'est pas imposé tant qu'on ne retire rien.
- **Règles de construction dans l'appli** (onglet Positions, carte « Pour revenir au portefeuille conseillé », compte-titres) :
  1. Plus-value d'une vente = montant vendu × (1 − prix de revient de la ligne / valeur de la ligne). Le prix de revient est le prix
     moyen pondéré d'achat, frais d'achat compris (règle française du PMP pour des titres identiques).
  2. Impôt estimé des ventes proposées = taux × (plus-values − moins-values de ces ventes), et 0 si le total est négatif.
     - Ce n'est qu'une estimation : les autres ventes de l'année, les moins-values reportables (10 ans) et l'option pour le barème
       progressif ne sont pas connues de l'appli, et l'appli le dit.
  3. Le taux est un réglage (31,4 % par défaut).
  4. **Sans rien vendre** : montant d'argent neuf nécessaire pour revenir exactement à la cible, sans vente :
     N* = max_i (V_i / w_i) − V_cible, sur les titres de la cible (V_i : valeur actuelle de la ligne, w_i : poids cible, V_cible :
     valeur des lignes de la cible). Les titres hors de la cible sont gardés tels quels.
  5. Avec un montant A choisi par l'utilisateur, les achats comblent les manques D_i = max(0, w_i (V_cible + A) − V_i).
     - Si A ne suffit pas, chaque manque est réduit dans la même proportion.
     - S'il reste de l'argent, il est réparti selon les poids cibles.
     - L'appli donne l'impôt évité et l'écart restant à la cible (le plus grand écart de poids).
  6. Europe (PEA) : à la place de l'impôt, une phrase dit que vendre dans le PEA ne déclenche pas d'impôt tant qu'on ne retire rien.
- **Examen `examen_fiscal`** (laboratoire ; même backtest que § 4.36 : composition historique du S&P 500 depuis 2006, sources
  historique 3 ans et IA + HAR, portefeuilles `sharpe_max` et `risque_15`, frais d'ordres compris) :
  - le compte-titres est rejoué avec l'impôt : prix de revient par ligne (PMP) ; ventes nettes de l'année imposées au 31 décembre ;
    moins-values reportées sur les années suivantes ; tout est vendu à la fin et la plus-value restante imposée ;
  - approximations, écrites d'avance : l'impôt est prélevé sur le portefeuille (toutes les lignes réduites dans la même proportion,
    sans nouvelle plus-value) ; l'impôt sur les dividendes, le même quel que soit le rythme, est laissé de côté ;
  - mesures, pour les révisions tous les mois, tous les 6 mois et tous les 12 mois : rentabilité annuelle avant impôt, après impôt
    (tout vendu à la fin), impôt payé en cours de route par an ;
  - **règle de décision** : si la révision annuelle fait au moins **0,25 point par an** de mieux après impôt que la semestrielle dans
    les 4 cas (2 sources × 2 portefeuilles), l'aide du réglage « Révision du portefeuille conseillé » le dit pour le compte-titres.
    Sinon, elle donne seulement le coût mesuré. Le réglage par défaut ne change pas (il vaut pour les deux marchés).
  - Ce n'est pas un test statistique ; pas de famille Holm.

### 4.46 Vue d'ensemble des deux portefeuilles (protocole écrit le 06/12/2026, AVANT le code ; affichage, aucun essai)

- **Constat** : l'utilisateur a deux portefeuilles, États-Unis sur le compte-titres et Europe sur le PEA. L'appli ne montre jamais leur
  total, la part de chacun ni le risque de l'ensemble.
- **Règles de construction** (affichage seulement : chaque portefeuille reste calculé seul, sur son compte ; aucune optimisation
  commune) :
  1. Montants : l'objectif de chaque marché (a = part des États-Unis, b = part de l'Europe dans le total).
  2. **Risque de l'ensemble, en euros** : σ² = a² σ²_US€ + b² σ²_EU + 2 a b ρ σ_US€ σ_EU.
     - σ_US€ : risque du portefeuille américain vu d'euros (§ 4.43) ; σ_EU : risque du portefeuille européen.
     - Les deux comptent leur poche sans risque.
  3. **ρ** : corrélation des rentabilités **hebdomadaires** (du vendredi au vendredi) entre SPY en euros et l'indice européen
     (EXSI.DE), dividendes compris, sur les 3 dernières années (156 semaines). Le serveur la publie avec le portefeuille européen.
     - Hebdomadaire, parce que les deux bourses ferment à 5 h 30 d'écart : la corrélation quotidienne serait sous-estimée.
     - Limite : ce sont les indices, pas les deux portefeuilles. Des portefeuilles calmes peuvent être un peu moins liés.
  4. **Rentabilité de l'ensemble** (hypothèse) : a μ_US€ + b μ_EU, avec la rentabilité vue d'euros pour les États-Unis (§ 4.43).
  5. **Part exposée au dollar** : a × part en actions du portefeuille américain.
  6. Chaque portefeuille est résumé sur le téléphone quand il est calculé (montant, risque et rentabilité en euros, part en actions,
     date). La vue d'ensemble n'apparaît que si les deux résumés existent, et elle donne leur date.
- **Gain de diversification affiché** : σ comparé à a σ_US€ + b σ_EU (ce que serait le risque si les deux marchés montaient et
  baissaient toujours ensemble).

### 4.47 Laboratoire européen : mise en œuvre (protocole écrit le 06/12/2026, AVANT le code ; précise le § 4.40)

- **But** : faire passer au portefeuille européen les mêmes examens que l'américain, avec le même code et les mêmes règles
  de décision. Ce sont : la marge de « Je limite le risque », l'IA de volatilité, l'hybride, l'IA contre HAR et le faisceau.
  Rien ne change pour les États-Unis.
- **Données** :
  - Titres : ceux de `titres_snapshot_eu` (univers européen du jour), plus l'indice EXSI.DE.
  - Cours Yahoo depuis le 1er janvier 2005, chargés par le laboratoire comme aux États-Unis.
  - **Aucune composition historique** : tous les titres sont réputés membres à toute date. Ce sont donc les survivants seulement
    (§ 4.40), et chaque résultat le dit (`survivants_seulement: true`).
  - Couverture minimale des cours : la même qu'aux États-Unis (`COUVERTURE_MIN`). Secteurs : ceux de `titres_snapshot_eu`.
- **Indice de marché** : EXSI.DE remplace SPY pendant le passage européen. Il sert au bêta des caractéristiques, au CAPM du
  backtest et à la courbe de comparaison. SPY est remis à la fin du passage, même en cas d'erreur.
- **Taux sans risque du backtest** : 2,0 %, le taux fixe du laboratoire européen (§ 4.40). Le taux américain (4,35 %) reste celui des
  États-Unis. Il faut pour cela un paramètre `rf` au backtest, dont la valeur par défaut est inchangée.
- **Période** :
  - Le premier cours d'EXSI.DE date du 2 janvier 2008. Avant, le bêta d'un titre ne peut pas être mesuré.
  - Les backtests (marge, IA contre HAR) commencent donc au **3 janvier 2011**, après 3 ans d'estimation complets avec l'indice.
  - Les examens de l'IA (hybride, IA contre HAR, `risque_volatilite_eu`) découpent le temps comme aux États-Unis : le premier tiers
    des dates sert seulement à apprendre, et le test vient ensuite, fenêtre par fenêtre.
  - La période est plus courte qu'aux États-Unis : il y a moins de périodes indépendantes, donc moins de chances de prouver un gain.
    C'est voulu : la preuve doit venir des données européennes.
- **Examens** (noms suffixés `_eu`, même code) :
  1. `examen_marge_eu` : marges apprises sur le backtest européen, pour chaque source et chaque limite. Le résultat est publié dans
     `model_runs` (kind `marge_risque_eu`), au même format que l'américain. Il contient la courbe « Ce qu'aurait donné la méthode »,
     comparée à EXSI.DE.
     - **Règle de publication** : l'appli prend, pour la limite choisie, la plus prudente de la marge européenne et de la marge
       américaine (§ 4.40). C'est déjà ce que fait l'appli.
  2. `risque_volatilite_eu` (6 mois et 1 an) : la même IA de volatilité, comparée à la volatilité passée.
     - Ses deux essais forment la famille « risque Europe », jugée par Holm entre eux seulement (§ 4.32).
     - Même verdict qu'aux États-Unis.
  3. `examen_hybride_eu` : l'hybride (ordre de l'IA, niveau HAR) contre HAR et contre la volatilité 3 mois. Mêmes règles et mêmes
     seuils qu'aux États-Unis : 4ᵉ essai de sa famille, ce qui est plus exigeant que nécessaire en Europe.
  4. `examen_ia_contre_har_eu` : l'IA bat-elle HAR sur l'ordre des titres ? Mêmes règles, seuil corrigé pour 5 essais. Il est complété
     par le backtest hybride contre HAR seul (frais, révision tous les 6 mois, depuis 2011).
  5. `examen_faisceau_eu` : seulement les 3 signaux de cours (momentum, tendance, calme), car il n'y a pas de comptes SEC.
     - Publié dans `model_runs` (kind `faisceau_signaux_eu`) et affiché pour les titres européens comme aux États-Unis.
     - C'est un constat, jamais utilisé pour choisir.
- **Volatilité prévue en Europe (règle fixée maintenant ; mise en place par une PR suivante, seulement si elle s'applique)** :
  - **Hybride publiée** si trois conditions sont remplies :
    - le dernier `risque_volatilite_eu` à 6 mois est « probant » ;
    - `examen_hybride_eu` décide « hybride » ;
    - `examen_ia_contre_har_eu` garde l'IA.
  - **Sinon**, la covariance historique sur 3 ans reste, comme aujourd'hui. On ne publie pas HAR seul en Europe : sa supériorité
    sur la volatilité passée n'y a pas été examinée.
  - Si l'hybride est publiée, l'appli prend la marge de la source « hybride », toujours la plus prudente des deux continents. Le
    re-test mensuel européen est alors ajouté au workflow du laboratoire.
- **Ce qui n'est pas fait** :
  - le risque du mois à venir (HAR-X), faute du VSTOXX (§ 4.40) ;
  - l'examen de calibration, celui des crises et les références (EWMA, GARCH) en Europe.
- **Limite principale** : l'examen ne voit que les survivants. Aux États-Unis, ce biais rendait la marge trop optimiste (§ 25). La
  règle « la plus prudente des deux marges » y répond pour la marge. Pour l'IA, la règle n'est que la prudence des seuils.

- **Écart au protocole, décidé le 06/12/2026 APRÈS avoir vu le résultat (§ 42)** : la courbe « Ce qu'aurait donné la méthode »
  n'est **pas affichée** en Europe. Rejouée sur les seuls survivants, elle donne 24,9 %/an contre 8,8 % pour l'indice
  de 2011 à 2026. Ce chiffre est gonflé par le biais du survivant : les sociétés des indices d'aujourd'hui sont souvent les
  gagnantes d'hier. L'afficher ferait attendre un rendement que rien ne promet. Le biais avait été prévu (§ 4.40), et l'écart va dans
  le sens de la prudence : il ne change ni le choix du portefeuille, ni la marge, ni la règle de la volatilité prévue.

### 4.48 Repère de risque du marché européen (protocole écrit le 06/12/2026, AVANT le code ; règle de construction, aucun essai)

- **Constat** : en Europe, l'appli compare le risque au « S&P 500 ≈ 18 % ». Ce repère vaut pour le marché américain. Le même 18 %
  sert aussi au calcul de l'écart propre d'un titre dans les scénarios (§ 4.35) :
  écart propre = √(variance totale − β² σ²_marché).
  En Europe, β est mesuré face à EXSI.DE, et σ_marché devrait donc être celle d'EXSI.DE.
- **Règle** : le serveur mesure à chaque passage la volatilité annuelle d'EXSI.DE sur tout son historique Yahoo (depuis le
  2 janvier 2008, rendements quotidiens dividendes compris, √252). Elle est publiée avec le portefeuille européen
  (`univers_facteurs.marche.vol_reference`, avec sa date de début), seulement si elle est comprise entre 5 % et 60 %.
- **Dans l'appli, en Europe** : cette valeur remplace les 18 % du S&P 500 partout où ils servent :
  - la jauge et les repères du risque ;
  - le mot sur le risque d'un titre (« calme », « comme le marché »… : seuils à 0,8 et 1,25 fois le repère, comme aujourd'hui
    14,4 % et 22,5 %) ;
  - l'aide sur le risque ;
  - le ratio de l'indice « dans les mêmes hypothèses » ;
  - **l'écart propre des scénarios** (§ 4.35).
  - Tant qu'aucune valeur n'est publiée, l'appli garde l'ancien repère (18 %, « S&P 500 »).
- **États-Unis** : rien ne change (18 %, S&P 500 sur longue période).
- La valeur est lue une fois par jour avec le portefeuille, puis gardée sur le téléphone par marché.

### 4.49 Volatilité prévue en Europe : mise en place (protocole écrit le 06/12/2026, AVANT le code ; applique la règle du § 4.47)

- **Déclencheur** : le premier lot européen (§ 42) réunit les trois conditions du § 4.47 :
  - `risque_volatilite_eu` à 6 mois est probant ;
  - l'hybride est retenu ;
  - l'IA reste.
- **Publication, à chaque passage** :
  - **Source** : lue dans les derniers résultats européens, comme aux États-Unis.
    - Elle est « IA + HAR » seulement si les trois conditions tiennent **au dernier re-test**.
    - Sinon, rien n'est publié : l'appli revient à l'historique sur 3 ans. Il n'y a pas de HAR seul en Europe (§ 4.47).
  - **Calcul** : le même que pour les États-Unis (`predire_volatilite`, niveaux HAR), sur les cours européens depuis 2005.
    - L'indice EXSI.DE remplace SPY pendant le calcul, puis SPY est remis.
    - Il n'y a pas de composition : tous les titres européens du jour font foi.
    - Les ETF ne sont pas classés par l'IA.
  - **Où** : `titres_snapshot_eu.vol_ia` et `univers_facteurs.vol_ia` du portefeuille européen. L'appli utilise alors la marge de la
    source « IA + HAR », toujours la plus prudente des deux continents.
- **Bilan en conditions réelles** : comme aux États-Unis, la prévision est enregistrée une fois par semaine. La table est
  `suivi_volatilite_eu`, nouvelle, au même format que `suivi_volatilite`. Les prévisions sont jugées 6 mois plus tard
  (`model_runs` « risque_volatilite_reel_eu »).
- **Re-test mensuel** : `risque_volatilite_eu`, `examen_hybride_eu` et `examen_ia_contre_har_eu` rejoignent les essais lancés chaque
  mois et sur chaque PR qui touche le modèle. Les autres examens européens (marge, faisceau) se relancent à la main.
- **Appli, en Europe** : la fiabilité de la prévision est lue dans les résultats européens (`risque_volatilite_eu`,
  « risque_volatilite_reel_eu »), et partout la mention « survivants seulement » l'accompagne.
- **États-Unis** : rien ne change.
- **Amendement du 06/12/2026, après le premier passage, avant le code qui l'applique** :
  - **Constat** : la révision européenne du semestre (3 décembre 2026) a été figée avant que la prévision existe. Or le
    portefeuille s'appuie sur la révision : la prévision publiée le 6 décembre (237 titres, séance du 4) restait donc
    inutilisable jusqu'à la révision de janvier, et l'appli annonçait à tort « disponible après la prochaine synchronisation ».
  - **Règle ajoutée, la même pour les deux marchés** : si la révision du semestre en cours n'a **aucune** prévision et qu'une
    prévision est publiée, elle reçoit **une seule fois** la prévision du passage (univers et titres).
    - Ensuite, la prévision reste figée jusqu'à la révision suivante, comme le reste de la révision (§ 4.9).
    - Une révision qui a déjà une prévision n'est jamais modifiée : c'est le cas de la révision américaine du 19/11/2026.
  - **Effet** : un jour de cours d'écart (prévision du 4 décembre pour une révision du 3). Aucun résultat du laboratoire n'en
    dépend. C'est un choix de calendrier pour l'appli, pas une preuve.


### 4.50 Crédit : la vraie période de comparaison, et le crédit de la zone euro (protocole écrit le 06/12/2026, AVANT le code ; affichage, aucun essai)

- **Constat** : FRED ne sert les séries ICE BofA que sur les 3 dernières années environ (licence de l'éditeur).
  - Demandées depuis 2015, les deux séries américaines arrivent depuis le 24/07/2023 seulement.
  - La base garde tout ce qu'elle reçoit. La fenêtre réelle est donc de 3,4 ans aujourd'hui ; elle s'allonge d'elle-même et le
    calcul la coupe à 10 ans.
  - L'appli écrivait pourtant « fourchette 10 ans » et « parmi les 10 dernières années ». C'est faux.
  - **Plus grave**, vu en préparant le code : les statistiques ne lisaient que les **260 dernières lignes** de la base, soit un
    an (`db.fetch_credit_spreads`, limite par défaut).
    - Au 06/12/2026, le spread High Yield de 348 pb était placé à **96,5 %**, sur une fourchette de 260 à 377 pb depuis le
      08/12/2025.
    - Sur toute la période disponible, il est à **80,7 %**, sur une fourchette de 259 à 461 pb depuis le 24/07/2023.
    - « Tendu » dans les deux cas, mais le rang sur un an exagère et saute d'un mois à l'autre.
- **Correction, États-Unis** :
  - Les statistiques (rang, minimum, médiane, maximum) portent sur **tout l'historique gardé en base**, coupé à 10 ans.
  - `market_overview.credit_depuis` donne la première date de la fenêtre réellement utilisée.
  - L'appli écrit « depuis juil. 2023 » partout où elle écrivait « 10 ans ».
  - Les seuils (tendu au-dessus de 75 %, détendu sous 25 %) restent les mêmes, mais ils se lisent par rapport à cette période. La
    limite est dite : sur une période courte et plutôt calme, un spread ordinaire peut paraître élevé.
- **Europe** :
  - **Série** : ICE BofA Euro High Yield Index Option-Adjusted Spread (`BAMLHE00EHYIOAS`). Même source, même limite de 3 ans,
    même synchronisation que les séries américaines, dans `credit_spreads`.
  - **Vue d'ensemble européenne** (ligne id 2) : spread actuel, rang sur la fenêtre disponible, minimum, médiane et maximum, et
    `credit_depuis`.
  - **Pas d'Investment Grade européen** : aucune série « Euro Corporate » n'a pu être vérifiée sur FRED. Ce champ reste vide en
    Europe.
  - **Si la série est refusée ou vide** : un avertissement est donné, rien n'est publié, et l'appli garde la note « données
    américaines ». La vérification se fait au premier passage, car FRED n'est pas joignable depuis l'environnement de
    développement.
- **Appli, en Europe** :
  - Onglet « Marché et crédit » :
    - carte du crédit de la zone euro, en High Yield seulement ;
    - courbe du High Yield euro, avec le High Yield américain en comparaison ;
    - VIX titré « (États-Unis) » ;
    - pas de Z-Score, car il n'est calculé que pour les titres américains.
  - Accueil, « Humeur du marché » : le crédit compté est celui de la zone euro.
- **Aucune décision du portefeuille n'en dépend** : ces indicateurs sont affichés, jamais utilisés par l'optimisation.
- **Amendement du 07/12/2026 (lecture, écrit avant le code ; UX § 21)** : la zone « Tendu » ne parle plus de « stress sur le
  crédit », mais d'un crédit « plus cher qu'à l'habitude récente ». Le rang ne porte que sur environ 3 ans : il situe le spread
  dans cette période, il ne mesure pas un stress au sens historique. La jauge montre le rang en % (« jours où le crédit coûtait
  moins cher ») et non plus une médiane du rang, qui vaut 50 par construction. La vraie médiane du spread s'écrit sous chaque
  spread. Seuils et calculs inchangés.

### 4.51 Révision : une liste de moins de 3 mois n'est pas revue au changement de semestre (protocole écrit le 07/12/2026, AVANT le code ; règle de calendrier, aucun essai)

- **Constat** : le serveur fige une nouvelle liste au premier passage de chaque semestre (janvier, juillet), quel que soit
  l'âge de la précédente.
  - Au premier passage de janvier 2027 (le 4), l'Europe serait revue **un mois** après sa première liste (03/12/2026), et
    les États-Unis **6 semaines** après la leur (19/11/2026).
  - L'utilisateur a choisi une révision **1 à 2 fois par an** (§ 4.9), parce que chaque révision coûte des ordres et, sur
    le compte-titres, l'impôt des plus-values (§ 4.45). Une liste revue après un mois va contre ce choix.
- **Règle** : une liste figée dans les **3 mois avant un changement de semestre** (à partir du 1er octobre, ou du 1er avril)
  vaut aussi pour le semestre suivant.
  - Formellement : le semestre couvert par une liste datée *d* est celui de *d* + 3 mois. Une nouvelle liste n'est figée
    qu'au premier passage d'un semestre **postérieur** au semestre couvert par la dernière liste.
  - Une liste vit donc entre 3 et 9 mois, jamais moins de 3.
  - Une première liste (aucune liste avant) est toujours figée.
- **Aujourd'hui** : les listes du 19/11/2026 (États-Unis) et du 03/12/2026 (Europe) couvrent le premier semestre 2027.
  Pas de révision le 4 janvier ; la suivante est au premier passage de juillet 2027 (7 à 7,5 mois d'âge).
- **Rythme « tous les ans »** : l'appli prend la liste la plus récente qui couvre un semestre de janvier (avant : la plus
  récente faite de janvier à juin). Aujourd'hui, c'est la même liste de novembre ou décembre 2026, jusqu'en janvier 2028.
- **Prévision de volatilité de la liste** (amendement du § 4.49) : « la révision du semestre en cours » devient « la liste
  en vigueur », c'est-à-dire la dernière liste tant qu'aucune nouvelle n'est due. Rien ne change en pratique : les deux listes
  ont déjà leur prévision.
- **Appli** :
  - « prochaine révision le … » et les rappels du téléphone tiennent compte du semestre couvert par la dernière liste
    (aujourd'hui : 1er juillet 2027, ou 1er janvier 2028 au rythme annuel) ;
  - la phrase dit pourquoi quand une révision est sautée : « La liste du 3 déc. 2026, de moins de 3 mois en janvier, vaut
    aussi pour ce semestre. »
- **Backtests et laboratoire** : leurs révisions tombent tous les 6 mois à partir d'un début de semestre ; une liste n'y a
  jamais moins de 3 mois au changement de semestre. La règle ne s'y applique pas, et aucun résultat ne change.
- **Rééquilibrage entre deux révisions** : inchangé (seulement si une ligne dépasse le seuil).

### 4.52 Z-Score d'Altman depuis les comptes SEC, et essai du filtre de détresse (protocole écrit le 07/12/2026, AVANT le code et AVANT tout résultat)

- **Constat** : le Z-Score vient d'Alpha Vantage, dont l'offre gratuite ne sert que 12 entreprises. La carte « Quelles
  entreprises sont fragiles ? » couvre 12 titres américains sur 529.
  - **Le filtre de détresse n'a jamais été testé.** Le portefeuille écarte les titres sous 1,81 (hors secteur financier,
    § 4.42). Avec 12 scores, il n'écarte aujourd'hui **aucun** titre : seul JPMorgan est sous le seuil, et il est exempté.
  - Calculer le Z-Score de tout le S&P 500 mettrait ce filtre en marche sur des dizaines de titres : sociétés de services
    collectifs, foncières, compagnies aériennes, distributeurs… C'est un changement de méthode. Il ne se fait pas sans essai.
- **Calcul** (formule d'origine d'Altman, 1968, celle des seuils 1,81 et 2,99 déjà affichés) :
  - Z = 1,2 A + 1,4 B + 3,3 C + 0,6 D + 1,0 E, avec, dans les comptes déposés à la SEC (balises XBRL) :
    - A = (actif courant − passif courant) / actif total (`AssetsCurrent`, `LiabilitiesCurrent`, `Assets`) ;
    - B = bénéfices non distribués / actif total (`RetainedEarningsAccumulatedDeficit`) ;
    - C = résultat d'exploitation annuel / actif total (`OperatingIncomeLoss` ; à défaut, résultat avant impôt + charges
      d'intérêts) ;
    - D = capitalisation boursière / dettes totales (`Liabilities` ; à défaut, actif total − fonds propres) ;
    - E = chiffre d'affaires annuel / actif total (mêmes balises que la valorisation).
  - **Capitalisation** : cours du jour × nombre d'actions. C'est le nombre implicite du bénéfice par action, comme pour le PER
    (§ 4.5), et à défaut le nombre publié.
  - **Comptes trop vieux** : pas de score si le dernier bilan a plus de 15 mois, ou le dernier exercice annuel plus de
    18 mois.
  - **Aucune valeur imputée** : s'il manque une seule des 5 composantes, pas de score.
  - Un score hors de [−20 ; 150] est tenu pour une erreur d'unité : pas de score.
  - **Secteur financier** (banques, assurances) : pas de score, puisqu'il n'a pas de sens pour ces bilans (§ 4.42).
  - **Mise à jour** : chaque semaine, avec les autres comptes SEC.
  - **Le score d'Alpha Vantage n'est plus publié** dans l'instantané. Le calcul d'Alpha Vantage sert encore à d'autres
    ratios, qui ne changent pas.
- **En attendant le verdict, le filtre est suspendu** : aucun titre n'est écarté pour son Z-Score. Aujourd'hui, il n'écarte
  déjà rien, donc le portefeuille ne change pas. L'appli ne dit plus « écarté : Z-Score sous 1,81 ».
- **Affichage** :
  - fiche d'un titre : le score et la date des comptes utilisés ;
  - onglet Risque, carte « Quelles entreprises sont fragiles ? » : le nombre de titres dans chaque zone, puis les plus
    fragiles d'abord, par 15.
  - **Limite dite** : le modèle a été construit sur des entreprises industrielles. Les services collectifs et les foncières
    ont souvent un score bas par construction (beaucoup d'actifs et de dettes, peu de fonds de roulement), sans être en
    difficulté.
- **Essai « examen_detresse »** (constat avec règle, aucun essai de prévision compté) :
  - **Données** : comptes SEC datés de leur publication (aucune information future), composition historique du S&P 500
    avec les anciens membres (§ 4.22), cours ajustés des dividendes.
  - **Période** : backtest à partir de janvier 2012, quand les comptes XBRL couvrent toutes les grandes entreprises.
  - **Règles de construction** : celles de l'appli. Volatilité hybride, révision tous les 6 mois, rééquilibrage au seuil,
    frais.
  - **Deux portefeuilles** : le conseil (meilleur Sharpe) et « Je limite le risque » à 15 %.
  - **Deux univers par date** : tous les membres ; ou les membres sans les titres de Z-Score < 1,81 à cette date (hors
    secteur financier, Z inconnu gardé).
  - **Règles de décision, fixées avant le résultat** : le filtre est **gardé et appliqué avec le Z-Score SEC** seulement si
    toutes sont vraies.
    - R0 : il écarte réellement des titres (médiane d'au moins 1 titre écarté par date).
    - Pour **chacun** des deux portefeuilles :
      - R1 : la volatilité réelle n'augmente pas de plus de 0,5 point ;
      - R2 : la perte maximale n'est pas plus lourde de plus de 2 points ;
      - R3 : la rentabilité nette ne baisse pas de plus de 0,5 point par an.
  - **Sinon**, le filtre est **retiré** (la règle du § 4.42 tombe avec lui) et le Z-Score reste affiché sans rien décider.
  - **Constats rapportés** : part des candidats avec un score, par année ; nombre et secteurs des titres écartés ;
    rentabilité, volatilité et perte maximale des deux univers ; ordres par an.
- **Vérification du calcul** : au premier passage, les scores SEC sont comparés aux 12 scores d'Alpha Vantage (même formule,
  dernier exercice). Tout écart de plus d'un point est expliqué dans les résultats.
- **Europe** : pas de comptes SEC, donc pas de score ; rien ne change.

#### Résultats du 07/12/2026 (premier passage) et décision

- **Couverture** : 370 Z-Scores sur 515 entreprises (sync du 07/12). Les autres sont les banques et assurances (exclues exprès)
  et les entreprises dont une composante manque (pas de valeur imputée).
- **Comparaison avec Alpha Vantage** (12 titres) :
  - AAPL 12,98 contre 12,97 ; MSFT 8,29 contre 8,47 ; AMZN 5,75 contre 5,83 ; UNH 2,93 contre 2,94 : même résultat.
  - **Écarts de plus d'un point** : NVDA 25,9 contre 49,0 ; LLY 8,7 contre 10,7 ; TSLA 14,1 contre 17,9 ; META 6,3 contre 8,5.
    Le score SEC est toujours le plus bas.
  - **Cause, lue dans le code** : le calcul Alpha Vantage (`data_pipeline.ratios_depuis_bilans`) prend le bilan du dernier
    exercice annuel ; le calcul SEC prend le dernier bilan publié, souvent trimestriel. Chez ces entreprises en forte
    croissance, l'actif et les dettes ont grossi depuis l'exercice annuel : les ratios rapportés à l'actif et le rapport
    capitalisation / dettes baissent. Les quatre restent très au-dessus de 2,99 (zone saine) : aucun ne change de zone.
  - Le calcul SEC est gardé tel quel : il utilise le bilan le plus récent, ce qui est plus prudent.
- **Essai « examen_detresse »** (janvier 2012 à juillet 2026, 14,4 ans, avec les anciens membres) :

  | | Sans filtre | Avec filtre | Écart | Tolérance |
  |---|---|---|---|---|
  | Conseil : rentabilité nette | 14,90 %/an | 14,63 %/an | −0,27 pt | −0,5 pt ✅ |
  | Conseil : volatilité | 26,59 % | 26,64 % | +0,05 pt | +0,5 pt ✅ |
  | Conseil : perte maximale | −41,7 % | −42,9 % | −1,3 pt | −2 pts ✅ |
  | Risque 15 % : rentabilité nette | 13,39 %/an | 12,59 %/an | **−0,79 pt** | −0,5 pt ❌ |
  | Risque 15 % : volatilité | 18,44 % | 18,49 % | +0,05 pt | +0,5 pt ✅ |
  | Risque 15 % : perte maximale | −34,5 % | −35,2 % | −0,8 pt | −2 pts ✅ |

  - R0 est vrai : le filtre écarte 50 titres par date en médiane (de 21 à 81 ; 65 à la dernière date).
  - **R3 échoue pour « Je limite le risque »** : il perd 0,79 point par an, au-delà de la tolérance de 0,5.
  - Le filtre ne réduit ni la volatilité ni la perte maximale : il coûte sans protéger.
- **Décision, selon la règle fixée avant le résultat : le filtre de détresse est retiré.** La règle du § 4.42 tombe avec lui.
  Le Z-Score reste affiché (fiche d'un titre, carte « Quelles entreprises sont fragiles ? »), comme information seulement :
  il ne décide plus rien.
- **Constats, pour mémoire** :
  - Titres écartés en moyenne par date : environ 21 services collectifs (électricité, gaz, eau), la limite annoncée plus
    haut ; environ 28 anciens membres sans secteur connu ; puis environ 6 industriels, 5 en consommation discrétionnaire,
    5 en technologie.
  - **Défaut de l'essai** : le secteur n'est connu que pour les membres actuels. Les anciens membres financiers (banques et
    assurances sorties de l'indice) n'ont donc pas été exemptés et ont pu être écartés à tort. Ce défaut pousse plutôt contre le
    filtre. La décision n'est pas refaite pour autant : un nouvel essai demanderait un nouveau protocole écrit avant, avec
    le secteur des anciens membres, et le statu quo (aucun filtre) ne change rien au portefeuille actuel.
  - Part des membres hors finance avec un score : de 44 % en 2011 à 77 % en 2026 (avant 2020, bien des anciens membres
    n'ont pas de comptes XBRL complets).

### 4.53 Plafond par secteur : essai au laboratoire (protocole écrit le 07/12/2026, AVANT le code et AVANT tout résultat)

- **Constat** : une ligne ne dépasse jamais 20 %, mais rien ne limite un secteur.
  - Le portefeuille européen du 04/12/2026 met **34 %** dans les financières (banques, assurances).
  - L'américain met 20 % dans la technologie.
  - Une crise propre à un secteur toucherait alors un tiers du portefeuille européen d'un coup.
- **Question** : un plafond par secteur réduit-il ce risque sans dégrader le reste ?
- **Une seule valeur, fixée avant l'essai : 30 % par secteur** (classement GICS, 11 secteurs). C'est à peu près le poids
  du plus gros secteur du S&P 500 (la technologie) : le plafond ne force pas à s'écarter du marché américain, il interdit
  seulement de le dépasser. Une seule valeur évite de choisir après coup la plus flatteuse.
- **Calcul** : même optimiseur (FISTA, au plus 12 lignes, chacune entre 3 % et 20 %). La projection à chaque pas tient
  compte du plafond de chaque secteur ; elle reste exacte, car les secteurs ne se recouvrent pas.
  - Si des titres imposés par l'utilisateur dépassent à eux seuls 30 % dans un secteur, le plafond de ce secteur monte à
    leur total.
- **Essai « examen_plafond_secteur »**, aux États-Unis et en Europe (`…_eu`) ; constat avec règles, aucun essai de prévision
  compté :
  - **Règles de construction** : celles de l'appli. Volatilité hybride, révision tous les 6 mois, rééquilibrage au seuil,
    frais.
  - **Période** : États-Unis depuis 2006, avec les anciens membres du S&P 500 ; Europe depuis 2011.
    - En Europe, seuls les titres encore cotés sont connus, ce qui flatte les rendements (§ 42.3). Le biais est le même
      avec et sans plafond : seule la différence compte.
  - **Deux portefeuilles** : le conseil (meilleur Sharpe) et « Je limite le risque » à 15 %. Chacun est construit avec et
    sans plafond.
  - **Règles de décision, fixées avant le résultat, pour chaque marché séparément** : le plafond est adopté sur un marché
    seulement si toutes sont vraies.
    - R0 : il agit. Sans plafond, le plus gros secteur du conseil dépasse 30 % dans au moins 20 % des révisions.
    - Pour **chacun** des deux portefeuilles :
      - R1 : la volatilité réelle n'augmente pas de plus de 0,5 point ;
      - R2 : la perte maximale n'est pas plus lourde de plus de 2 points ;
      - R3 : la rentabilité nette ne baisse pas de plus de 0,5 point par an.
  - **Constats rapportés** :
    - part des révisions où un secteur dépasse 30 % sans plafond, et secteurs en cause ;
    - poids du plus gros secteur, en médiane et au maximum ;
    - rentabilité, volatilité, perte maximale et ordres par an, avec et sans plafond.
- **Si le plafond est adopté sur un marché** :
  - le serveur et l'appli l'appliquent tous deux, avec le même calcul ;
  - « Ce que j'achète » dit « au plus 30 % par secteur ».
  - **À partir de la prochaine révision seulement** : la liste figée porte le plafond (`plafond_secteur` dans la révision),
    et l'appli ne l'applique qu'aux listes qui le portent. Le portefeuille en cours ne change pas avant la révision.
- **Sinon**, rien ne change. Le poids du plus gros secteur reste affiché.

#### Résultats du 07/12/2026 et décision

- **Europe** (juin 2011 à juin 2026, 15,2 ans, survivants seulement) :
  - R0 : sans plafond, le plus gros secteur du conseil dépasse 30 % dans **71 %** des 31 révisions (industrie 7 fois,
    technologie 7, financières 6) ; médiane 33 %, maximum 58 %.

  | | Sans plafond | Avec plafond | Écart | Tolérance |
  |---|---|---|---|---|
  | Conseil : rentabilité nette | 25,20 %/an | 26,00 %/an | +0,80 pt | −0,5 pt ✅ |
  | Conseil : volatilité | 22,52 % | 22,05 % | −0,47 pt | +0,5 pt ✅ |
  | Conseil : perte maximale | −38,6 % | −37,7 % | +0,9 pt | −2 pts ✅ |
  | Risque 15 % : rentabilité nette | 24,89 %/an | 24,47 %/an | −0,42 pt | −0,5 pt ✅ |
  | Risque 15 % : volatilité | 21,12 % | 21,21 % | +0,09 pt | +0,5 pt ✅ |
  | Risque 15 % : perte maximale | −38,8 % | −38,3 % | +0,5 pt | −2 pts ✅ |

  - Les rendements sont flattés par les survivants (§ 42.3), avec et sans plafond : seule la différence compte.
  - **Décision : plafond de 30 % par secteur adopté en Europe.**
- **États-Unis** (janvier 2006 à juin 2026, 20,4 ans, avec les anciens membres) :
  - R0 : sans plafond, un secteur dépasse 30 % dans **27 %** des 41 révisions (technologie 6 fois, santé 3) ; médiane 25 %,
    maximum 40 %.

  | | Sans plafond | Avec plafond | Écart | Tolérance |
  |---|---|---|---|---|
  | Conseil : rentabilité nette | 14,87 %/an | 14,47 %/an | −0,41 pt | −0,5 pt ✅ |
  | Conseil : volatilité | 34,45 % | 34,28 % | −0,17 pt | +0,5 pt ✅ |
  | Conseil : perte maximale | −65,3 % | −65,3 % | 0 | −2 pts ✅ |
  | Risque 15 % : rentabilité nette | 13,54 %/an | 12,99 %/an | **−0,55 pt** | −0,5 pt ❌ |
  | Risque 15 % : volatilité | 27,00 % | 27,04 % | +0,04 pt | +0,5 pt ✅ |
  | Risque 15 % : perte maximale | −43,4 % | −44,3 % | −1,0 pt | −2 pts ✅ |

  - **Décision : pas de plafond aux États-Unis** (R3 échoue pour « Je limite le risque », de peu, mais la règle est la règle).
- **Mise en œuvre en Europe** (comme écrit plus haut, à partir de la prochaine révision seulement) :
  - **Serveur** : `marches.EU.plafond_secteur = 0,30`. L'univers publié porte `plafond_secteur` et le secteur de chaque titre
    (`secteurs`). La révision du 1er juillet 2027 (§ 4.51) sera la première liste à les porter.
  - **Conseil du serveur** : calculé avec le plafond seulement si la liste en vigueur le porte (ou si une nouvelle liste est
    enregistrée ce jour-là).
  - **Appli** : même projection que le serveur (exacte, secteurs disjoints). Elle s'applique seulement si la révision en
    vigueur porte `plafond_secteur`. Un secteur inconnu forme un groupe à lui seul. Si des titres que tu as inclus dépassent
    30 % dans un secteur, le plafond de ce secteur monte à leur total.
  - « Ce que j'achète » dit « au plus 30 % par secteur » dès que le plafond s'applique.
  - Aux États-Unis, rien ne change.
- **Remarque** : la volatilité réelle de « Je limite le risque » dépasse 15 % dans ces essais, car ils n'appliquent pas la
  marge apprise (§§ 4.9, 4.30). C'est la même chose avec et sans plafond, ce qui ne fausse pas la comparaison.

### 4.54 Bilans en conditions réelles : ce qu'ils pourront dire, quand, et ce qui en découle (protocole écrit le 07/12/2026, AVANT toute donnée jugée)

- **Pourquoi** : la première prévision enregistrée sera jugée le 13/05/2027. On écrit dès maintenant comment chaque bilan se lira,
  pour qu'aucun résultat ne puisse faire bouger la règle après coup.
  - Ce paragraphe rassemble les règles déjà fixées (§§ 4.4, 4.18, 4.44, 4.49).
  - Il comble deux manques : le bilan à 6 mois n'avait aucune conséquence s'il tournait mal, et la couverture réelle du risque du mois
    n'avait pas de seuil.
  - Il date aussi la première conclusion possible.
- **Inventaire** (dates calculées avec les règles ci-dessous) :

| Suivi | Ce qu'il juge | Enregistré depuis | Premier jugement | Première conclusion possible |
|---|---|---|---|---|
| Risque à 6 mois, États-Unis (§ 4.4) | ordre des risques (IC) : prévision publiée contre volatilité des 3 derniers mois | 18/11/2026 | 13/05/2027 | **20/03/2031** |
| Risque à 6 mois, Europe (§ 4.49) | idem | 04/12/2026 | 31/05/2027 | **07/04/2031** |

*Dates de conclusion révisées le 11/12/2026 par le § 4.82 (inférence EWC) : **09/02/2034** (États-Unis) et **27/02/2034** (Europe) ;
aucune période n'avait encore été jugée.*
| Risque du mois, États-Unis (§ 4.18) | HAR-X contre HAR seul (QLIKE) ; couverture du mauvais cas | 20/11/2026 | 22/12/2026 | **22/06/2027** (26 dates jugées) |
| Portefeuille depuis la révision (§ 4.44) | rentabilité contre la zone attendue vu le marché | chaque révision | dès une séance | jamais : constat seulement |

- **Pourquoi la conclusion à 6 mois est si lointaine** : une prévision à 6 mois enregistrée chaque semaine chevauche les 25 suivantes.
  26 semaines de prévisions ne font donc qu'**une** observation indépendante.
  - La règle du § 4.4 demande au moins 8 périodes indépendantes (`MIN_PERIODES_SIGNAL`, comme au laboratoire), soit 202 semaines jugées.
  - D'ici là, le verdict est « pas encore assez de recul », et les chiffres affichés sont des constats, pas des conclusions.
  - C'est aussi la raison de l'essai multi-horizon (règle 9 du § 4.12) : à 1 mois, le recul s'accumule 6 fois plus vite.
- **Ce qu'on attend, d'après le laboratoire** (re-test du 06/12/2026 ; écrit pour mémoire, ce n'est pas une règle) :
  - **Risque à 6 mois, États-Unis** : IC 0,780 contre 0,738, soit un écart de +0,042. L'IA est meilleure sur 93 % des dates.
  - **Europe** : 0,741 contre 0,712 (+0,029), 87 % des dates.
  - **Ordre de grandeur** : à 8 périodes, le bilan ne verra qu'un écart d'environ +0,03 ou plus.
    - L'avance américaine du laboratoire devrait se voir, si elle tient en réel.
    - L'européenne est à la limite : un « non probant » européen en 2031 ne voudra pas dire que l'IA est moins bonne.
  - **Risque du mois** : le mauvais cas doit être dépassé environ 5 % des fois.
- **Règles de lecture du bilan à 6 mois** (`modele_risque.bilan_reel`, États-Unis et Europe, fixées avant les données) :
  1. Moins de 8 périodes indépendantes : « pas encore assez de recul ». Aucune conclusion. L'appli montre les chiffres et la date de la
     première conclusion possible.
  2. Écart moyen d'IC supérieur à 0,02 (`GAIN_MIN`) et t au-dessus du seuil : « probant ». Le seuil est celui de Student à 5 % avec
     n_eff − 1 degrés de liberté (2,36 à 8 périodes).
  3. **Nouveau** : t sous −seuil, c'est-à-dire IA nettement moins bonne que la volatilité des 3 derniers mois : « moins bon en
     conditions réelles ».
     - **Garde-fou** : la prévision n'est plus publiée, même si le re-test mensuel du laboratoire reste probant. L'appli revient à la
       volatilité historique et le dit. Le réel prime sur le passé, comme au § 4.18.
     - Les prévisions continuent d'être enregistrées et jugées. Si le verdict sort de ce cas, la publication reprend selon les règles
       habituelles (laboratoire probant).
  4. Sinon : « non probant ». La prévision reste publiée tant que le laboratoire la confirme, et l'appli dit que le réel n'a pas confirmé
     l'avance. C'est la même règle que le cas 4 du § 4.18.
- **Risque du mois** :
  - Les règles du § 4.18 sont inchangées.
  - **Nouveau seuil pour la couverture réelle** (constat jusqu'ici) : dès le premier verdict (26 dates jugées), si le mauvais cas a été
    dépassé plus de **7,5 %** des fois (1,5 × 5 %, le seuil du laboratoire, `SEUIL_COUVERTURE`), l'appli avertit : « En conditions
    réelles, ce mauvais cas a été dépassé x % des fois au lieu de 5 % : la baisse réelle peut être plus forte. »
  - Ce n'est qu'un avertissement, sans retrait : comme au laboratoire, la couverture n'est pas une condition de publication.
- **Portefeuille depuis la révision** : inchangé. C'est un constat, jamais une décision : un écart de quelques mois avec l'indice vient
  surtout du hasard.
- **Règles figées** : pour les prévisions déjà enregistrées, plus rien ne change :
  - les seuils : 8 périodes, 0,02, seuils de Student, 26 dates, 7,5 % ;
  - les références : volatilité des 3 derniers mois, HAR seul ;
  - le mode de calcul.

  Tout changement s'écrit d'abord ici. Il ne vaut que pour les prévisions enregistrées après sa date, avec un compte de périodes repris
  à zéro.
- **Mise en œuvre** :
  - `bilan_reel` : verdict « moins bon en conditions réelles » ; date `conclusion_possible`, calculée depuis la première prévision
    (202 semaines, puis 126 séances).
  - `publish` (États-Unis et Europe) : le bilan est calculé avant de publier, et le garde-fou est appliqué (`garde_fou_reel`).
    `vol_ia_publiee` en tient compte, et la raison du retrait est enregistrée.
  - `bilan_reel_mois` : `avertissement_couverture` quand la couverture réelle dépasse 7,5 % après le premier verdict.
  - Appli, onglet Risque, carte « Le modèle de risque est-il toujours fiable ? » :
    - « Première conclusion possible vers mars 2031 » ;
    - badge rouge « moins bon en conditions réelles » ;
    - si la prévision est retirée pour cette raison, la carte le dit au lieu de « Probant ».
  - Appli, carte « Le mois à venir » : l'avertissement de couverture réelle.

### 4.55 Concentration du portefeuille, comparée à l'indice (protocole écrit le 07/12/2026, AVANT le code)

- **Constat** : aux États-Unis, le plafond de 30 % par secteur n'a pas été retenu (§ 4.53). Le portefeuille conseillé peut donc
  peser lourd dans un secteur, et rien ne le montre en face de l'indice.
- **Ce qu'on affiche** : de l'information seulement. Aucune règle de calcul du portefeuille ne change.
  - **Où** : une ligne « Concentration » dans la carte repliée « Détail des N titres » du Portefeuille, sous le tableau.
  - Les parties visibles sans toucher ne changent pas.
  - **Contenu** : la part des 3 premières **sociétés**, puis le plus gros secteur du portefeuille et sa part. Aux États-Unis, son
    poids dans le S&P 500 est donné à côté : « Technologie 38 % (≈ 33 % du S&P 500) ».
  - **Deux catégories d'actions d'une même société** (GOOGL et GOOG, FOXA et FOX, NWSA et NWS) comptent comme une société.
    - Si le portefeuille en détient deux, la ligne le dit, avec la part totale.
    - Constaté en écrivant ce protocole : le portefeuille américain du jour détient GOOG (13,0 %) et GOOGL (12,8 %), soit
      **25,8 % d'Alphabet**. La limite de 20 % par titre est ainsi dépassée pour une même société.
    - La correction de la méthode est traitée à part (§ 4.56), car elle change le portefeuille conseillé.
  - **Part en actions** : seule la part en actions est comptée, sans la poche sans risque, comme pour le plafond du § 4.53.
  - **Europe** : la même ligne, sans poids d'indice, car les capitalisations européennes ne sont pas connues. Quand le plafond de 30 %
    est en vigueur, il est rappelé.
- **Poids d'un secteur dans le S&P 500** : estimé, d'où le « ≈ ».
  - **Capitalisation d'un membre** : cours du jour × nombre d'actions des comptes SEC (`fondamentaux_sec.nombre_actions` : bénéfice ÷
    BPA, toutes catégories d'actions, corrigé des divisions).
  - **Sociétés à deux symboles** (GOOGL et GOOG, FOXA et FOX, NWSA et NWS) : elles ne comptent qu'une fois. Deux symboles du même
    secteur au même nombre d'actions sont une seule société.
  - **Poids** : somme des capitalisations du secteur ÷ somme de toutes les capitalisations connues.
  - **Écart connu** : l'indice pondère par les actions librement échangées (flottant), pas par toutes les actions. Les sociétés
    contrôlées par leurs fondateurs y pèsent un peu moins.
  - **Publication** : chaque semaine avec les comptes SEC, dans `sector_medians.poids_indice`. Seulement si au moins 90 % des membres
    du S&P 500 ont une capitalisation. Sinon, pas de repère, et l'appli n'affiche que la part du portefeuille.
  - **Colonne à créer** (migration V21 de `supabase_schema.sql`) : tant qu'elle n'existe pas, les médianes sont publiées sans le
    repère et le passage est marqué « partiel » avec un avertissement, pour que l'oubli se voie.
- **Contrôle à la mise en ligne** : au premier passage, les poids sont écrits dans le journal et relus, avec les plus grosses
  capitalisations. Une invraisemblance, par exemple une société comptée deux fois, est corrigée avant que le repère soit gardé.

### 4.56 Une société, une seule ligne (règle écrite le 07/12/2026, AVANT le code ; accord de l'utilisateur le même jour ; règle de construction, aucun essai)
- **Constat** (§ 4.55) : le portefeuille américain du jour détient GOOG (13,0 %) et GOOGL (12,8 %), soit **25,8 % d'Alphabet**.
  - Le plafond de 20 % par ligne vise à limiter le poids d'**une société**. Deux catégories d'actions de la même société le contournent.
  - Leurs cours évoluent presque ensemble. Les détenir toutes deux n'apporte aucune diversification : seulement deux ordres au lieu d'un,
    et une société qui pèse plus que la limite.
- **Décision de l'utilisateur** (07/12/2026) : corriger tout de suite, sans attendre la révision de juillet 2027.
- **Règle** : quand deux catégories d'actions d'une même société sont candidates le même jour, **seule la catégorie principale** entre
  dans le calcul du conseil.
  - La catégorie secondaire va dans les « autres titres » (comme les titres hors S&P 500, § 4.39) : on peut toujours l'inclure soi-même.
    Un titre inclus par l'utilisateur est toujours gardé.
  - **Catégorie principale** : la plus ancienne dans l'indice, d'après le fichier de composition (`data/sp500_historique.csv`).
    Le critère est fixé à l'avance et ne dépend ni des cours ni des résultats.

| Société | Principale (dans l'indice depuis) | Secondaire (depuis) |
|---|---|---|
| Alphabet | GOOGL (2006) | GOOG (2014) |
| Fox | FOXA (2004) | FOX (2015) |
| News Corp | NWSA (2013) | NWS (2015) |
| Under Armour (historique, sortie en 2022) | UAA (2014) | UA (2016) |
| Discovery (historique, sortie en 2022) | DISCA (2010) | DISCK (2014) |
| Comcast (historique, 2015) | CMCSA (1996) | CMCSK (2015) |

  - Europe : aucune société n'a deux catégories dans l'univers de la zone euro (vérifié dans `data/zone_euro.csv`). La règle y est
    appliquée de la même façon si le cas se présente un jour.
- **Pourquoi pas un plafond par société dans l'optimisation ?** Le résultat serait presque le même, puisque les deux cours sont presque
  identiques. Mais ce serait une contrainte de plus, et toujours deux ordres à passer. Une ligne par société est plus simple à lire et
  à acheter.
- **Où la règle s'applique** :
  1. **Serveur**, `portefeuille.candidats` : la catégorie secondaire est retirée des candidats quand la principale y est. Elle reste dans
     la liste complète (`tous=True`), donc dans le bloc des autres titres.
  2. **Appli**, calcul fait sur le téléphone : la même règle, **y compris sur la liste figée du 19/11/2026**, sans nouvelle révision.
     - Tant que l'utilisateur ne l'a pas incluse, la catégorie secondaire est retirée du calcul, comme un titre hors S&P 500 non inclus.
     - Son poids se répartit selon l'optimisation habituelle. GOOGL reste limitée à 20 %.
  3. **Laboratoire**, `backtest_risque.backtest` : la même règle sur les membres de chaque date de révision.
     - Les résultats déjà écrits ne sont pas re-jugés (non-rétroactivité, § 4.12).
     - Le prochain re-test l'applique, et l'écart avec le mois précédent est rapporté comme un constat.
- **Si GOOG est déjà détenue** : l'écran des positions la montre hors du conseil, comme tout titre sorti de la liste. « Vendre et
  acheter » propose de la remplacer ; « Sans rien vendre » la garde telle quelle (§ 4.45 : sur le compte-titres, vendre peut coûter
  l'impôt des plus-values).
- **Contrôle à la mise en ligne** : calcul du conseil du jour avant et après la règle. Vérifier qu'Alphabet passe sous 20 %, que GOOG
  apparaît dans les autres titres et que les autres lignes bougent peu.
- **Résultat du contrôle** (07/12/2026, calcul du téléphone sur la liste figée du 19/11/2026, réglages par défaut) :
  - Les deux Alphabet n'apparaissaient que dans la partie **prudente** de la frontière, celle qu'atteint « Je limite le risque ». Le
    meilleur ratio de Sharpe n'en contenait aucune, et le portefeuille publié par le serveur aujourd'hui non plus.

| Risque visé (≈) | Avant : Alphabet | Après : Alphabet | Après : plus grosse société |
|---|---|---|---|
| 9 % | 13,7 % (GOOG 6,9 + GOOGL 6,8) | 8,5 % (GOOGL) | AME 14,2 % |
| 10 à 11 % | **28,2 %** (14,2 + 14,0) | 18,7 % (GOOGL) | BNY 20,0 % |
| 11 % | **25,8 %** (13,0 + 12,8) | 13,1 % (GOOGL) | BNY 20,0 % |
| 15,6 % (meilleur Sharpe) | 0 | 0 | BNY 16,2 % (inchangé) |

  - Aucune société ne dépasse plus 20 %. Au-dessus de 12 % de risque, les portefeuilles sont inchangés.
  - **Coût mesuré** : le portefeuille le plus calme passe de 9,1 % à 9,3 % de risque. L'optimiseur traitait les petits écarts de cours
    entre GOOG et GOOGL comme de la diversification. Ce n'en était pas : le coût est le prix d'une limite enfin respectée.

### 4.57 Toutes les méthodes jugées ensemble : StepM et MCS (protocole écrit le 07/12/2026, AVANT tout code et tout résultat ; § 4.12, règle 5)
- **Origine** : la règle 5 du § 4.12 était restée « à faire » (point 5 du plan d'amélioration du 07/12/2026). Le point 6 du même plan, le test
  multi-horizon (règle 9), avait en fait déjà été mené (§ 4.13, résultat § 10) : seul l'état du tableau était resté faux, il est corrigé.
- **Question** : les décisions en service (l'hybride est publié ; l'IA garde l'ordre des titres ; aux États-Unis et en Europe) tiennent-elles quand on
  juge **toutes** les méthodes en même temps, au lieu de deux par deux avec un seuil corrigé ?
- **Ce que l'essai ne fait pas** : il ne change aucune décision en service (non-rétroactivité, § 4.12). Il donne des constats et une seule alerte (ci-dessous).
- **Données** : le walk-forward commun du re-test mensuel (le même que `examen_hybride` et `examen_ia_contre_har`, mêmes titres, mêmes dates ;
  membres du S&P 500 à chaque date ; Europe : survivants seulement). Aucun nouvel apprentissage.
- **Méthodes** : IA, hybride (publiée), HAR, volatilité 3 mois, EWMA, GARCH(1,1), sur les dates où toutes ont une prévision.
- **Deux pertes, déclarées à l'avance** :
  - **niveau** : QLIKE moyenne par date (perte primaire, § 4.12 règle 12) ;
  - **ordre** : 1 − IC par date (IC = corrélation de rang entre la prévision et la volatilité réalisée, comme `examen_hybride`). L'hybride ayant l'ordre
    de l'IA, l'IA est retirée de cette famille si ses IC sont identiques à ceux de l'hybride (à 10⁻⁹ près) ; sinon elle reste.
- **Rééchantillonnage** : bootstrap par blocs circulaires, blocs de 25 dates (126 jours ÷ 5 jours entre deux dates : la durée du chevauchement des cibles),
  2 000 tirages, graine fixe 0. Les erreurs-types viennent du même bootstrap. **Corrigé avant usage** : blocs de 100 dates, chaque tirage studentisé
  par sa propre erreur-type (voir « Résultat de la vérification de l'outil » ci-dessous).
- **MCS, ensemble des meilleures méthodes (Hansen, Lunde et Nason 2011)** : statistique T_max (écart de chaque méthode à la moyenne des méthodes restantes,
  divisé par son erreur-type). Tant que la p-value est < 10 %, la méthode au plus grand écart est éliminée. La p-value MCS d'une méthode est le maximum
  des p-values jusqu'à son élimination. Rapport, pour chaque perte : l'ensemble à 90 % et la p-value MCS de chaque méthode.
- **StepM (Romano et Wolf 2005)**, studentisé, unilatéral : famille « l'hybride publié bat la référence k », k ∈ {HAR, volatilité 3 mois, EWMA, GARCH},
  pour chaque perte. Taux d'erreur de la famille contrôlé à 5 %. Rapport : les références battues, avec t et seuil bootstrap de chaque étape.
  - Sa première étape est le « reality check » studentisé de White (2000) : elle répond à la question du SPA (« bat-il au moins une référence ? »).
  - La recentration de Hansen (2005), plus puissante, n'est pas implémentée : le test est donc **plus prudent** que le SPA.
- **Comparaison aux règles en service** : à côté de chaque résultat, le verdict actuel (« force de la preuve ≥ 100 % » avec seuil corrigé) et une ligne
  « d'accord » ou « en désaccord ».
- **Alerte (seule règle de l'essai)** :
  - l'hybride publié est **hors** de l'ensemble à 90 % pour l'une des deux pertes : verdict « hybride hors de l'ensemble des meilleures (niveau | ordre) » ;
  - deux re-tests mensuels de suite dans ce cas : verdict « à examiner ». Un examen est alors protocolé **avant** toute modification ;
  - sinon : verdict « hybride parmi les meilleures ».
  - En Europe, la même règle s'applique à l'hybride européen, qu'il soit publié ou non (son verdict est seulement informatif s'il n'est pas publié).
- **Vérification de l'outil, avant toute donnée réelle** (simulation, comme au § 4.12) : 5 méthodes, 920 dates, pertes égales en moyenne avec un bruit
  en moyenne mobile sur 25 dates (le chevauchement), plus un facteur commun.
  - StepM doit rejeter à tort dans **au plus 7 %** des tirages (5 % nominal, tolérance de simulation) ;
  - le MCS doit garder toutes les méthodes égales dans **au moins 85 %** des tirages (90 % nominal) ;
  - une méthode nettement pire (écart de 3 erreurs-types) doit être éliminée dans la plupart des tirages.
  - Si l'une des deux premières conditions échoue, l'outil n'est pas mis en service : on corrige d'abord. Les chiffres de la simulation sont ajoutés
    ici avec le code.
- **Résultat de la vérification de l'outil et correction (07/12/2026, AVANT toute donnée réelle)** : le réglage initial **échoue**, l'outil est corrigé.
  - Réglage initial (blocs de 25 dates, erreur-type estimée une seule fois) : StepM rejette à tort **13 %** des tirages, le MCS ne garde toutes les
    méthodes égales que dans **68 %** (100 tirages). Des blocs plus longs avec la même erreur-type fixe ne suffisent pas (9 à 12 %, 300 tirages) :
    avec peu de blocs, l'erreur-type est elle-même incertaine, le même défaut que la loi normale du § 4.12.
  - **Correction 1** : chaque tirage est studentisé par **sa propre** erreur-type (écart-type de ses blocs ÷ √nombre de blocs). C'est l'équivalent
    bootstrap de la loi de Student de la règle 3.
  - **Correction 2, longueur des blocs** : règle de choix écrite avant de lancer les 1 000 tirages : la plus petite longueur parmi 50, 75 et 100 dates
    qui remplit les deux conditions. Résultats (1 000 tirages, 999 rééchantillons chacun, 920 dates, 5 méthodes) :

| Blocs | StepM, rejet à tort (≤ 7 %) | MCS garde toutes les méthodes égales (≥ 85 %) | MCS élimine la méthode pire | StepM la bat |
|---|---|---|---|---|
| 50 dates | 7,7 % | 84,7 % | 90,6 % | 69,7 % |
| 75 dates | 7,1 % | 86,5 % | 87,2 % | 65,2 % |
| **100 dates (retenu)** | **6,5 %** | **87,6 %** | 83,2 % | 58,9 % |

  - Avec 75 dates, StepM dépasse la limite d'un dixième de point, ce qui est dans le bruit de la simulation (± 0,8 point). La règle est pourtant appliquée
    à la lettre : **blocs de 100 dates** (4 fois le chevauchement), soit environ 9 blocs sur 920 dates. Le contrôle devient plus prudent et un peu moins puissant.
  - **Constats de robustesse** (pas des conditions) :
    - mémoire plus longue que le chevauchement (AR(1) de 0,9 en plus) : 7,5 % de rejets à tort et 86,2 % d'ensembles complets. StepM peut donc être
      un peu généreux si les pertes réelles sont plus persistantes : c'est une raison de plus pour exiger deux mois de suite avant l'alerte ;
    - historique plus court, comme en Europe : 650 dates donnent 4,2 % et 89,1 %, 460 dates donnent 3,5 % et 91,2 %. La taille reste bonne, mais la
      puissance baisse : la méthode pire n'est éliminée que dans 75,8 % et 57,3 % des tirages.
  - Reproduire : `python -c "from thesee import inference as inf; print(inf.simuler_taille())"` (paramètres `T`, `persistance`).
- **Puissance annoncée à l'avance (§ 4.12, règle 2)** : sur le niveau, l'ensemble sera probablement **large** (au § 10, l'écart minimal détectable était
  de l'ordre de 0,16 de QLIKE). Un ensemble qui contient presque toutes les méthodes est donc attendu : ce n'est pas un échec, c'est la limite des
  données déjà constatée. Sur l'ordre, les écarts d'IC entre méthodes sont plus nets : l'ensemble peut être plus étroit.
- **Lecture, écrite à l'avance** :

| Observation | Lecture |
|---|---|
| Hybride dans l'ensemble pour les deux pertes, StepM d'accord avec les règles en service | Les décisions tiennent aussi quand toutes les méthodes sont jugées ensemble |
| Hybride dans l'ensemble, mais StepM ne retrouve pas une référence battue selon la règle en service | Écart entre les deux façons de corriger ; constat écrit, pas de changement |
| Hybride hors de l'ensemble, un seul mois | Constat, à surveiller le mois suivant |
| Hybride hors de l'ensemble deux mois de suite | « À examiner » : examen protocolé avant toute modification |
| L'ensemble contient toutes les méthodes | Les données ne les départagent pas (cohérent avec §§ 8 à 10 sur le niveau) |

- **Mise en œuvre** :
  - `inference.py` : `moyennes_bootstrap` (blocs circulaires), `stepm`, `mcs` ;
  - `examen_risque.controle_ensemble(t)` : pertes par date des deux familles, MCS, StepM, comparaison aux règles en service ;
  - examens `examen_mcs` et `examen_mcs_eu`, ajoutés au re-test mensuel (aucun nouveau walk-forward : ils reprennent celui du mois) ;
  - une ligne dans la carte « Examen approfondi » de l'écran Risque, repliée comme les autres.
- **Limites** : bootstrap à blocs fixes (pas de choix automatique de la longueur) ; recentration du SPA absente ; IC et QLIKE ne sont pas indépendants
  (deux familles rapportées séparément, sans correction entre elles : c'est un constat, pas une décision).

### 4.58 Stop-loss : vendre sous un seuil aide-t-il ? (protocole écrit le 07/12/2026, AVANT tout code et tout résultat ; demande de l'utilisateur)
- **Origine** : l'utilisateur veut savoir quelle perte maximale accepter et imagine un stop-loss, « un prix en dessous duquel je vends ».
  Il demande aussi si l'on peut apprendre du passé un seuil propre à chaque action.
- **Question** : sur la méthode en service, un seuil de vente fait-il mieux que la protection déjà disponible, qui consiste à mettre
  **moins en actions** (poche sans risque, § 4.34) pour la même perte maximale ?
  - C'est la comparaison qui compte. Un stop baisse presque toujours la perte maximale, mais une poche sans risque aussi, sans rien vendre.
- **Puissance annoncée à l'avance (§ 4.12, règle 2)** : de 2006 à 2026, il n'y a que trois grandes crises (2008, 2020, 2022). L'essai
  **décrit** ce qu'auraient fait les stops ; il ne peut pas prouver qu'un stop marchera la prochaine fois. Les règles ci-dessous sont
  donc exigeantes (deux portefeuilles, deux moitiés de la période).
- **Banc d'essai** : celui des §§ 4.52 et 4.53.
  - Méthode en service : hybride, membres du S&P 500 à chaque date (§ 4.22), révision tous les 6 mois, cours dividendes compris.
  - Frais réels (`backtest_reel`). Deux portefeuilles : meilleur ratio de Sharpe, et « Je limite le risque » à 15 %. Départ : 2006.
- **Règles de stop testées** (6, fixées ici ; aucune autre ne sera ajoutée après coup) :

| Nom | Règle | Rachat |
|---|---|---|
| Référence | Aucun stop (méthode actuelle) | — |
| Titre −20 % | Une ligne est vendue si son cours tombe 20 % sous son cours à la dernière révision | À la révision suivante |
| Titre −30 % | Même chose à 30 % | À la révision suivante |
| Titre 1 σ | Seuil propre à chaque titre : 1 fois sa volatilité sur 1 an, mesurée à la révision (bornée entre 10 % et 60 %) | À la révision suivante |
| Titre 1,5 σ | 1,5 fois sa volatilité | À la révision suivante |
| Portefeuille −15 % | Tout est vendu si la valeur tombe 15 % sous sa valeur à la dernière révision | À la révision suivante |
| Portefeuille −20 % | Même chose à 20 % | À la révision suivante |

- **Exécution réaliste** :
  - le seuil est constaté à la clôture d'un jour, la vente se fait à la **clôture du jour suivant** (retard et décalage de cours compris) ;
  - frais d'ordre et écart achat-vente comme les autres ventes ;
  - l'argent vendu reste en liquidités jusqu'à la révision suivante, rémunéré au taux des bons du Trésor à 3 mois de chaque jour (FRED,
    DGS3MO, comme le § 2.1 ; 0 si la série est indisponible, ce qui est écrit dans le résultat) ;
  - entre deux révisions, le rééquilibrage habituel (ligne au-dessus de 25 %) ne rachète jamais une ligne vendue par le stop.
- **Comparaison juste : le mélange de même perte**. Pour chaque règle, on construit le portefeuille de référence mélangé à des
  liquidités (part en actions constante, rééquilibrée chaque jour). La part en actions est choisie pour que ce mélange ait **exactement
  la même perte maximale** que la règle de stop. Le stop n'a d'intérêt que s'il rapporte plus que ce mélange.
- **Règles de décision, fixées AVANT l'essai** : une règle de stop est **retenue comme option** de l'appli (jamais par défaut) si, pour
  **les deux** portefeuilles, sans impôt (PEA) :
  1. **S1** : elle réduit la perte maximale d'au moins 5 points par rapport à la référence ;
  2. **S2** : sa rentabilité nette dépasse celle du mélange de même perte ;
  3. **S3, réplication** : S1 et S2 sont vraies aussi sur chacune des deux moitiés (2006-2015 et 2016-2026), chaque moitié avec son
     propre mélange de même perte.
  - Sinon : « non retenue », et la protection proposée reste la part en actions.
- **Constats (pas des conditions)** :
  - nombre de ventes par stop et par an ; frais ; part du temps passée en liquidités ;
  - **compte-titres** : même calcul avec la flat tax (31,4 %, § 4.45), car un stop réalise les plus-values des lignes vendues ;
  - comportement dans chaque crise : perte pendant la chute, et rentabilité dans les 12 mois après le creux du marché ;
  - écart de rentabilité mensuelle avec la référence : t (EWC, § 4.12 règle 3), et Holm sur les 6 règles.
- **Seuil appris pour chaque action (question de l'utilisateur)** : constat, aucune décision.
  - Titre par titre, sur des fenêtres de 6 mois commençant à chaque révision (janvier, juillet), pour tous les membres du S&P 500 de
    la date.
  - Gain d'une fenêtre avec un seuil θ : si le cours touche −θ, sortie à la clôture du jour suivant ; sinon, fin de la fenêtre.
  - Grille : 10, 15, 20, 25, 30, 40 et 50 %, ou aucun stop.
  - **Apprentissage** sur 2006-2015 (« meilleur » = gain moyen par fenêtre le plus haut ; une action doit avoir au moins 6 fenêtres
    sur la période, sinon elle reçoit le seuil commun), de trois façons :
    1. le meilleur seuil **pour chaque action** ;
    2. le meilleur seuil **commun** à toutes ;
    3. le meilleur multiple k de la volatilité de chaque action (k parmi 0,5 ; 1 ; 1,5 ; 2 ; 3), c'est-à-dire le seuil « régressé » sur
       le risque du titre.
  - **Vérification** sur 2016-2026, données jamais vues : gain moyen par fenêtre et moyenne des 5 % pires fenêtres, pour chaque façon
    et sans stop.
  - **Lecture écrite à l'avance** :
    - si le seuil par action ne fait pas mieux hors échantillon que le seuil commun ou que k × volatilité, c'était du sur-apprentissage :
      chaque action n'a connu que 2 ou 3 grandes chutes en 10 ans, trop peu pour lui apprendre un seuil ;
    - s'il fait mieux, c'est une piste (§ 4.12, règle 7) à confirmer par un protocole séparé, jamais une adoption directe.
- **Mise en œuvre** :
  - `backtest_risque.backtest_reel` reçoit une règle de stop optionnelle (sans règle : calcul identique à aujourd'hui, vérifié par les
    tests existants) et les liquidités rémunérées ;
  - `backtest_risque.melange_meme_perte` ;
  - `backtest_risque.seuils_par_titre` ;
  - examen `examen_stop_loss`, lancé à la main (pas dans le re-test mensuel).
  - L'appli ne change qu'après le résultat, selon la décision.
- **Limites** :
  - pas de choix du moment pour revenir avant la révision (le rachat est fixé à la révision) ;
  - un ordre stop réel peut s'exécuter encore plus bas lors d'un krach d'ouverture ;
  - les fonds sous-jacents de la poche sans risque (livret, fonds euros) sont approchés par les bons du Trésor américains.


### 4.59 Seuils par horizon : combien de temps le cours reste-t-il sous le prix d'achat ? (protocole écrit le 07/12/2026, AVANT tout code et AVANT de connaître le résultat du § 4.58 ; demande de l'utilisateur)
- **Origine** :
  - l'utilisateur veut un seuil (« strike ») **par horizon de détention**, exprimé **par rapport au prix d'achat** ;
  - pour l'obtenir, il propose de tirer **au hasard le moment d'achat** et d'observer **combien de temps** le cours reste ensuite sous
    un niveau donné.
- **Idée** : un seuil franchi un seul jour ne dit presque rien, car les actions passent souvent un moment sous leur prix d'achat.
  - Un seuil utile est un niveau sous lequel une action achetée au hasard **reste rarement longtemps** sur l'horizon choisi.
  - La partie A mesure ce « normal ». La partie B vérifie si vendre quand on en sort aide vraiment.
- **Ce que dit la littérature (à confirmer ici)** : Kaminski et Lo (2014, *Journal of Financial Markets*, « When do stop-loss rules
  stop losses? ») montrent qu'une règle de vente sous un seuil ne rapporte plus que si les rendements ont de l'inertie. Si les cours se
  comportent comme une marche au hasard, elle coûte en rendement moyen. Le résultat n'est donc pas joué d'avance dans un sens ou dans
  l'autre.
- **Données** :
  - membres du S&P 500 à chaque date (§ 4.22), une seule ligne par société (§ 4.56) ;
  - cours dividendes compris ; un titre retiré de la cote garde son dernier cours ;
  - achats du 01/01/2006 à la dernière date possible.
- **Tirages au hasard** (graine fixée à 0) :
  - pour chaque horizon, **100 000 achats** : une date tirée uniformément parmi les séances, puis un titre tiré uniformément parmi les
    membres de ce jour ;
  - un titre doit avoir un cours ce jour-là et au moins 120 séances de cours sur l'année précédente, pour mesurer sa volatilité.
- **Horizons** : 1 mois (21 séances), 3 mois (63), 6 mois (126) et 1 an (252).
- **Seuils examinés** : le prix d'achat lui-même, puis 5, 10, 15, 20 et 30 % en dessous.
- **Classes de risque**, selon la volatilité sur 1 an avant l'achat : calme (moins de 20 %), moyenne (20 à 35 %), agitée (35 % et plus).

**Partie A, la carte du temps sous le prix (constat, aucune décision)**
- Pour chaque horizon, classe et seuil :
  - part des achats qui passent sous le seuil au moins une fois ;
  - nombre de séances passées sous le seuil : médiane, 75e et 90e centiles ;
  - **plus longue série** de séances consécutives sous le seuil : 90e centile ;
  - chez ceux qui l'ont franchi, part qui finit l'horizon au-dessus du prix d'achat, et rendement moyen à la fin.
- **« Seuil tenu » de l'horizon** (la réponse à « déterminer des seuils ») : le niveau sous lequel **seuls 10 % des achats au hasard
  restent 10 séances d'affilée** (aussi donné pour 5 %).
  - Calcul : pour chaque achat, on prend le niveau le plus bas sous lequel le cours est resté 10 séances consécutives (le minimum, sur
    l'horizon, du plus haut de 10 séances glissantes). Le seuil est le 10e centile de ce niveau.
  - Il est donné par horizon et par classe, sur toute la période puis sur chaque moitié (2006-2015, 2016-2026), pour voir s'il est
    stable.

**Partie B, vendre quand le seuil est tenu aide-t-il ? (décision)**
- **Règle testée** (une seule par horizon, fixée ici) :
  - vendre une ligne quand son cours reste **10 séances d'affilée** sous le seuil tenu de son horizon et de sa classe ;
  - constat à la clôture de la 10e séance, vente à la clôture suivante ;
  - liquidités au taux des bons du Trésor à 3 mois (comme le § 4.58) jusqu'à la fin de l'horizon.
- **Apprentissage et vérification** :
  - les seuils sont appris sur les achats dont l'horizon finit **avant le 01/01/2016** ;
  - ils sont jugés sur les achats faits **à partir du 01/01/2016**, jamais vus.
- **B1, achats au hasard** (pour chacun des 4 horizons) :
  - on compare la règle à un **mélange de même pire risque** : garder le titre pour une part *a*, le reste en liquidités ;
  - *a* est choisi pour que la moyenne des 5 % pires achats soit la même que celle de la règle (même idée que le mélange de même perte
    du § 4.58).
  - La règle est **retenue à cet horizon** si :
    1. son gain moyen dépasse celui du mélange ;
    2. l'écart est significatif : t EWC sur l'écart moyen par mois d'achat, chevauchement de l'horizon pris en compte (§ 4.12, règle 3),
       Holm à 5 % sur les 4 horizons ;
    3. l'écart est positif dans **chacune des 3 classes**, chaque classe avec son propre mélange.
- **B2, le vrai portefeuille** (horizon 6 mois, celui de la révision) :
  - même banc que le § 4.58 (hybride, révision tous les 6 mois, frais réels, deux portefeuilles) ;
  - règle « titre tenu » : seuils de 6 mois de chaque classe appris avant 2016 ; prix de référence = cours à la révision, qui est le prix
    d'achat de la période ;
  - jugée sur **2016-2026 seulement**, contre le mélange de même perte, avec les règles S1 (au moins 5 points de perte maximale en
    moins) et S2 (rentabilité nette au-dessus du mélange) du § 4.58, pour les deux portefeuilles.
- **Décision** :
  - la règle devient une **option** de l'appli, jamais par défaut, seulement si **B1 la retient à 6 mois et B2 passe** ;
  - sinon : « non retenue ».
  - Dans les deux cas, la carte de la partie A peut servir de **repère** (« une action calme achetée au hasard passe en général N jours
    sous −X % en 6 mois »).
  - Toute modification de Portefeuille ou d'Accueil fera d'abord l'objet de questions à l'utilisateur.
- **Essais comptés** : 5 (4 horizons en B1, plus B2).
- **Constats** (pas des conditions) :
  - rendement restant après le déclenchement, comparé aux liquidités sur la même durée ;
  - si le titre continue en moyenne de monter après la vente, vendre coûte.
- **Limites** :
  - les achats au hasard se chevauchent : les centiles sont exacts sur l'échantillon, mais une seule période de crise pèse lourd ;
  - les classes de risque sont fixées à 20 % et 35 % de volatilité, sans réglage ;
  - la règle de 10 séances et le centile de 10 % sont des choix faits ici, avant le résultat, et ne seront pas ajustés après.
- **Mise en œuvre** :
  - `backtest_risque.tirages_achats`, `carte_temps_sous`, `seuils_tenus`, `regle_tenue` ;
  - stop « titre_tenu » dans `backtest_reel` ;
  - examen `examen_seuils_horizon`, lancé à la main.


### 4.60 Patterns à court terme après une chute (protocole écrit le 07/12/2026, AVANT tout code et tout résultat ; demande de l'utilisateur)
- **Origine** : l'utilisateur pense qu'à court terme on doit pouvoir repérer des patterns. Il a validé la liste proposée (« vas-y »),
  qui est fixée ici.
  - Les figures de graphique, le comportement autour des résultats trimestriels et les hausses n'en font pas partie. Chacun
    demanderait son propre protocole.
- **Question** : après une forte chute d'une action, son rendement des jours suivants s'écarte-t-il de façon prévisible de ce
  qu'expliquent le marché et son bêta ? On cherche un rebond ou une poursuite de la baisse. L'écart doit être :
  - **assez net** pour ne pas venir du nombre de patterns essayés ;
  - **reproduit** sur des années jamais vues ;
  - **plus grand que les frais** d'un aller-retour.
- **Déjà mesuré** :
  - le modèle de classement à 1 mois (14 indicateurs, dont la performance du dernier mois et le RSI) n'a pas d'avantage
    (§ 4.2 et suivants, verdict « aucun » au 07/12/2026) ;
  - le § 46 montre un rebond après 10 séances passées sous un seuil.
  - Cet essai vise des **événements rares**, qu'une moyenne sur toutes les actions peut noyer.
- **Données** :
  - membres du S&P 500 à chaque date (§ 4.22), une ligne par société (§ 4.56) ;
  - cours dividendes compris, de 2006 à la dernière date ;
  - indice : SPY, dividendes compris.
  - **Filtre de qualité, fixé ici** : un événement dont la fenêtre contient un mouvement d'un jour de −45 % ou moins, ou de +80 % ou
    plus, est écarté comme erreur de cours possible. Le nombre d'événements écartés est publié.
- **Événements** (famille fixée, rien n'y sera ajouté après coup) :
  - **chute** : l'action perd au moins X % en N séances, de clôture à clôture, avec X = 5, 10 ou 15 % et N = 1, 5 ou 10 séances.
    Cela donne 9 types.
  - **nature** : « de marché » si le S&P 500 a perdu au moins la moitié de X sur les mêmes séances, sinon « propre à l'action ».
  - L'événement est le **premier jour** où la condition est remplie. La même action ne compte de nouveau pour le même type qu'une
    fois la fenêtre de mesure précédente finie (22 séances), pour ne pas compter dix fois la même chute.
- **Mesure** :
  - **achat** à la clôture du **lendemain** de l'événement (on ne peut agir qu'après avoir vu la chute) ;
  - **horizons** de 5, 10 et 21 séances ;
  - **rendement anormal** : rendement de l'action moins β fois celui du S&P 500. Le β est mesuré sur l'année précédant
    l'événement (au moins 120 séances) et borné entre 0 et 3.
  - **Famille** : 9 types × 2 natures × 3 horizons = **54 patterns**.
- **Statistique** :
  - moyenne par **mois civil** des rendements anormaux des événements du mois, puis t EWC sur cette série (§ 4.12, règle 3).
    Un krach qui déclenche des centaines d'événements ne compte ainsi que pour son mois ;
  - un pattern a besoin d'au moins 30 mois avec événement sur une période pour être testé.
- **Découverte puis confirmation** :
  1. **Découverte**, sur les événements dont la fenêtre finit avant le 01/01/2016 : test bilatéral, Holm à 5 % sur les
     54 patterns. Les patterns retenus sont les **candidats**, avec leur sens (rebond ou poursuite).
  2. **Confirmation**, sur les événements à partir du 01/01/2016 : test unilatéral dans le sens découvert, Holm à 5 % sur les seuls
     candidats.
  3. **Frais** : l'écart moyen confirmé doit valoir au moins **0,5 point** sur l'horizon. Un aller-retour coûte environ 0,2 %
     d'écart achat-vente, plus 2 ordres de 1 € sur une ligne d'environ 1 000 €.
  - Un pattern qui passe les trois étapes est **confirmé**.
- **Usage** :
  - un pattern confirmé devient un **repère** dans l'examen approfondi, jamais un ordre automatique ;
  - l'afficher ailleurs (fiche d'une action, Portefeuille) fera d'abord l'objet de questions à l'utilisateur ;
  - sans pattern confirmé : « aucun pattern exploitable », et les constats sont publiés.
- **Constats** (pas des conditions) :
  - pour chaque pattern et chaque période : nombre d'événements et de mois, écart moyen anormal, part des événements où l'action
    fait mieux que β × marché, rendement brut moyen ;
  - pour les candidats : le sens dans chaque classe de risque (calme, moyenne, agitée, § 4.59) sur la période de confirmation.
- **Lecture écrite à l'avance** : la littérature trouve plutôt un **léger rebond** à court terme (Jegadeesh 1990). Il est plus faible
  sur les grandes valeurs et souvent mangé par les frais. Un résultat « aucun pattern exploitable » serait donc attendu, pas une
  surprise.
- **Essais comptés** : 54.
- **Amendement du 07/12/2026, écrit avant tout résultat : la question précisée par l'utilisateur.**
  - Sa demande : « identifier un pattern du type : après une baisse de x, rebond en y jours ; reprise moyenne après une baisse
    seuil de z % ».
  - La famille et la décision ci-dessus ne changent pas : le test du pattern reste l'écart anormal mesuré à partir du lendemain.
  - On ajoute des **constats**, mesurés depuis la **clôture du jour de la chute** (ce que vit celui qui détient l'action) :
    1. **Reprise moyenne** en y = 5, 10 et 21 séances : rendement brut moyen et médian, décomposé en part du marché (β × S&P 500)
       et part propre à l'action.
    2. **Rebond en y jours** : part des chutes dont le cours retrouve son niveau d'avant la chute en 5, 10 et 21 séances, délai
       médian de ce retour, et part de la chute reprise (médiane).
    3. **Chance normale** : pour la même action, 3 jours tirés au hasard (graine 0), avec la part des cas où elle monte d'autant en
       y séances. « D'autant », c'est la hausse qu'il faudrait pour effacer la chute. Un rebond n'est un pattern que s'il dépasse
       nettement cette chance normale.
    4. **Reprise de l'indice** après ses propres chutes (S&P 500, mêmes seuils), comparée aux liquidités. Il y a peu d'épisodes :
       c'est un constat seulement.
  - Ces constats sont donnés sur 2006-2026, puis sur chaque moitié, par type de chute, nature et classe de risque.
- **Mise en œuvre** :
  - module `patterns.py` : `preparer`, `evenements`, `tester_cellules`, `decision_patterns`, `reprises`, `reprise_indice` ;
  - examen `examen_patterns_court_terme`, lancé à la main.


### 4.61 Après une forte hausse : poursuite ou repli ? (protocole écrit le 08/12/2026, AVANT tout code et tout résultat ; demande de l'utilisateur)
- **Origine** : l'utilisateur demande de « préparer 3 candidats et exécuter », parmi les familles proposées au § 47 : les hausses
  (§ 4.61), les résultats trimestriels (§ 4.62) et les figures de graphique (§ 4.63). Les trois protocoles sont écrits ensemble,
  avant tout code.
- **Méthode** : celle du § 4.60, à l'identique, en remplaçant les chutes par des **hausses**.
  - **Événements** : l'action gagne au moins X % en N séances (X = 5, 10, 15 % ; N = 1, 5, 10).
  - **Nature** : « de marché » si le S&P 500 a gagné au moins la moitié de X sur les mêmes séances, sinon « propre à l'action ».
  - **Mesure** :
    - achat à la clôture du lendemain ;
    - rendement anormal (action − β × S&P 500) sur 5, 10 et 21 séances ;
    - filtre de qualité du § 4.60, et une seule fois par fenêtre (22 séances).
  - **Famille** : 54 patterns.
  - **Décision** :
    - découverte avant 2016, Holm à 5 % sur les 54 ;
    - confirmation à partir de 2016, unilatérale dans le sens découvert, Holm sur les candidats ;
    - au moins 0,5 point d'écart, pour couvrir les frais.
- **Constats**, depuis la clôture du jour de la hausse :
  - reprise moyenne et médiane, décomposée en part du marché et part propre à l'action ;
  - part des hausses « rendues », c'est-à-dire du cours revenu à son niveau d'avant la hausse, en 5, 10 et 21 séances ;
  - **chance normale** : la même baisse atteinte par la même action à 3 dates tirées au hasard.
- **Lecture écrite à l'avance** :
  - à court terme, la littérature trouve plutôt un léger repli après les plus fortes hausses (Jegadeesh 1990) ;
  - après une hausse due aux résultats, elle trouve plutôt une poursuite (voir § 4.62).
  - **Limite** : une offre de rachat fait bondir le cours, qui reste ensuite figé près du prix offert. Cela peut fabriquer une
    « poursuite négative » apparente après les hausses brutales.
- **Essais comptés** : 54.

### 4.62 Résultats trimestriels : la réaction se prolonge-t-elle ? (protocole écrit le 08/12/2026, AVANT tout code et tout résultat)
- **Question** : après une forte réaction du cours à l'annonce des résultats, le cours continue-t-il dans le même sens, au-delà du
  marché ? C'est la « dérive après l'annonce » (Bernard et Thomas 1989).
- **Dates d'annonce** :
  - formulaires 8-K déposés à la SEC avec l'item 2.02 (« Results of Operations and Financial Condition »), à leur date de dépôt ;
  - liste lue sur EDGAR (data.sec.gov/submissions), avec le même User-Agent que les comptes du § 4.52.
  - **Limite** : seules les sociétés qui ont un identifiant SEC aujourd'hui sont présentes. Les sociétés rachetées ou disparues
    manquent, ce qui peut flatter les résultats d'avant 2016.
- **Jour 0** : première séance à partir de la date de dépôt.
  - **Réaction** : rendement anormal (action − β × S&P 500) de la clôture du jour −2 à celle du jour +1. Ces 3 séances couvrent
    une annonce faite avant l'ouverture, pendant la séance, après la clôture, ou un dépôt fait le lendemain de l'annonce.
  - Un seul 8-K 2.02 compte par société dans une fenêtre de 20 séances.
  - La société doit être membre du S&P 500 au jour 0.
  - Filtre de qualité du § 4.60, appliqué du jour −2 à la fin de la mesure.
- **Classes de réaction** : au moins +5 %, au moins +10 %, au plus −5 %, au plus −10 %.
- **Mesure** :
  - achat à la clôture du jour +2, une fois la réaction connue ;
  - rendement anormal sur 5, 21 et 63 séances (63 séances = un trimestre, l'horizon classique de la dérive).
- **Famille** : 4 classes × 3 horizons = **12 patterns**.
- **Décision** : celle du § 4.60 (découverte avant 2016 avec Holm sur les 12, confirmation après, 0,5 point de frais).
- **Constats** :
  - nombre d'annonces par an ;
  - part des réactions d'au moins 5 % en valeur absolue ;
  - réaction moyenne de chaque classe.
- **Lecture écrite à l'avance** : cette dérive a été forte jusqu'aux années 2000. Des travaux récents la trouvent presque disparue
  pour les grandes valeurs (Martineau 2022). « Aucun pattern » est donc le résultat le plus probable.
- **Essais comptés** : 12.

### 4.63 Figures de graphique : cassures et croisements de moyennes (protocole écrit le 08/12/2026, AVANT tout code et tout résultat)
- **Signaux**, définis ici sans aucun réglage :
  1. **Cassure de résistance** : la clôture dépasse le plus haut des 252 séances précédentes, sans nouveau plus haut sur les
     21 séances d'avant (une cassure après une pause).
  2. **Cassure de support** : la clôture passe sous le plus bas des 252 séances précédentes, sans nouveau plus bas sur les
     21 séances d'avant.
  3. **Croisement haussier** : la moyenne des 50 dernières clôtures passe au-dessus de celle des 200 dernières.
  4. **Croisement baissier** : elle passe en dessous.
- **Mesure** :
  - achat à la clôture du lendemain ;
  - rendement anormal sur 5, 21 et 63 séances ;
  - un signal par action et par type tant que la fenêtre de mesure précédente (64 séances) n'est pas finie ;
  - membres du S&P 500 au jour du signal, filtre de qualité du § 4.60.
- **Famille** : 4 signaux × 3 horizons = **12 patterns**.
- **Décision** : celle du § 4.60 (Holm sur les 12 en découverte).
- **Lecture écrite à l'avance** :
  - l'approche du plus haut sur 52 semaines a été associée à une poursuite (George et Hwang 2004) ;
  - les croisements de moyennes ont surtout été étudiés sur les indices, avec des résultats qui s'effacent avec le temps.
- **Essais comptés** : 12.

### Commun aux §§ 4.61 à 4.63
- Les trois essais tournent ensemble : 78 patterns au total, chaque famille avec sa propre correction de Holm.
- Un pattern n'est confirmé qu'après deux corrections successives (découverte, puis confirmation sur des années jamais vues). Le
  risque qu'une famille sans aucun vrai pattern en confirme un par hasard est donc bien inférieur à 5 %.
- **Usage** : un pattern confirmé devient un repère dans l'examen approfondi, jamais un ordre. L'afficher ailleurs passera d'abord
  par des questions à l'utilisateur.
- **Mise en œuvre** :
  - `patterns.py`, généralisé : les hausses, les signaux de graphique et les annonces de résultats ;
  - `fondamentaux_sec.annonces_resultats` (8-K 2.02) ;
  - examens `examen_patterns_hausses`, `examen_patterns_resultats` et `examen_patterns_figures`, lancés à la main.


### 4.64 Explorateur des mouvements et exemples vérifiables (écrit le 08/12/2026, avant le code ; demande de l'utilisateur ; constat, aucun essai)
- **Origine** : l'utilisateur ne peut pas vérifier lui-même les chiffres des §§ 45 à 48, faute d'accès aux cas. Il a choisi :
  - des **exemples réels** sous chaque résultat ;
  - un **explorateur** dans l'appli, qui demande une nouvelle table.
  - Un tableur complet a été écarté : il est difficile à lire sur un téléphone.
- **Nature** : c'est un outil de **constat**. Il ne décide rien et ne compte aucun essai.
  - Les décisions restent celles des §§ 4.60 à 4.63.
  - L'appli le rappelle à côté de chaque chiffre : « constat sur le passé, pas une prévision ; aucun pattern fiable n'a été trouvé ».
- **Mouvements** : chute ou hausse d'au moins X %, en N séances.
  - Le choix est plus large que dans les essais : X = 5, 10, 15, 20 ou 30 % ; N = 1, 5 ou 10 séances, soit 1 jour, 1 semaine ou
    2 semaines.
  - **Origine** : propre à l'action, de tout le marché (même règle qu'au § 4.60), ou les deux.
  - **Univers et filtres** : membres du S&P 500 du jour, une ligne par société, filtre de qualité du § 4.60.
  - **Comptage** : un seul mouvement par action et par type tant que la fenêtre de mesure de 63 séances n'est pas finie.
- **Mesures** : depuis la **clôture du jour du mouvement**, après 5, 21 et 63 séances (1 semaine, 1 mois, 3 mois) :
  - rendement moyen et médian ;
  - pire 10 % et meilleur 10 % ;
  - part des cas en hausse ;
  - part due au marché (β × S&P 500) et part propre à l'action ;
  - part des cas revenus au cours d'avant le mouvement, avec la chance normale (§ 4.60, amendement) ;
  - délai médian de ce retour.
- **Découpage** : 2006-2026, avant 2016, depuis 2016, et par classe de risque (calme, moyenne, agitée, § 4.59).
- **Exemples** : 12 cas tirés au hasard (graine 0) pour chaque réglage de mouvement. Pour chacun : date, action, mouvement réel,
  puis rendement après 1 semaine, 1 mois et 3 mois, et écart au marché sur 3 mois.
  - On compte en séances de bourse : la date et le cours de clôture se vérifient sur n'importe quel graphique.
  - Exemples aussi pour les résultats trimestriels (§ 4.62, mesurés depuis la clôture du jour +1, après la réaction) et pour les
    figures de graphique (§ 4.63, depuis la clôture du jour du signal).
- **Stockage (V22)** : deux tables en lecture publique.
  - `explorateur_mouvements` : une ligne par réglage, avec ses mesures.
  - `explorateur_exemples` : les cas.
  - Elles sont remplies par l'examen `examen_explorateur`, lancé à la main. Chaque passage remplace tout.
- **Limite** : les titres sortis de la cote sans historique disponible manquent (§ 4.22). Pour les résultats trimestriels, les
  sociétés sans identifiant SEC actuel manquent aussi (§ 4.62).


### 4.65 Portefeuille « risqué » à côté du portefeuille « de base » (écrit le 08/12/2026, avant le code ; demande de l'utilisateur ; règles de construction, aucun essai)
- **Demande** : l'utilisateur veut un petit portefeuille plus risqué, avec sa covariance et sa corrélation avec les autres. L'idée est
  de prendre plus de risque, mais à petite échelle.
- **Choix de l'utilisateur** :
  - 10 % du montant ;
  - risque total constant ;
  - essai au laboratoire (§ 4.66) ;
  - quatre poches clairement nommées : « USA · base », « USA · risqué », « Europe · base », « Europe · risqué ».
- **Construction**, sur chaque marché séparément, pour garder le compte-titres et le PEA à part :
  1. **Montants** : le montant de l'objectif du marché est le total. La poche risquée en reçoit p = 10 %, la base 90 %. Sans
     poche risquée, rien ne change.
  2. **Contenu de la poche risquée** : des titres choisis par l'utilisateur parmi les titres suivis du marché (S&P 500, Nasdaq-100 et
     ETF suivis aux États-Unis ; univers européen sur le PEA), à poids égaux.
     - L'appli **ne propose pas** de titres « dynamiques » : aucun signal de rendement n'a été trouvé (§§ 4.2, 45 à 48).
     - Elle montre seulement, pour chaque titre envisagé, son risque et sa corrélation avec la base.
  3. **Risque**, avec la même covariance que la base (3 ans, forme factorielle publiée par le serveur ; prévision IA + HAR si elle est
     en service) :
     - σ_s : risque de la poche risquée ;
     - σ_b : risque des actions de la base ;
     - **covariance** cov = w_sᵀ Σ w_b, **corrélation** ρ = cov / (σ_s σ_b).
  4. **Risque du marché, base et poche risquée ensemble** : σ² = ((1 − p) x σ_b)² + (p σ_s)² + 2 (1 − p) x p cov, où x est la part en
     actions de la base ; le reste de la base est en poche sans risque (§ 4.34).
  5. **Risque total constant** (option, activée par défaut avec la poche risquée) :
     - x est abaissé pour que σ reste égal au risque de la base seule, sans poche risquée ;
     - x est la racine positive de ((1 − p) σ_b)² x² + 2 (1 − p) p cov x + (p σ_s)² − σ_cible² = 0, bornée entre 0 et la part
       d'origine ;
     - si la poche risquée seule dépasse déjà la cible (x = 0), l'appli le dit et conseille une poche plus petite.
  6. **Part du risque de la poche risquée** (décomposition d'Euler) : p (p σ_s² + (1 − p) x cov) / σ². C'est le chiffre « 10 % de
     ton argent, N % de ton risque ».
  7. **Stress** : si la poche risquée perd 50 %, le marché perd p × 50 % = 5 %. On donne aussi la perte de la poche dans les crises
     2008, 2020 et 2022, sur les cours de ses titres, quand ils existent.
  8. **Rentabilité** (hypothèse) : même modèle que la base (§ 7) pour les titres de la poche risquée ; celle du marché est la moyenne
     pondérée.
- **Entre les deux marchés** : la vue d'ensemble (§ 4.46) prend pour chaque marché son risque total, base et poche risquée
  ensemble.
  - Aux États-Unis, ce risque est vu d'euros en appliquant à la base le rapport σ_euros / σ_dollars de la base (§ 4.43). C'est une
    approximation, écrite dans l'appli.
- **Positions** : une position dont le titre est dans la poche risquée est marquée « risqué ».
- **Limites** :
  - les poids sont égaux ;
  - on ne calcule pas de covariance entre la poche risquée américaine et la base européenne autrement que par la corrélation des
    indices (§ 4.46).

- **Amendement du 09/12/2026 (demande de l'utilisateur) : poche risquée automatique**, mode par défaut.
  - L'appli choisit les lignes avec le même calcul que la base (frontière efficiente, mêmes hypothèses, 20 % au plus par ligne,
    même révision), restreint aux actions **Information Technology** du S&P 500.
  - Elle retient le portefeuille au **meilleur ratio rendement / risque** de ce secteur.
  - Les titres ajoutés à la main sont **imposés** : ils gardent au moins le poids minimal.
  - **Ce n'est pas une prévision** des gagnantes : les rendements attendus sont ceux du modèle (§ 7). Au pire, la poche fait comme
    le secteur, avec plus d'ordres qu'un ETF.
  - Le mode « Mes titres » (poids égaux) reste disponible.
  - **Au plus 5 lignes** (10/12/2026, choix de l'utilisateur) : sur 1 000 €, 12 ordres coûtaient environ 1,2 %. Pour que 5 lignes
    ne soient pas toutes forcées à 20 %, une ligne de la poche peut aller jusqu'à 40 %. Les titres ajoutés à la main s'ajoutent à ces
    5 lignes.
  - Les poids de la poche entrent dans la covariance, la corrélation et la part du risque (§ 4.65, points 3 à 6) à la place des poids
    égaux.

### 4.66 Essai : base + 10 % de poche risquée, rejoué depuis 2006 (protocole écrit le 08/12/2026, AVANT le code et tout résultat ; constat)
- **Question** : sur le passé, que fait une poche risquée de 10 % à côté de la base, avec et sans « risque total constant » ?
- **Base** : la méthode en service, « Je limite le risque » à 15 %, révision tous les 6 mois, frais réels, membres du S&P 500 de chaque
  date (§§ 4.22, 4.58).
- **Trois poches risquées**, fixées ici :
  1. **Nasdaq-100** (ETF QQQ) ;
  2. **petites capitalisations** américaines (ETF IWM) ;
  3. **les 10 actions les plus volatiles du S&P 500** à chaque révision, sur 1 an, à poids égaux. C'est un substitut à des choix
     personnels risqués.
- **Trois montages pour chaque poche risquée** :
  - (A) base seule ;
  - (B) 90 % base + 10 % risqué, remis à 10 % à chaque révision ;
  - (C) comme B, mais avec le risque total constant : à chaque révision, la part en actions de la base est abaissée avec les
    covariances de l'année passée, pour que le risque prévu égale celui de la base seule.
- **Mesures**, de 2006 à 2026 :
  - rendement annuel ;
  - volatilité réalisée ;
  - perte maximale ;
  - ratio de Sharpe ;
  - corrélation réalisée entre la poche risquée et la base ;
  - part réalisée du risque venant de la poche risquée ;
  - perte de chaque montage en 2008, 2020 et 2022 (plages du § 4.58).
- **Constat, sans décision** : l'utilisateur a déjà choisi la poche risquée. On vérifie seulement deux points :
  - C tient-il bien le risque de A, en volatilité réalisée et en perte maximale ?
  - Combien B ajoute-t-il au risque ?
- **Frais de la poche risquée** : écart de 0,1 % sur les montants échangés à chaque remise à 10 %, comme pour la base.
- **Mise en œuvre** : `backtest_risque.poche_risquee` ; examen `examen_poche_risquee`, lancé à la main.

### 4.67 Nom et secteur des titres du Nasdaq-100 hors S&P 500 (écrit le 10/12/2026, avant le code ; demande de l'utilisateur ; données, aucun essai)
- **Constat** :
  - la page Wikipédia du Nasdaq-100 n'a plus de tableau des composants lisible, d'après le diagnostic des présentations (UX § 35) ;
  - l'univers US prend donc la liste écrite dans le code, avec **le symbole pour nom** et le secteur **« Inconnu »** ;
  - 13 titres sont touchés, ceux qui ne sont pas aussi dans le S&P 500 : ASML, ARM, AZN, CCEP, GFS, MELI, MSTR, PDD, SHOP, TEAM,
    TRI, TTD, ZS.
- **Conséquences** :
  - la poche Tech automatique (secteur « Information Technology », UX § 30) ne peut pas les choisir ;
  - la fiche les compare à la médiane d'un secteur « Inconnu » au lieu de leurs pairs ;
  - le nom affiché est le symbole.
- **Règle** :
  - pour chaque titre de l'univers US au secteur « Inconnu », ou dont le nom est le symbole, on lit **le nom et le secteur de Yahoo**,
    comme pour l'Europe (§ 4.40) ;
  - le secteur Yahoo est ramené au nom GICS par la même table (« Technology » → « Information Technology », « Healthcare » →
    « Health Care »…) ;
  - si Yahoo ne répond pas, le titre reste tel quel (2 essais par titre).
- **Limite** : le secteur de Yahoo n'est pas exactement le GICS. Il est très proche pour ces grandes entreprises, et c'est la même source
  que pour l'Europe.
- **Ce qui ne change pas** : la liste des membres et la méthode de calcul.
- **Mise en œuvre** : `universe.completer_yahoo`, appelé par `get_univers_complet`, donc à chaque synchronisation.

### 4.68 Poche Tech automatique : S&P 500 et Nasdaq-100 (écrit le 10/12/2026, avant le code ; choix de l'utilisateur ; amendement du § 4.65, aucun essai)
- **Constat** : avec le nom et le secteur corrigés (§ 4.67), la poche automatique ne peut toujours pas choisir ASML ou ARM, pour deux
  raisons :
  - elle calcule sur l'univers figé à la dernière révision (19/11/2026), qui ne contient pas les titres hors S&P 500 ;
  - elle retire aussi ces titres du calcul.
- **Choix de l'utilisateur** : ouvrir la poche aux titres Tech du Nasdaq-100 hors S&P 500, **Strategy (MSTR) comprise**. Strategy est
  classée « Information Technology », mais son cours suit surtout le bitcoin. Elle reste soumise au même calcul et au même plafond.
- **Règle** :
  - **candidats** : les titres du secteur de la poche dans l'univers du jour, qui contient le S&P 500 et les titres du Nasdaq-100 hors
    S&P 500 (ASML, ARM, Shopify, Atlassian, Zscaler, GlobalFoundries, Strategy…), plus les titres ajoutés à la main ;
  - **même calcul** : tangente de la frontière, au plus 5 lignes plus les titres ajoutés, 40 % au plus par ligne, « une société,
    une ligne » (§ 4.56) ;
  - **lignes figées jusqu'à la prochaine révision**. L'univers du jour change chaque jour, et la poche ne doit pas changer avec lui.
    Les lignes sont recalculées seulement si l'un de ces éléments change : la date de révision, le secteur, les titres ajoutés, ou une
    hypothèse du calcul (taux sans risque, prime de risque, poids de l'historique, source de la volatilité) ;
  - **risque de la poche** (corrélation, part du risque, risque total constant) : calculé sur l'univers du jour, qui contient la base
    et la poche. Une ligne de la base absente de l'univers du jour est ignorée, comme pour un titre inconnu ;
  - **base inchangée** : S&P 500 de la révision ;
  - **Europe inchangée** : pas de titres hors indice, donc l'univers de la poche est celui de la base.
- **Ce qui ne change pas** : la part de la poche, le risque total constant, l'alerte au-delà de 25 % du risque.
- **Mise en œuvre** : `mobile/src/poche.ts` (`clePoche`, `candidatsExclus`, `EtatPoche.figee`) et `mobile/src/screens/Portfolio.tsx`.

### 4.69 Crédit : période de comparaison au choix (écrit le 10/12/2026, avant le code ; demande de l'utilisateur ; mesure, aucun essai)
- **Constat** :
  - le crédit est jugé sur la part des jours où l'écart High Yield était plus bas ou égal à celui du jour ;
  - la période est celle que FRED sert, soit depuis juillet 2023 aux États-Unis et décembre 2023 pour la zone euro ;
  - à 3,6 %, le crédit passe « Tendu » sur cette période, alors qu'il reste bas sur le long terme.
- **Demande de l'utilisateur** : un curseur pour choisir la période ; le mot de l'humeur suit ce choix.
- **Crans** : 6 mois · 1 an · **série High Yield entière** (réglage par défaut, identique à aujourd'hui) · 5 ans · 10 ans · 20 ans.
- **Mesure inchangée** : part des jours de la période où l'écart était plus bas ou égal à celui du jour. Les bornes des zones ne changent
  pas : 25 et 75 (`ranges.json`, `spread_pct`).
- **Séries** :
  - 6 mois, 1 an et série entière : High Yield (BAMLH0A0HYM2 aux États-Unis, BAMLHE00EHYIOAS pour la zone euro) ;
  - 5, 10 et 20 ans : **écart Baa américain contre l'État à 10 ans** (FRED BAA10Y). C'est la seule série gratuite assez longue, et le
    labo l'utilise déjà (`modele_regime.py`). Pour l'Europe, elle sert de repère mondial, comme le VIX ;
  - l'écart Baa concerne des entreprises mieux notées que le High Yield, donc ses niveaux sont plus bas. Seul son rang dans la période
    compte ;
  - si la période dépasse les données, le texte donne le début réel (« depuis … »).
- **Publication** : `market_overview.credit_horizons` (jsonb). Pour chaque cran : centile, série, début réel et niveau du jour (points
  de base). `hy_pct_10y` reste, pour les anciennes versions de l'appli.
- **Humeur** : le cran choisi donne la zone du crédit, donc le mot de l'humeur et sa cause. C'est un paramètre de l'utilisateur,
  partagé par l'Accueil et l'onglet Risque.
- **Mise en œuvre** : `fred.py` (BAA10Y depuis 2005), `publish.centiles_credit`, `publish_europe.py`, et l'appli (`CurseurCredit`).

### 4.70 Essai : apports réguliers vers la cible figée ou vers une cible recalculée (protocole écrit le 10/12/2026, AVANT le code et tout résultat ; demande de l'utilisateur)
- **Question** : quand on ajoute de l'argent entre deux révisions (par exemple 200 € tous les 2 mois), vers quelle cible faut-il le
  répartir ?
  - A : la cible de la dernière révision (ce que fait déjà « Sans rien vendre ») ;
  - B : une cible recalculée avec les données du jour de l'apport (« nouvel étalonnage »).
- **Base** : la méthode en service (§ 4.66) : « Je limite le risque » à 15 %, variante hybride, membres du S&P 500 de chaque date,
  révision tous les 6 mois (janvier et juillet), frais réels.
- **Apports** :
  - 200 € au départ, puis 200 € tous les 2 mois, le premier jour de bourse de janvier, mars, mai, juillet, septembre et novembre ;
  - en janvier et juillet, l'apport arrive avec la révision : la remise à la nouvelle cible l'utilise, pareil pour A et B ;
  - la différence entre A et B porte donc sur les apports de mars, mai, septembre et novembre.
- **A** : l'apport va, sans rien vendre, aux lignes de la cible de la dernière révision les plus en retard sur leur poids. C'est la
  même règle que l'appli (`achatsArgentNeuf`).
- **B** : l'apport va, sans rien vendre, aux lignes de la cible recalculée à la date de l'apport. C'est la dernière recommandation du
  backtest, calculée avec les seules données disponibles à cette date. Les titres détenus hors de cette cible sont gardés, sans argent
  neuf.
- **Frais** : 1 € par ordre d'achat (Trade Republic), plus l'écart de 0,1 % sur les montants échangés, comme la base. Variante : 0 €
  par ordre.
- **Mesures**, sur 2006-2026 et sur chaque moitié (2006-2015, 2016-2026) :
  - rendement pondéré par le temps, c'est-à-dire sans l'effet des apports ;
  - volatilité réalisée ;
  - perte maximale ;
  - ratio de Sharpe ;
  - valeur finale ;
  - nombre d'ordres et frais payés ;
  - nombre moyen de lignes.
- **Règle de décision**, écrite avant tout résultat :
  - **B est adopté** s'il n'est pas pire que A au-delà des tolérances habituelles du § 4.52 : volatilité +0,5 point, perte maximale
    −2 points, rendement net −0,5 point ;
  - la règle vaut avec 1 € par ordre, sur 2006-2026 **et** sur chaque moitié ;
  - **sinon, l'appli garde A** (cible figée) pour l'apport.
- **Mise en œuvre** : `backtest_risque.apports_reel` ; examen `examen_apports`, lancé à la main.

### 4.71 Nervosité du marché européen : le VSTOXX, sinon la volatilité réelle de l'Euro Stoxx 50 (écrit le 10/12/2026, avant le code ; choix de l'utilisateur ; mesure, aucun essai)
- **Constat** : sur l'onglet Europe, l'humeur du marché juge la nervosité avec le VIX américain. Yahoo ne donne le VSTOXX, le « VIX
  européen », sous aucun symbole (§ 4.40).
- **Règle**, dans cet ordre, vérifiée par `outils/verifier_marche_europe.py` (workflow « Europe — données ») :
  1. **le VSTOXX**, si une source gratuite donne une valeur de moins de 5 jours et un historique depuis 2007 au moins. On essaie Yahoo
     (déjà refusé), puis le fichier historique publié par STOXX (`h_v2tx.txt`) ;
  2. **sinon, la volatilité réelle de l'Euro Stoxx 50** :
     - écart type des rendements quotidiens des 21 dernières séances, annualisé (× √252) ;
     - calculée sur `^STOXX50E` (Yahoo, depuis octobre 2007), déjà l'indice des crises européennes ;
     - c'est un **substitut** : elle mesure le dernier mois, alors que le VSTOXX anticipe le mois à venir. Le texte le dit.
- **Jugement** : rang de la valeur du jour parmi tous les jours depuis 2007, c'est-à-dire la part des jours où elle était plus basse ou
  égale. Zones à 25 et 75 : calme, normal, stress, comme le crédit. Les deux mesures n'ont pas l'échelle du VIX ; c'est pourquoi on
  juge leur rang, pas leur niveau.
- **Humeur sur l'onglet Europe** : cette mesure remplace le VIX dans le mot et sa cause. Le VIX américain reste dans « Définitions et
  détail », comme repère mondial.
- **Publication** : `market_overview.vol_zone` (jsonb, V25) : valeur, rang, source, début de l'historique. `vix` reste le VIX
  américain, pour les anciennes versions de l'appli.
- **Mise en œuvre** : `outils/verifier_marche_europe.py`, `publish_europe.vol_zone`, et l'appli (`Humeur`, onglet Risque).
- **Vérification du 10/12/2026** (workflow « Europe — données », run n° 48628147536) :
  - Yahoo : toujours aucune donnée (^V2TX, V2TX.DE, ^VSTOXX) ;
  - **fichier STOXX `h_v2tx.txt` : lisible**, VSTOXX 17,39 au 9 décembre 2026, historique depuis le 4 janvier 1999 ;
  - **choix par la règle : le VSTOXX** ;
  - pour mémoire, le substitut aurait donné 20,5 % (volatilité réelle de l'Euro Stoxx 50 sur 21 séances), plus haute que 69 % des
    jours depuis mai 2007 ;
  - le substitut reste en place si le fichier devient illisible ou plus vieux de 5 jours.


### 4.72 Essai : combien de lignes ? 6, 8, 10 ou 12 (protocole écrit le 10/12/2026, AVANT le code et tout résultat ; demande de l'utilisateur)
- **Question** : avec 1 € par ordre et des apports de 200 €, l'appli conseille-t-elle trop de lignes ? Aujourd'hui, c'est 12 au plus
  par marché, chacune entre 3 % et 20 %, un choix de lisibilité jamais essayé au labo (§ 2).
- **Base** : la méthode en service (§§ 4.66 et 4.70) :
  - « Je limite le risque » à 15 %, variante hybride, membres du S&P 500 de chaque date ;
  - révision tous les 6 mois, frais réels ;
  - apports de 200 € tous les 2 mois, sans rien vendre, vers la cible de la révision (règle retenue au § 50).
- **Variantes** : au plus **6, 8, 10 ou 12 lignes**, chacune entre 3 % et 20 %. 12 est la référence actuelle. Seul le nombre maximal
  change, avec le même optimiseur et la même frontière.
- **Mesures**, sur 2006-2026 et sur chaque moitié :
  - rendement pondéré par le temps ;
  - volatilité réalisée ;
  - perte maximale ;
  - ratio de Sharpe ;
  - valeur finale ;
  - ordres et frais par an ;
  - nombre moyen de lignes.
  Pour information seulement : les mêmes mesures sans apports, avec 10 000 € placés en une fois.
- **Règle de décision**, écrite avant tout résultat :
  - le nouveau maximum par défaut est **le plus petit nombre parmi 6, 8 et 10** qui n'est pas pire que 12 au-delà des tolérances du
    § 4.52 (volatilité +0,5 point, perte maximale −2 points, rendement net −0,5 point) ;
  - la règle vaut avec 1 € par ordre et les apports, sur 2006-2026 **et** sur chaque moitié ;
  - si aucun ne passe, 12 reste ;
  - le réglage « Nombre de lignes maximum » de Paramètres reste libre.
- **Mise en œuvre** :
  - `portefeuille.frontiere_lambdas(…, n_max)` ;
  - `backtest_risque.backtest(…, n_max_lignes=(6, 8, 10, 12))`, qui entraîne l'IA une seule fois ;
  - `backtest_risque.apports_reel` ;
  - examen `examen_lignes`, lancé à la main.

### 4.73 Essai : apports sur 2 ou 3 lignes seulement, et PEA en actions entières (protocole écrit le 10/12/2026, AVANT le code et tout résultat ; demande de l'utilisateur)
- **Questions** :
  1. Chaque apport de 200 € va aujourd'hui à toutes les lignes en retard sur leur poids, soit une dizaine d'ordres (§ 50). N'acheter
     que les 2 ou 3 lignes les plus en retard réduit-il les ordres sans faire pire ?
  2. Dans un PEA, on n'achète que des actions entières (UX § 42). Que coûte cette contrainte avec 200 € tous les 2 mois ? Et n'acheter
     que 2 ou 3 lignes à chaque apport y fait-il pire ?
- **Base commune** : la méthode en service (§§ 4.66, 4.70, 51) :
  - « Je limite le risque » à 15 %, variante hybride, 12 lignes au plus ;
  - révision tous les 6 mois (janvier et juillet), ventes permises ;
  - apports de 200 € tous les 2 mois, sans rien vendre, vers la cible de la révision ;
  - remise à la cible entre deux révisions si une ligne dépasse 25 % ;
  - 1 € par ordre et 0,1 % d'écart de prix.
- **Règle « k lignes »** :
  - à chaque apport hors révision, seules les k lignes au plus grand manque reçoivent l'argent, au prorata de leur manque ;
  - le manque se calcule comme dans l'appli : poids cible × (valeur + apport) − valeur détenue ;
  - si ces manques ne suffisent pas à absorber l'apport, le reste va aux mêmes k lignes selon leurs poids cibles ;
  - les révisions ne changent pas.
- **États-Unis** : compte-titres avec fractions d'action, membres du S&P 500 de chaque date, 2006-2026, moitiés 2006-2015 et
  2016-2026.
  - Référence : la règle en service (toutes les lignes en retard).
  - Variantes : k = 2 et k = 3.
- **Europe** : PEA, titres de la zone euro (survivants seulement), 2011-2026, moitiés 2011-2018 et 2019-2026, taux sans risque 2 %.
  - **F** : fractions d'action, toutes les lignes en retard. C'est une référence théorique, pour mesurer le coût des actions
    entières.
  - **E** : actions entières, toutes les lignes en retard. C'est la règle en service dans l'appli (UX § 42).
  - **E2** et **E3** : actions entières, 2 ou 3 lignes.
  - **Actions entières** :
    - à chaque achat (apport et révision), le nombre d'actions est arrondi vers le bas, au prix réel du jour (cours de Yahoo,
      corrigé des divisions d'actions qui ont suivi) ;
    - le reliquat achète une action de plus, une par une, pour la ligne la plus en retard qui reste abordable (même règle que
      l'appli, `completerEntieres`) ;
    - ce qui reste encore est gardé en espèces, sans intérêts, et s'ajoute à l'apport suivant.
  - **Approximation** : les dividendes sont réinvestis dans leur ligne. Dans un PEA, ils arrivent en espèces et attendent l'apport
    suivant ; l'effet est faible.
- **Mesures** :
  - sur toute la période et sur chaque moitié : rendement pondéré par le temps, volatilité réalisée, perte maximale, Sharpe ;
  - sur toute la période :
    - valeur finale ;
    - ordres et frais par an ;
    - nombre moyen de lignes ;
    - écart moyen à la cible : la part du portefeuille mal placée, soit la moitié de la somme des écarts de poids, espèces
      comprises ;
    - part moyenne en espèces.
- **Règles de décision**, écrites avant tout résultat :
  - tolérances du § 4.52 : volatilité +0,5 point, perte maximale −2 points, rendement net −0,5 point ;
  - sur toute la période **et** sur chaque moitié, avec 1 € par ordre.
  1. **États-Unis** : on retient le plus petit k, parmi 2 et 3, qui n'est pas pire que la référence. « J'ajoute de l'argent » ne
     propose alors que les k lignes les plus en retard sur le compte-titres. Si aucun ne passe, rien ne change.
  2. **Europe** : on retient pour le PEA, de la même façon, le plus petit k parmi 2 et 3 tel que Ek ne soit pas pire que E. Sinon,
     rien ne change.
  3. **Coût des actions entières** (E contre F) : mesuré pour information. Le PEA impose les actions entières, il n'y a donc pas de
     choix à faire. Le résultat est écrit ici et transmis à l'utilisateur.
- **Limite connue** : en Europe, les titres sont ceux d'aujourd'hui (survivants seulement, § 4.40). Le biais est le même pour toutes
  les variantes et ne change pas la comparaison.
- **Mise en œuvre** :
  - `backtest_risque.achats_argent_neuf(…, n_lignes)` ;
  - `backtest_risque.prix_nominaux` ;
  - `backtest_risque.apports_reel(…, n_lignes, prix_entiers, coupure)` ;
  - examens `examen_apports_lignes` (États-Unis) et `examen_pea_entieres_eu` (Europe), lancés à la main.

### 4.74 Contrôle : le labo donne-t-il deux fois le même résultat ? (protocole écrit le 11/12/2026, AVANT le code ; suite du § 52.3)
- **Constat** : la même méthode, à 12 lignes au plus, a donné 12,8 %/an au § 51 et 12,6 %/an aux §§ 50 et 52. Les cours ne sont
  pas en cause (§ 52.3), et le code des deux chemins est le même.
- **Contrôle**, dans un seul passage, avec les mêmes données :
  - **A** : le backtest en service (« Je limite le risque » à 15 %, hybride, depuis 2006) ;
  - **B** : exactement le même appel, une seconde fois ;
  - **C** : le même appel, avec `n_max_lignes=(12,)`, le chemin du § 51.
- **Mesures** : pour chaque paire (A-B, A-C) :
  - nombre de dates où la répartition conseillée diffère ;
  - première date qui diffère ;
  - plus grand écart de poids ;
  - nombre de dates où l'ordre de l'IA diffère.
  Et, pour chacun, les apports de 200 € tous les 2 mois (rendement, valeur finale), comme au § 52.
- **Lecture**, écrite avant :
  - **A = B et A = C** : le labo est reproductible dans un passage ; l'écart venait d'un passage à l'autre (machine ou bibliothèques).
    On ne compare alors que des variantes d'un même passage, ce que font déjà toutes les règles ;
  - **A ≠ B** : le calcul n'est pas reproductible dans un même passage. On cherche l'étape : IA ou frontière ;
  - **A = B mais A ≠ C** : le chemin `n_max_lignes` change le résultat. C'est un défaut à corriger, et l'essai du § 51 serait à refaire.
- Rien ne change dans l'appli. **Mise en œuvre** : examen `examen_reproduction`, lancé à la main.

### 4.75 Essai : regrouper les apports dans le PEA (protocole écrit le 11/12/2026, AVANT le code et tout résultat ; demande de l'utilisateur)
- **Question** : en actions entières, 200 € tous les 2 mois laissent en moyenne 4 % du portefeuille en espèces (§ 52.2, E2). Verser
  autant, mais en moins de fois, fait-il mieux ?
- **Base** : la règle en service dans le PEA (§ 52) :
  - titres de la zone euro (survivants seulement), « Je limite le risque » à 15 %, hybride, 2011-2026 ;
  - actions entières, 2 lignes par apport ;
  - révision en janvier et en juillet ;
  - 1 € par ordre, 0,1 % d'écart de prix ;
  - moitiés 2011-2018 et 2019-2026.
- **Variantes**, avec le même total versé par an (1 200 €) :
  - **G2** : 200 € tous les 2 mois (janvier, mars, mai, juillet, septembre, novembre). C'est la règle en service ;
  - **G4** : 400 € tous les 4 mois (janvier, mai, septembre) ;
  - **G6** : 600 € tous les 6 mois, aux révisions seulement (janvier, juillet).
- **Mesures** : celles du § 4.73 (rendement pondéré par le temps, volatilité, perte maximale, Sharpe, valeur finale et sommes versées,
  ordres et frais par an, écart moyen à la cible, part moyenne en espèces).
  - Verser plus tard laisse l'argent moins longtemps placé. La valeur finale le reflète ; le rendement pondéré par le temps, non.
- **Règle de décision**, écrite avant tout résultat :
  - tolérances du § 4.52, sur toute la période **et** sur chaque moitié, contre G2 ;
  - on retient, parmi G4 et G6, celle qui passe avec le moins d'ordres par an. L'appli conseille alors ce rythme dans « J'ajoute de
    l'argent » sur l'onglet Europe, en une phrase ;
  - si aucune ne passe, rien ne change.
- **Mise en œuvre** : `backtest_risque.apports_reel(…, apport, mois_apports)` déjà en place ; examen `examen_pea_rythme_eu`, lancé à
  la main.

### 4.76 Règles de conduite du laboratoire (écrit le 11/12/2026, AVANT le code ; revue de décembre, docs/REVUE_2026-12.md § M1 ; changement de règles, aucun essai)
- **Constat** : chaque essai est écrit d'avance, mais 75 protocoles en 3 semaines, sur le même échantillon 2008-2026, choisis souvent
  au vu des résultats précédents, finissent par trouver des écarts par hasard. Le pré-enregistrement protège un test, pas une suite de
  tests. Et le § 53 mesure un bruit de ±0,2 point par an d'un passage à l'autre, du même ordre que certaines tolérances.
- **Règles, à partir de cette date** :
  1. **Budget d'essais** : au plus **12 essais comptés par année civile**, toutes familles confondues, à partir de 2027. Le décompte est
     tenu au § 1. Un « constat » (aucun essai compté) ne change l'appli que par une règle de non-infériorité écrite d'avance, ou par la
     règle 2.
  2. **Seuil d'effet minimal** : quand une règle **choisit la meilleure** de plusieurs variantes (et non « pas pire que »), un écart de
     rentabilité de moins de **0,6 point par an** (3 fois le bruit du § 53) ne départage rien sans test statistique. À égalité, on garde
     la plus simple ou celle en service. Les décisions déjà prises ne sont pas rouvertes.
  3. **Échantillon de validation** : les cours postérieurs au **31/12/2026** ne servent qu'à confirmer. Un nouveau protocole ne se
     conçoit pas sur eux ; chaque résultat qui couvre 2027 ou plus donne aussi, à part, sa mesure sur cette période, dès qu'elle compte
     au moins 2 ans.
  4. **Empreinte des données** : chaque essai enregistre dans `diagnostics.donnees` le nombre de titres et de lignes de cours, la
     première et la dernière date, et une **empreinte** (SHA-256 tronqué) des cours utilisés. Deux résultats de passages différents ne
     se comparent que si leurs empreintes sont égales, sinon l'écart est attribué aux données (règle du § 53, désormais vérifiable).
  5. **Avant tout nouvel essai**, le protocole dit en une ligne **quelle décision changerait** selon le résultat. Si aucune, c'est une
     note du journal, sans code.
- **Mise en œuvre** : `experiences.empreinte_donnees(raw)`, calculée à chaque chargement de cours (`charger_cours`) ; `_ecrire` ajoute
  à chaque essai les empreintes de tous les jeux de cours chargés pendant le passage (`diagnostics.donnees`, par exemple le S&P 500
  et les midcaps) ; décompte du budget au § 1.

### 4.77 Contrôle des cours avant Markowitz, en production (écrit le 11/12/2026, AVANT le code ; revue de décembre § F10 ; règle de construction, aucun essai)
- **Constat** : le laboratoire nettoie ses données pour HAR-X (§ 4.17), mais le portefeuille conseillé passe directement des cours Yahoo à
  Ledoit-Wolf et à Markowitz. Un cours aberrant (×100 un jour, division d'actions mal ajustée, cours nul) fausse la covariance, le bêta et
  le rendement historique du titre, donc le conseil.
- **Règle** (`portefeuille.controler_rendements`), sur les 3 ans de rentabilités quotidiennes de chaque candidat, avant toute estimation :
  un titre est **écarté du conseil** s'il présente
  1. un cours nul ou négatif ;
  2. une rentabilité quotidienne de plus de **50 %** en valeur absolue alors que l'indice du marché a bougé de moins de **10 %** ce
     jour-là (un krach de marché ne fait pas écarter tout l'univers) ;
  3. une volatilité annuelle sur la période hors de **5 % à 150 %**.
- Un vrai saut de 50 % en un jour (rachat annoncé, faillite) fait aussi écarter le titre : ce n'est pas un titre à acheter ce jour-là,
  la prudence suffit.
- **Publication** : la liste des titres écartés et la raison sont publiées dans `stats.titres_ecartes`. Si plus de **2 %** des candidats
  sont écartés (au moins 5 titres), c'est le signe d'une panne de données : avertissement, et le passage est noté « partiel ».
- **Laboratoire** : inchangé (ses verdicts restent comparables entre eux) ; les titres hors indice (Nasdaq-100, ETF) passent par le même
  contrôle avant d'être publiés pour l'appli.

### 4.78 Bêta : jours sans cours de l'indice retirés, et non comptés à 0 (écrit le 11/12/2026, AVANT le code ; revue de décembre § F3 ; correction, aucun essai)
- **Constat** : `estimations`, `ingredients` et `projeter_hors_indice` mettaient à 0 la rentabilité de l'indice les jours où elle manque
  (`fillna(0.0)`), ce qui tire les bêtas vers 0. Cela arrive surtout en Europe : l'indice (EXSI.DE, Francfort) ne cote pas tous les
  jours où cotent les titres de Paris, Milan ou Madrid.
- **Correction** : le bêta de chaque titre se calcule sur les seuls jours où le titre **et** l'indice ont une rentabilité. Sans indice
  publié, le repli (moyenne des titres) ne change pas.
- **Effet attendu** : nul aux États-Unis (SPY cote tous les jours où cotent les titres du S&P 500), faible en Europe. Laboratoire et
  production changent ensemble (fidélité du § 4.20).
- **Ce qui n'est pas fait ici** : rétrécir les bêtas vers 1 (Blume, Vasicek) changerait les rendements attendus : ce serait un essai.

### 4.79 Essai : rendement attendu sans la part historique (protocole écrit le 11/12/2026, AVANT le code et tout résultat ; revue de décembre § F2 ; règle de non-infériorité, aucun essai compté)
- **Question** : en théorie, maximiser le ratio de Sharpe avec des rendements CAPM redonne le portefeuille de marché. Ce qui écarte le
  conseil de l'indice vient donc surtout des contraintes, du bruit d'estimation et des **10 % de rendement historique sur 3 ans**
  (`POIDS_HISTORIQUE`). Cette part est un pari de tendance non prouvé, du même genre que la présélection retirée au § 4.6.
- **Décision qui changerait** : la valeur par défaut de la part d'historique (serveur et appli), 10 % ou 0 %.
- **Banc d'essai** : celui du § 4.53 (États-Unis, anciens membres compris, 2006-2026, source hybride, révision tous les 6 mois, frais
  d'ordres), portefeuilles `sharpe_max` et `risque_15`.
- **Variantes** : **H10**, en service (90 % CAPM + 10 % historique) ; **H0**, CAPM seul (base `sp500_capm_seul`).
- **Mesures** : rentabilité nette, volatilité, perte maximale, ordres par an ; **erreur de suivi** face à l'indice (écart-type annualisé
  des écarts quotidiens) et **corrélation** quotidienne avec l'indice ; constat, à chaque révision : écart-type entre titres de la part
  CAPM et de la part historique du rendement attendu.
- **Règle de décision**, écrite avant tout résultat : **H0 est adopté** s'il n'est pas pire que H10 au-delà des tolérances du § 4.52
  (volatilité +0,5 point, perte maximale −2 points, rentabilité nette −0,5 point), pour les deux portefeuilles : on retire un pari non
  prouvé s'il ne coûte rien de net (même principe qu'au § 4.6). La décision vaut pour les deux marchés (méthode identique, § 4.40 ; le
  laboratoire européen ne voit que des survivants). Sinon, rien ne change.
- **Mise en œuvre** : paramètre `poids_historique` de `portefeuille.estimations` ; base `sp500_capm_seul` de `backtest_risque.backtest` ;
  examen `examen_capm_seul`.

### 4.80 Essai : la méthode contre un ETF S&P 500 (protocole écrit le 11/12/2026, AVANT le code et tout résultat ; revue de décembre § F1 ; constat avec règle d'affichage, aucun essai compté)
- **Question** : pour un épargnant français, l'alternative réelle au portefeuille conseillé est un **ETF S&P 500 éligible au PEA**. Les
  comparaisons existantes à l'indice (§§ 5 et 7.6) ne sont pas à armes égales : pas d'impôt, pas la même période, pas les mêmes frais.
- **Décision qui changerait** : ce que l'appli dit en tête de la carte « Et un simple ETF ? » (docs/UX_2026-12.md § 49).
- **Banc d'essai** : backtest des États-Unis (anciens membres compris), 2006-2026, 5 000 € au départ, pas d'apport, source « Historique
  3 ans » (réglage par défaut de l'appli), révision tous les 6 mois, 1 € par ordre et 0,1 % d'écart de prix ; portefeuilles
  `sharpe_max` et `risque_15`.
- **Trois placements** :
  - **A — le portefeuille conseillé sur un compte-titres** : impôt des plus-values à 31,4 % (§ 4.45, PMP, report des moins-values, tout
    vendu à la fin) ; **dividendes** : retenue américaine de 15 % et prélèvements sociaux de 18,6 %, soit **33,6 %** de chaque dividende
    (le crédit d'impôt de 15 % efface l'impôt sur le revenu de 12,8 %, sans remboursement de l'excédent). Le dividende net est réinvesti
    dans la ligne et augmente son prix de revient. Le dividende d'un jour est l'écart entre la rentabilité du cours ajusté et celle du
    cours de clôture ;
  - **B — un ETF S&P 500 dans un PEA** : rentabilité de SPY dividendes compris, **moins 15 % des dividendes** (ces ETF suivent l'indice
    « net »), **moins 0,15 % par an** de frais de gestion (prudent : SPY a déjà retiré ses propres frais) ; un ordre au départ ; à la
    fin, **18,6 %** de prélèvements sociaux sur le gain (PEA de plus de 5 ans) ;
  - **C — le même ETF sur un compte-titres** : mêmes rentabilités que B ; à la fin, **31,4 %** du gain.
- **Mesures** : rentabilité annuelle après tout impôt (tout vendu à la fin), volatilité, perte maximale, ordres par an ; écart A − B.
- **Biais connu** : il manque au laboratoire 39 % des membres de 2008 (faillis, rachetés : § 19.1). Ce biais **flatte A**, jamais B
  ni C. La règle est donc **asymétrique**.
- **Règle d'affichage**, écrite avant tout résultat, pour le portefeuille `sharpe_max` :
  - si A ne dépasse pas B de plus de **0,6 point par an** (seuil d'effet minimal du § 4.76) : verdict « **l'ETF a fait au moins aussi
    bien** ». La carte le dit en tête, avec les deux rentabilités : à risque et frais comptés, un ETF dans un PEA est plus simple ;
  - sinon : verdict « **avantage non prouvé** ». La carte donne les chiffres et rappelle que le biais du survivant flatte le
    portefeuille conseillé : l'écart n'est pas une preuve.
  - Ce n'est pas un test statistique : un seul chemin historique, et le biais dans un seul sens.
- **Mise en œuvre** : `backtest_risque.backtest_reel(…, impot_dividendes, px_prix)` ; `backtest_risque.etf_reel` ; examen `examen_etf`.

### 4.81 Essai : bêtas rétrécis vers 1 et covariance à corrélation constante (protocole écrit le 11/12/2026, AVANT le code et tout résultat ; revue de décembre §§ F3, F4 ; aucun essai compté)
- **Question** : deux estimateurs du portefeuille sont bruts alors que la littérature en propose de meilleurs.
  - **Bêtas** : calculés par moindres carrés sur 3 ans, sans rétrécissement. Le rendement attendu CAPM est linéaire en β : l'erreur
    sur β passe telle quelle dans le rendement attendu, puis l'optimiseur la surexploite. Blume (1971, 1975) : les bêtas reviennent
    vers 1 ; β' = 0,67 β + 0,33 prévoit mieux le bêta futur (forme utilisée par les terminaux financiers).
  - **Covariance** : `sklearn.covariance.LedoitWolf` rétrécit vers une identité multipliée par la variance moyenne, donc toutes les
    corrélations vers 0. Pour des actions, dont les corrélations moyennes sont proches de 0,3, la cible d'usage est la **corrélation
    constante** (Ledoit et Wolf, 2004, « Honey, I shrunk the sample covariance matrix »). La forme à 20 facteurs et la source du risque
    gardent les variances de chaque titre : seul l'effet sur les corrélations compte.
- **Décision qui changerait** : l'estimateur du bêta et la cible de Ledoit-Wolf, en production (serveur, `ingredients` publiés pour
  l'appli) et au laboratoire, pour les deux marchés (méthode identique, § 4.40).
- **Banc d'essai** : celui du § 4.79 (États-Unis, anciens membres compris, 2006-2026, source hybride, révision tous les 6 mois, frais
  d'ordres), portefeuilles `sharpe_max` et `risque_15`.
- **Variantes** : **S**, en service ; **B**, bêtas de Blume (base `sp500_blume`) ; **C**, Ledoit-Wolf vers la corrélation constante
  (base `sp500_lw_cc`). Chacune ne change qu'une chose.
- **Mesures** :
  - pour chaque variante et chaque portefeuille : rentabilité nette, volatilité, perte maximale, ordres par an ;
  - **précision du bêta** (pour B) : à chaque révision, pour chaque titre de l'univers avec 3 ans de cours, bêta prévu (brut ou de
    Blume) contre bêta réalisé sur les 126 séances suivantes ; erreur quadratique moyenne ;
  - **précision du risque** (pour C) : à chaque révision, écart absolu entre la volatilité prévue du portefeuille et sa volatilité
    réalisée sur la période de détention ; moyenne.
- **Règle de décision**, écrite avant tout résultat. Une variante est **adoptée** si les deux conditions sont remplies :
  1. **elle estime mieux** ce qu'elle remplace : B réduit l'erreur quadratique du bêta d'au moins **5 %** ; C réduit l'écart moyen
     entre risque prévu et réalisé d'au moins **0,5 point**, pour les deux portefeuilles ;
  2. **elle ne coûte rien** : pas pire que S au-delà des tolérances du § 4.52 (volatilité +0,5 point, perte maximale −2 points,
     rentabilité nette −0,5 point), pour les deux portefeuilles.

  Si B et C sont adoptées toutes les deux, elles sont mises en service ensemble, et un passage de contrôle du laboratoire vérifie
  ensuite que leur combinaison reste non inférieure à S (constat publié ; s'il échoue, seule celle qui réduit le plus son erreur est
  gardée). Sinon, rien ne change.
- **Ce qui n'est pas testé** : le rétrécissement non linéaire (Ledoit et Wolf, 2017, 2020) et le rétrécissement de Vasicek (pondéré par
  la précision de chaque bêta) ; ils ne seraient essayés que si C ou B échouent de peu.
- **Mise en œuvre** : `portefeuille.estimations(…, beta_blume, cible_cov)`, `portefeuille.retrecir_beta`,
  `portefeuille.covariance_ledoit_wolf` ; bases `sp500_blume` et `sp500_lw_cc` de `backtest_risque.backtest` ; examen `examen_estimateurs`.

### 4.82 Inférence harmonisée : variance de long terme EWC partout, y compris rétroactivement (écrit le 11/12/2026, AVANT le code ; revue de décembre § F7 ; décision du propriétaire ; aucun essai)
- **Constat** : depuis le § 4.12, les essais nouveaux corrigent le chevauchement des prévisions par une variance de long terme EWC avec
  ν = min(0,4·T^(2/3), T/(2h)) degrés de liberté, dont la taille a été vérifiée par simulation (5,9 % de rejets à tort pour 5 %
  nominal). Mais une dizaine de calculs plus anciens utilisent encore l'une de deux approximations :
  - **n effectif = nombre de dates / chevauchement**, avec l'écart-type naïf de la série : `modele_risque.evaluer_risque` (re-test
    mensuel de l'IA de volatilité, qui décide de sa publication), `modele_risque.bilan_reel` (suivi réel), `modele_horizon.evaluer`
    (modèles de rendement), `modele_regime`, le faisceau de signaux (`faisceau.stats_signal`) et plusieurs règles d'`examen_risque`
    (hybride, IA contre HAR, sensibilité, autre marché, IA plus informée) ;
  - **Diebold-Mariano avec Newey-West** (`examen_risque.diebold_mariano`), dont le § 4.12 a mesuré qu'il rejette à tort 13 % du temps
    au lieu de 5 %, et dont le seuil prenait ses degrés de liberté dans le n effectif approximatif.
- **Décision du propriétaire (11/12/2026)** : aucun ordre n'a encore été passé ; **la véracité prime sur la stabilité des verdicts
  passés**. La règle de non-rétroactivité du § 4.12 est levée pour cette seule harmonisation.
- **Règle** : toute moyenne d'une série datée dont les termes se chevauchent (écart d'IC, écart de perte, gain de log-loss, taux de
  réussite) est jugée par `inference.t_moyenne(série, h_dates)` :
  - erreur-type tirée de la variance de long terme EWC, ν = min(0,4·T^(2/3), T/(2h)), au moins 2 ;
  - statistique t comparée à la loi de Student à ν degrés de liberté ;
  - le « n effectif » publié devient **ν + 1**, si bien que les seuils existants (`modele_horizon.seuil_t`, Bonferroni ou Holm, règle
    « au moins 8 périodes indépendantes ») s'appliquent à ν degrés de liberté sans autre changement ;
  - intervalles de confiance (faisceau) : moyenne ± quantile de Student à ν degrés × erreur-type EWC.
  - Diebold-Mariano garde son nom et ses sorties, mais son t vient de la même fonction.
- **Pourquoi, vérifié par simulation** (11/12/2026, `tests/test_inference.py`, T = 900 dates, chevauchement de 25 dates, nulle
  vraie, 5 % nominal, 400 tirages) : quand le chevauchement est le **seul** défaut, l'ancienne règle N/h est juste, et même un peu
  prudente (4,0 % de rejets à tort, contre 6,3 % pour l'EWC). Mais dès que la série est persistante au-delà du chevauchement, ce qui
  est le cas des écarts d'IC et de perte de volatilité (régimes de marché), elle rejette à tort de plus en plus souvent :

  | Persistance de la série (AR(1), φ) | EWC | Ancienne règle N/h |
  |---|---|---|
  | 0 | 6,3 % | 4,0 % |
  | 0,5 | 5,3 % | 6,3 % |
  | 0,9 | 6,3 % | 10,8 % |
  | 0,97 | 12,5 % | 27,8 % |

  L'EWC est donc retenue pour sa **robustesse**, pas parce qu'elle serait toujours plus sévère.
- **Effet attendu** : selon la persistance des séries, des t plus petits ou un peu plus grands, et des seuils un peu plus hauts (ν est
  plafonné à T/(2h)). Des verdicts « probant » peuvent tomber, y compris celui qui autorise la publication de la volatilité prévue par
  l'IA. Si c'est le cas, l'appli revient d'elle-même à la volatilité historique (garde-fou existant, § 4.9) : c'est voulu.
- **Ce qui est publié** : un passage complet du laboratoire (re-tests mensuels et examens) est lancé juste après le code ; chaque
  verdict qui change est écrit au **§ 58**, avec l'ancien et le nouveau t. Les anciens résultats restent dans la table `experiences`,
  datés.
- **Suivi réel (§ 4.54)** : ses règles étaient déclarées figées pour les prévisions déjà enregistrées. Aucune période n'a encore été
  jugée (premier bilan en mai 2027) : le changement s'applique à toutes les prévisions, sur décision du propriétaire. Conséquence
  écrite d'avance : il faut ν ≥ 7, donc T/(2h) ≥ 7, soit **353 semaines jugées au lieu de 202**. La première conclusion possible
  recule de mars 2031 à **février 2034**. C'est le prix d'un test qui ne rejette pas à tort.
- **Mise en œuvre** : `inference.t_moyenne` ; appels remplacés dans les modules cités ; `modele_risque.SEMAINES_CONCLUSION` ; tests.

---

### 4.83 Comptes d'Alpha Vantage : une donnée manquante n'est plus un zéro (écrit le 11/12/2026, AVANT le code ; revue de décembre § F10 ; règle de construction, aucun essai)
- **Constat** : `data_pipeline._safe_get` rend **0** pour une ligne de bilan absente. Les ratios calculés depuis Alpha Vantage
  (rentabilité des fonds propres, marge, dette / fonds propres, valeur d'entreprise / EBITDA) ne sont plus affichés que pour les
  titres **sans comptes SEC** (fiche du titre, carte « Est-il cher, rentable, solide ? ») ; le Z-Score d'Alpha Vantage ne sert plus
  qu'à une comparaison dans le journal du cron (§ 4.52). Mais un zéro silencieux y fausse le résultat **sans le signaler** :
  - une trésorerie absente gonfle la valeur d'entreprise ;
  - une dette à court terme absente sous-estime la dette ;
  - une composante absente du Z-Score (EBIT, bénéfices non distribués…) le tire vers le bas ou vers le haut.
  La publication remplaçait ensuite tout 0 par « non disponible », ce qui effaçait aussi les **vrais** zéros (une société sans dette).
- **Règle** :
  1. une ligne absente vaut **inconnue** (`None`), jamais 0 ;
  2. un ratio dont une composante est inconnue est **non publié** ; la dette totale se lit dans `shortLongTermDebtTotal`, sinon comme
     somme de la dette à long et à court terme si **les deux** sont connues ;
  3. le Z-Score d'Alpha Vantage n'est calculé que si ses cinq composantes sont connues (même règle que le Z-Score SEC, § 4.52) ;
  4. la publication ne remplace plus 0 par « non disponible » pour les comptes mis à jour **après** ce changement ; les lignes plus
     anciennes, calculées avec l'ancienne règle, gardent ce remplacement jusqu'à leur rafraîchissement.
- **Ce qui ne change pas** : la formule (Altman 1968), le nombre d'actions du dernier rapport annuel, le choix SEC d'abord. La formule
  Z″ pour les entreprises non industrielles n'est pas reprise : le Z-Score ne décide de rien (§ 4.52) et le secteur financier n'en a
  pas.
- **Graines (revue § M1, point 4)** : constat corrigé, rien à changer. Les modèles fixent déjà leur graine (`random_state=42` pour
  XGBoost, graine pour le CNN et chaque tirage), et le contrôle de reproduction du § 53 donne des résultats identiques dans un même
  passage ; l'écart d'un passage à l'autre vient des données (§ 53), dont l'empreinte est enregistrée avec chaque essai (§ 4.76).

## 8. Résultats de l'essai « XGBoost sur le niveau » (PR #28, lancé le 19/11/2026 23:05 UTC)

Protocole : § 4.10, inchangé depuis son commit. 919 dates de test, du 20/02/2008, 4 fenêtres, n effectif 36,5, seuil de Student corrigé pour 7 essais : **2,86**.

### 8.1 Règles de décision

| Règle | Résultat | Verdict |
|---|---|---|
| 1. Niveau : B bat HAR (force ≥ 100 %) | QLIKE 0,3186 contre 0,3325 ; t = −0,24 ; **force 8 %** | **Échec** (écart non significatif) |
| 2. Placebo ne bat pas HAR (force < 100 % et écart ≥ 0) | QLIKE 0,3293 : **écart −0,0032** (force 8 %) | **Échec à la lettre** (voir 8.3) |
| 3. Crises : ratio B / HAR ≤ 1,10 en 2008-2009 et 2020 | 2008-2009 : 0,94 ; **2020 : 1,30** | **Échec** |
| **Candidate à la publication** | non | **B n'est pas candidate** |

### 8.2 Constats (règles 4 et 5, et variante A)

| Mesure | HAR | B (XGBoost sur HAR) | A (XGBoost seul) | Placebo de B |
|---|---|---|---|---|
| QLIKE (plus bas = mieux) | 0,3325 | 0,3186 | 0,3251 | 0,3293 |
| Force de la preuve contre HAR | — | 8 % | 5 % | 8 % |
| IC (ordre des titres) | 74,9 % | 77,8 % | — | — |
| Biais médian prévu / réel | +27 % | **+7 %** | — | — |
| Part de prévisions sous-estimées | 23 % | **41 %** | — | — |

Ratio de QLIKE B / HAR par période (< 1 : B meilleure) : 2015-2016 : 0,42 · 2011 : 0,86 · fin 2018 : 0,76 · 2008-2009 : 0,94 · **2020 : 1,30** · **2022 : 1,65**.

### 8.3 Lecture, selon la grille écrite à l'avance (§ 4.10)

- **Ligne « B ≈ HAR »** : l'écart de QLIKE (−4 % pour B) est **loin du seuil** (force 8 %, il en faudrait 100 %). Avec n effectif = 36, un gain de cette taille ne se distingue pas du hasard. **Conclusion retenue : on ne détecte pas d'information de niveau que HAR n'ait pas déjà.** Ce n'est pas la preuve que B est équivalente à HAR, seulement qu'on ne peut pas dire qu'elle fait mieux.
- **A ≈ B** (0,3251 contre 0,3186, forces 5 % et 8 %) : l'ancrage sur HAR ne change pas le résultat.
- **Crises** : B est la plus mauvaise là où le coût d'une sous-estimation est le plus fort : 2020 (×1,30) et 2022 (×1,65). Cela rejoint le défaut déjà connu de l'IA (§ 6.1). Sa meilleure calibration moyenne (+7 % contre +27 %) a un prix : 41 % de sous-estimations contre 23 % pour HAR. La QLIKE punit ce déplacement.
- **Placebo (règle 2)** : la règle est **déclenchée à la lettre**, mais **ce n'est pas une fuite**. Un modèle entraîné sur une cible mélangée prévoit en gros une constante, donc il ne fait que **remettre HAR à l'échelle** : il corrige son biais de +27 %. Cette correction seule gagne 0,0032 de QLIKE. La règle 2 était mal posée : le placebo était censé tester une fuite, pas l'effet d'un simple changement d'échelle. Aucune décision ne repose dessus, car la règle 1 échoue indépendamment.
- **Observation après coup (non prévue au protocole, donc à ne pas retenir comme preuve)** : si on retire cet effet d'échelle, le gain de B sur le placebo est de l'ordre de 0,0107 de QLIKE. Il n'a pas été testé statistiquement.
- **Ordre des titres** : l'IC du classement par niveau de B (77,8 %) est proche de celui de l'IA publiée (78,3 %) et au-dessus de HAR (74,9 %). Le gain d'ordre existe, mais il est déjà dans l'hybride.

### 8.4 Décision

Aucun changement : l'hybride (ordre de l'IA, niveau de HAR) reste en place. B n'est pas adoptée.

### 8.5 Suites possibles (chacune serait un nouvel essai compté, soumis à l'accord de l'utilisateur)
1. **Remise à l'échelle de HAR seule** : le placebo suggère qu'un facteur correctif du biais de HAR (appris sur le passé) gagne un peu de QLIKE sans aucune IA. À tester comme essai à part, avec son protocole.
2. **Modèle de plus faible capacité** (ridge sur les logs), pour limiter la sous-estimation en crise.
3. **Variable de régime** (VIX) pour les chocs de 2020 et 2022.
4. Laisser le niveau à HAR : l'essai n'a rien à lui reprocher qu'il soit possible de prouver.

---

## 9. Résultats de l'essai « HAR remis à l'échelle » (PR #28, lancé le 20/11/2026)

Protocole : § 4.11, inchangé depuis son commit. Verdict jugé par les règles de ce protocole (lot du 12:44 UTC) ; les statistiques v2 (§ 4.12) viennent du second
lot (12:55 UTC), ajoutées comme **constats**. Les deux lots divergent à la 3ᵉ ou 4ᵉ décimale (Yahoo a corrigé quelques cours entre les deux) : limite de
reproductibilité à retenir, elle est bien plus petite que tout écart discuté ici. 919 dates de test, n effectif 36,5, seuil de Student corrigé pour 8 essais : **2,91**.

### 9.1 Règles de décision (§ 4.11)

| Règle | Résultat | Verdict |
|---|---|---|
| 1. Niveau : HAR × k bat HAR (force ≥ 100 %) | QLIKE 0,3298 contre 0,3325 ; écart −0,0027 ; t = −0,19 ; **force 6 %** | **Échec** |
| 2. Crises : ratio ≤ 1,10 en 2008-2009 et 2020 | 2020 : 1,04 ; **2008-2009 : 1,16** | **Échec** |
| 3. Stabilité : meilleur dans ≥ 3 fenêtres sur 4 | **2 sur 4** | **Échec** |
| **Candidat** | non | **HAR × k n'est pas candidat** |

### 9.2 Constats

- **Facteur k** : 0,945 ; 0,949 ; 0,943 ; 0,966 selon la fenêtre. **Très stable**, mais proche de 1 : HAR, ajusté en moindres carrés sur la variance, est déjà quasi calibré **en moyenne**
  (il ne surestime que de 5 % en moyenne).
- **Biais médian** : +27 % pour HAR, +21 % pour HAR × k. Le « biais de 27 % » du § 6.2 est donc surtout un **effet d'asymétrie** : une prévision correcte de la moyenne d'une variable
  asymétrique surestime sa médiane. Ce n'était pas un défaut de HAR à corriger (point soulevé par la revue de littérature, Patton 2011).
- **Par fenêtre** (QLIKE de HAR × k / HAR) : 2008-2012 : 0,438 / 0,413 (HAR meilleur) · 2012-2017 : 0,303 / 0,353 (HAR × k meilleur) · 2017-2021 : 0,429 / 0,410 (HAR meilleur) · 2021-2026 : 0,148 / 0,154 (HAR × k meilleur).
  Le gain n'a pas de signe stable.
- **Statistiques v2** (écart −0,0028) : erreur-type EWC 0,0173 (ν = 18) ; IC à 95 % **[−0,039 ; +0,034]** ; p = 0,87 ; n effectif 37 ; **écart minimal détectable 0,051**, soit l'écart observé = 5 % du MDE.

### 9.3 Lecture, selon la grille écrite à l'avance (§ 4.11)

- **Règle 1 échoue** : le biais d'échelle de HAR n'est pas corrigeable de façon détectable. HAR reste tel quel.
- **Réconciliation avec le § 8** : le placebo du § 8 avait gagné 0,0032 de QLIKE sur HAR ; ici le facteur k seul en gagne 0,0027, du même ordre. Ce gain est **minuscule et non significatif** : l'hypothèse née de l'observation du placebo n'est pas confirmée.
- **Conséquence pour l'essai § 8** : l'écart de B sur le placebo (0,0107, observation après coup) reste sans test. Il n'est pas démontré non plus que B apporte de l'information au-delà d'une recalibration.
- **Limite honnête** : le test ne peut détecter que des écarts d'environ 0,05 ; un gain réel de 0,003 reste invisible. On peut dire « pas de gain détectable », pas « pas de gain ».

### 9.4 Décision

Aucun changement. L'hybride (ordre de l'IA, niveau de HAR) reste en place.

### 9.5 Bilan des deux essais sur le niveau (§§ 8 et 9) et suite
1. **HAR brut est une référence solide à 6 mois** : ni XGBoost (§ 8) ni une recalibration simple (§ 9) ne le battent de façon détectable avec la puissance dont on dispose.
2. **Seul levier restant sur la puissance : l'information nouvelle** (§ 4.12, règle 9) : un test multi-horizon (1, 5, 22, 63, 126 jours) donnerait environ 200 périodes indépendantes à 1 mois.
   Il répondrait à une question un peu différente (le gain existe-t-il à court terme ?) sans prouver le gain à 6 mois. À protocoler avant de lancer.
3. **Rapports de puissance** : désormais, chaque essai doit publier son MDE ; ceux-ci montrent que la plupart des écarts discutés (0,003 à 0,014) sont de 5 à 30 % du MDE.

---

## 10. Résultats de l'essai « multi-horizon » (PR #28, lot du 20/11/2026 13:22 UTC, run n° 43)

Protocole : § 4.13, inchangé depuis son commit, plus la précision de lecture de 13 h 20 UTC (écrite avant le résultat ; elle n'a pas servi, voir
règle 2). 911 dates communes aux 4 horizons, du 20/02/2008 au 19/05/2026, 4 fenêtres, membres du S&P 500 à chaque date. Journaux du run sans
`[LABO][ERREUR]`. Dans le même run, les re-tests du produit sont inchangés : hybride publié, l'IA reste, `risque_volatilite` 6 mois probant (t 6,50).

### 10.1 Règles de décision (§ 4.13)

| Règle | Résultat | Verdict |
|---|---|---|
| 1. Piste : t_aSPA ≤ −2, ≥ 3 blocs sur 4 négatifs, placebo non significatif | t_aSPA = **+0,06** ; blocs négatifs 3/4 ; placebo t = −0,55 | **Non** (t loin de −2) |
| 2. Fuite probable : t_placebo ≤ −2 | t_placebo = −0,55 (écart −0,007, IC 95 % [−0,033 ; +0,019]) | **Non** : pas de fuite, pas d'effet d'échelle significatif |
| 3. B pire que HAR : t_aSPA ≥ +2 | t = +0,06 | Non |
| 4. Équivalence (TOST, Δ = 0,01) | IC 90 % [−0,091 ; +0,097] ⊄ [−0,01 ; +0,01] ; MDE 0,160 > Δ | **Non concluable** |
| **Verdict** | | **Sans pouvoir de conclure** |

### 10.2 Constats par horizon (écart = QLIKE de B − QLIKE de HAR ; < 0 : B meilleure)

| Horizon | Écart | Erreur-type | t (ν) | p | IC 95 % | n effectif | MDE (80 %) | Écart / MDE | Holm |
|---|---|---|---|---|---|---|---|---|---|
| 5 jours | **−0,018** | 0,013 | −1,34 (37) | 0,19 | [−0,045 ; +0,009] | 340 | **0,039** | 47 % | non rejeté |
| 22 jours | −0,009 | 0,038 | −0,25 (37) | 0,81 | [−0,086 ; +0,067] | 206 | 0,108 | 9 % | non rejeté |
| 63 jours | +0,054 | 0,095 | +0,56 (36) | 0,58 | [−0,139 ; +0,246] | 84 | 0,273 | 20 % | non rejeté |
| 126 jours | −0,014 | 0,067 | −0,20 (18) | 0,84 | [−0,155 ; +0,128] | 44 | 0,200 | 7 % | non rejeté |
| **aSPA (moyenne)** | +0,003 | 0,054 | +0,06 (18) | 0,95 | [−0,111 ; +0,117] | 63 | 0,160 | 2 % | — |

- **Ordre des titres (IC)**, B contre HAR : 49,8 % contre 47,4 % (5 j) ; 68,6 % contre 65,2 % (22 j) ; 76,2 % contre 73,4 % (63 j) ; 77,8 % contre 74,9 % (126 j).
  B classe mieux à **tous** les horizons (+2,4 à +3,4 points), comme l'IA publiée.
- **Crises** (écart moyen de la moyenne sur les horizons) : 2008-2009 −0,061 (B meilleure) ; 2011 −0,027 ; 2015-2016 −0,031 ; fin 2018 +0,194 ;
  **2020 +0,782** (B très mauvaise) ; 2022 +0,031. Même défaut que § 8 : l'IA de niveau se trompe le plus lors d'un choc soudain (Covid).
- **Blocs de dates** (moyenne de d_t) : −0,042 ; −0,130 ; **+0,197** ; −0,013. Le bloc défavorable contient le Covid.

### 10.3 Lecture, selon la grille écrite à l'avance (§ 4.13)
- **Ligne « t_aSPA entre −2 et +2, MDE > 0,02 »** : **sans pouvoir de conclure**. Pas de preuve d'un gain de B sur HAR, pas de preuve du contraire.
- **Le multi-horizon n'a pas apporté la puissance espérée.** Plus de périodes indépendantes (n effectif 340 à 5 jours, 206 à 22 jours) mais des pertes beaucoup
  plus bruitées : la volatilité réalisée sur 5 ou 22 jours est elle-même très imprécise. Le MDE mesuré à 22 jours (**0,108**) est 4 à 5 fois l'estimation
  a priori (0,02 à 0,03). L'estimation a priori du § 4.13 supposait un bruit par observation comparable à celui de 126 jours ; c'était faux.
- **Seul indice** : à 5 jours, B fait −0,018 (t = −1,34, p = 0,19), soit 47 % du MDE. Ce n'est **pas** une piste au sens de la règle 1, et ce n'est pas un
  signal : à retenir seulement comme l'horizon où un futur test aurait le plus de chances de voir quelque chose.
- **Placebo** : non significatif (t = −0,55). La précision de lecture de 13 h 20 n'a pas eu à servir. Contrairement au § 8, l'effet d'échelle du placebo
  ne ressort pas ici (son écart, −0,007, est dans le bruit).
- **Ordre des titres** : le gain d'IC de B (+2,4 à +3,4 points) se retrouve à tous les horizons. C'est cohérent avec l'IA publiée, qui garde l'ordre dans l'hybride.

### 10.4 Décision
Aucun changement. L'hybride (ordre de l'IA, niveau de HAR) reste en place. Bilan des trois essais sur le niveau (§§ 8, 9, 10) : **aucune IA ni recalibration
ne bat HAR de façon détectable sur le niveau, à aucun horizon de 5 jours à 6 mois**. Avec les seuls cours passés, c'est la limite de l'information
disponible, pas celle du modèle.

### 10.5 Limites
- Poids égaux entre horizons (arbitraires, déclarés) ; test uniforme uSPA absent (remplacé par Holm).
- Les dates communes aux 4 horizons se chevauchent entre horizons : l'EWC à ν = 18 en tient compte de façon approximative.
- Un seul tirage de placebo.
- Données Yahoo : reproductibilité à la 3ᵉ-4ᵉ décimale (§ 9).

### 10.6 Suite
La seule voie restante est une **information nouvelle** : l'essai HAR-X (§ 4.14, avec son additif de 14 h 10 sur la puissance), qui ajoute la volatilité implicite (VIX).
Le multi-horizon est retiré des essais lancés par défaut : c'était un essai de recherche ponctuel, pas un re-test du produit. Le relancer chaque mois
reviendrait à regarder plusieurs fois la même hypothèse.


---

## 11. Résultats de l'essai « HAR-X : HAR + VIX » (PR #28, lot du 22/11/2026 20:10 UTC, run n° 45)

Protocole : § 4.14 avec son additif (14 h 10) et ses deux précisions (21/11 et 22/11, 20 h 00), toutes commitées avant le lancement. 488 titres,
cours depuis 1999 ; 919 à 935 dates de test selon l'horizon, du 20/02/2008, 4 fenêtres, membres du S&P 500 à chaque date. Journaux sans
`[LABO][ERREUR]`. Durée : 89 s (moindres carrés seulement). Réplication midcaps non calculée (règles 2 (a) à (c) non réunies à 126 jours).

### 11.1 Règles de décision (§ 4.14) — d = QLIKE(HAR-X) − QLIKE(HAR) ; < 0 : HAR-X meilleur

| Règle | 126 jours (primaire) | 22 jours (secondaire) |
|---|---|---|
| 1. Piste : t ≤ −2 et d < 0 dans ≥ 3 fenêtres sur 4 | t = −0,86 ; 3/4 → **non** | t = **−3,20** ; **4/4** → **oui** |
| 2 (a). p unilatéral corrigé par Holm < 0,5 % | p = 0,20 → non | p = 0,0014 < 0,0025 (seuil Holm) → rejet (constat : la règle 2 ne vise que 126 j) |
| 2 (b). Écart ≤ −0,01 | −0,013 → oui | −0,029 |
| 2 (c). Ratio de QLIKE ≤ 1,10 en 2008-2009 et 2020 | 0,89 et 1,01 → oui | 0,79 et 0,99 |
| Additif : MDE ≤ 0,03 (sinon ni candidat ni équivalence) | MDE **0,045** → non | MDE 0,026 → oui |
| 3. Placebo (VIX d'un an plus tôt) ne bat pas HAR : t > −2 | t = +0,62 → oui | t = +1,19 → oui |
| 4. Pire que HAR : t ≥ +2 | non | non |
| Coefficient du VIX de signe stable | oui (0,40 à 0,60) | oui (0,72 à 0,83) |
| **Verdict** | **Sans pouvoir de conclure** | **Piste** |

À 5 jours (constat) : écart +0,003, t = +0,24, MDE 0,041. Rien.

### 11.2 Constats

| Mesure | 126 jours | 22 jours |
|---|---|---|
| QLIKE HAR → HAR-X | 0,3327 → 0,3195 (−4 %) | 0,3574 → 0,3286 (**−8 %**) |
| IC 95 % de l'écart | [−0,045 ; +0,019] | [−0,047 ; −0,011] |
| Écart par fenêtre | −0,013 ; −0,053 ; **+0,029** ; −0,016 | −0,012 ; −0,082 ; −0,009 ; −0,011 |
| HAR-X contre son placebo (apport du VIX lui-même, précision du 22/11) | −0,021, t = −1,18 | **−0,040, t = −3,51** |
| Part de la variance prévue venant du VIX (médiane, par fenêtre) | 10 à 22 % | — |
| Biais médian prévu / réel | HAR +27 % → HAR-X +25 % | — |
| Part de sous-estimations | 23 % → 24 % | — |
| IC (ordre des titres) | 74,8 % → 75,9 % | — |
| Ratio de QLIKE par crise (< 1 : HAR-X meilleur) | 2008-09 0,89 ; 2011 1,15 ; 2015-16 0,93 ; fin 2018 1,00 ; 2020 1,01 ; 2022 0,89 | 2008-09 0,79 ; 2011 0,92 ; 2015-16 0,97 ; fin 2018 **1,30** ; 2020 0,99 ; 2022 0,95 |

`t_max_attendu` pour 10 essais : 1,57. Le t de 22 jours (−3,20) le dépasse nettement ; celui de 126 jours (−0,86) non.

### 11.3 Lecture, selon la grille écrite à l'avance (§ 4.14)
- **22 jours : piste solide.** C'est le **premier résultat significatif sur le niveau** de tout le laboratoire. Il passe même les critères qui seraient ceux d'un
  candidat à cet horizon : p corrigé par Holm < 0,5 %, écart économique, 4 fenêtres sur 4, coefficient stable, placebo propre, crises sans dégât sauf fin 2018.
  Le constat HAR-X contre placebo (t = −3,51) montre que le gain vient bien **du VIX au bon moment**, pas du bêta que porte aussi la variable.
  Ligne de la grille : « Piste à 22 jours seulement → le VIX aide à 1 mois, pas prouvé à 6 mois ; pourrait servir un risque à court terme affiché (à protocoler) ».
- **126 jours : sans pouvoir de conclure.** Le sens est le même (−4 %, 3 fenêtres sur 4, pas pire en crise), mais l'écart ne fait que 29 % du MDE.
  C'est ce que prévoyait la littérature : le VIX anticipe 30 jours, son information s'use sur 6 mois.
- **5 jours : rien.** La volatilité réalisée sur 5 jours est trop bruitée.
- **Défaut prévisible du placebo (précision du 22/11)** : il ne s'est pas produit (placebo t > 0 aux deux horizons). Le bêta seul n'apporte rien au-delà de HAR.

### 11.4 Décision
Aucun changement de l'appli : à 126 jours (l'horizon du produit), HAR-X n'est pas candidat. Le niveau de l'hybride reste HAR.
Une utilisation à 1 mois (« risque du mois à venir ») demanderait son propre protocole, avec réplication sur les midcaps, et la décision de l'utilisateur.

### 11.5 Limites
Un seul VIX pour tous les titres ; bêta sur 1 an ; n effectif 54 à 126 jours ; données Yahoo (reproductibilité à la 3ᵉ-4ᵉ décimale, § 9).

---

## 12. Résultats de l'essai « HAR étendu » (PR #28, même lot et même run que le § 11)

Protocole : § 4.15, commité avant tout code et tout résultat de HAR-X. 919 dates de test à 126 jours, du 20/02/2008. Réplication midcaps non calculée.

### 12.1 Règles de décision (§ 4.15) — d = QLIKE(M2) − QLIKE(HAR)

| Règle | Résultat | Verdict |
|---|---|---|
| 1. Piste : t ≤ −2, ≥ 3 fenêtres sur 4 | t = −0,23 ; 2/4 | **Non** |
| 2. Candidat (a) à (e) | p = 0,41 ; écart −0,006 ; crises 1,28 (2008-09) et 1,25 (2020) ; MDE 0,076 | **Non** (toutes échouent) |
| 3. Placebo (VIX, crédit, pente d'un an plus tôt) ne bat pas M1 | t = **−2,28** | **Échec** : part « marché et macro » écartée |
| 4. Pire que HAR | t = −0,23 | Non |
| **Verdict** | | **Sans pouvoir de conclure ; marché et macro écartés** |

### 12.2 Constats

| Mesure | HAR | M1 (HAR + cours) | M2 (M1 + VIX, crédit, pente) |
|---|---|---|---|
| QLIKE | 0,3327 | 0,3332 | 0,3267 |
| Contre HAR (t) | — | +0,04 | −0,23 |
| R² hors échantillon par rapport à HAR | — | **−4,6 %** | **−6,6 %** |
| IC (ordre des titres) | **74,8 %** | 65,5 % | 67,7 % |
| Ratio de QLIKE 2008-09 / 2020 | 1 / 1 | 1,08 / 1,04 | **1,28 / 1,25** |

- M2 contre M1 : t = −0,38. M2 contre son placebo : t = **+1,03** (M2 fait **moins bien** que sa version au mauvais moment).
- Variables de signe changeant selon les fenêtres : crédit, v1, v252, bêta² × marché. Le poids de v63 passe de 0,74 (fenêtre 1) à 0,19 (fenêtre 4) :
  les retards longs (v63, v126, v252) se disputent la même information.
- Biais médian de M2 : +21 % (HAR : +27 %).

### 12.3 Lecture, selon la grille écrite à l'avance (§ 4.15)
- **M1 ne bat pas HAR** (t = +0,04) : les retards longs, la variance des baisses, le bêta et les secteurs n'apportent rien que HAR n'ait déjà.
- **Placebo qui bat M1** : le crédit et la pente agissent comme des **niveaux lents** (ils changent peu en un an), pas comme une information d'avenir.
  C'est un gain de degrés de liberté, et la grille l'écarte. M2 fait d'ailleurs moins bien que son placebo.
- **Coefficients instables, R² négatif, crises plus mauvaises (×1,25 à ×1,28), ordre dégradé (−7 à −9 points d'IC)** : signature d'un modèle trop riche
  pour ~36 semestres indépendants. **Ajouter des variables a coûté, pas rapporté.**
- Comparé au § 11 : le VIX seul (HAR-X) est meilleur que le VIX noyé parmi dix variables (M2).

### 12.4 Décision
Aucun changement. Les conseils externes du § 4.15 (« HAR étendu ») sont testés et **non retenus**.

### 12.5 Bilan des cinq essais sur le niveau (§§ 8 à 12)

| Essai | Information ajoutée | 126 jours | 22 jours |
|---|---|---|---|
| XGBoost sur HAR (§ 8) | cours passés, non linéaire | sans preuve, pire en crise | — |
| HAR × k (§ 9) | correction d'échelle | sans preuve | — |
| Multi-horizon (§ 10) | cours passés, 4 horizons | sans pouvoir de conclure | sans pouvoir de conclure |
| HAR-X (§ 11) | VIX | sans pouvoir de conclure (même sens) | **piste solide** (t −3,20) |
| HAR étendu (§ 12) | cours + VIX + macro | sans pouvoir de conclure, pire en crise | — |

À 6 mois, **HAR reste le meilleur niveau qu'on puisse justifier**. Les données publiques ne permettent pas de faire mieux de façon prouvable, et les modèles
plus riches font pire en crise. La seule information qui aide vraiment est le VIX, et seulement à 1 mois.

---

## 13. Décision finale du modèle (22/11/2026, décision de l'utilisateur)

Après cinq essais sur le niveau (§ 12.5), le modèle est **figé** :
- **Ordre des titres** : l'IA de volatilité (prouvée, IC 78,3 % contre 74,9 % pour HAR, re-testée chaque mois).
- **Niveau du risque à 6 mois** : **HAR**. C'est le plus simple, aucun concurrent ne le bat de façon prouvable, et il tient en crise.
- **Garde-fous** : marge de sécurité, fourchette en loi de Student à 5 degrés, révision tous les 6 mois (§ 7).

Toute nouvelle tentative sur le niveau à 6 mois devra apporter une **information nouvelle** (pas un modèle de plus sur les mêmes données),
avec un protocole écrit et commité avant le code. Les données publiques actuelles (cours depuis 1998, VIX, crédit, pente des taux) ont été exploitées.

Deux ajouts au produit, décidés le même jour :
1. une carte **« stress test »** qui rejoue les crises passées (§ 14) : pas une prévision, donc rien à prouver statistiquement ;
2. un **« risque du mois à venir »** par HAR-X, **seulement s'il est confirmé** (protocole § 4.16, résultats § 15).

---

## 14. Stress test historique (méthode écrite le 22/11/2026, avant le code)

- **But** : montrer en euros ce que les grandes crises passées auraient fait au portefeuille **actuel**. C'est ce qui aide à tenir pendant un choc.
  Ce n'est **pas une prévision** : aucune règle statistique n'est nécessaire, mais la méthode est fixée avant le code.
- **Fenêtres** : trouvées sur le SPY, sans date choisie à la main, dans six plages de recherche :
  2008 (01/10/2007 – 30/06/2009) ; 2011 (01/04/2011 – 31/12/2011) ; 2015-2016 (01/05/2015 – 29/02/2016) ; fin 2018 (01/09/2018 – 31/12/2018) ;
  2020 (01/02/2020 – 30/06/2020) ; 2022 (01/01/2022 – 31/10/2022).
  **Creux** = plus bas du SPY dans la plage ; **sommet** = plus haut du SPY entre le début de la plage et le creux.
- **Rendement d'un titre** : cours au creux / cours au sommet − 1 (dernier cours connu à chaque date). Pas de cours au sommet (titre absent à l'époque) : `null`.
- **Portefeuille** : somme des poids × rendements, poids fixés au sommet (on garde les titres pendant la chute, comme la révision semestrielle).
  Titre sans cours à l'époque : rendement estimé = bêta (3 ans, celui de l'univers) × chute du SPY. La **part estimée** du portefeuille est affichée.
- **Marché** : chute du SPY du sommet au creux, et **temps de retour** au sommet (jours de bourse jusqu'à un cours ≥ celui du sommet ; `null` si pas encore revenu).
- **Limites (affichées)** : seuls les titres d'aujourd'hui sont rejoués (biais du survivant : les faillites de l'époque n'y sont pas) ;
  rendements de prix sans dividendes ; le bêta d'aujourd'hui peut différer de celui de l'époque ; l'historique du serveur commence en 2005.

---

## 15. Résultats de la confirmation de HAR-X à 1 mois (§ 4.16 ; lot du 22/11/2026 23:23 UTC, run n° 47)

| Condition (midcaps, 22 jours) | Résultat | Verdict |
|---|---|---|
| (a) t ≤ −2 et écart < 0 | écart −1,36 ; **t = −1,04** | **Échec** |
| (b) d moyen < 0 dans ≥ 3 fenêtres sur 4 | 4 sur 4 (−0,004 ; −0,114 ; **−5,330** ; −0,004) | Réussi |
| (c) placebo t > −2 | t = −0,05 | Réussi |
| (d) signe du VIX stable | 0,41 à 0,94, toujours positif | Réussi |
| **Verdict** | | **Non confirmé** (appliqué : rien n'est affiché) |

**Constats** :
- 398 midcaps. QLIKE HAR **5,43** contre HAR-X 4,07, alors qu'elle vaut ≈ 0,36 sur le S&P 500. MDE **3,77**. Biais médian de HAR-X **+69 %**.
- Ratio de QLIKE par crise : tous < 1 (0,84 à 1,00).
- HAR-X contre son placebo : t = −1,04.
- **Reproduction S&P 500** : identique au § 11 (t = −3,20, écart −0,029, placebo t = +1,19).
- **Couverture** : le mauvais cas 5 % n'est dépassé que 0,9 % des mois sur les midcaps et 1,7 % sur le S&P 500. Les prévisions sont **prudentes**.

**Lecture** :
- Le verdict « non confirmé » est appliqué tel qu'écrit.
- Mais l'essai est **non informatif** : un seul bloc de dates (fenêtre 3, écart −5,33) porte presque toute la perte. Avec un MDE de 3,77, aucun effet
  plausible (~0,03) n'était détectable.
- Les signes vont tous dans le sens d'une confirmation (4 fenêtres sur 4, crises, placebo propre), mais ce n'est pas une preuve.
- Cause probable : des cours aberrants ou des titres en détresse dans les données Yahoo des midcaps (sans composition historique), qui donnent des
  volatilités réalisées énormes face à des prévisions normales. La QLIKE punit très fortement ces sous-estimations.

**Décision de l'utilisateur** : un nouvel essai, données nettoyées d'abord (protocole § 4.17, écrit avant tout code, 13ᵉ essai, résultat définitif).

---

## 16. Résultats de la confirmation sur données nettoyées (§ 4.17 ; lot du 22/11/2026 23:51 UTC, run n° 48) : **confirmé**

Étape retenue : **1** (nettoyage seul). Le MDE des midcaps après nettoyage vaut 0,021 < 0,10, donc pas de winsorisation. Données retirées : **4,8 %**
des couples (titre, date) des midcaps, 1,1 % du S&P 500.

| Condition (midcaps nettoyés, 22 jours) | Résultat | Verdict |
|---|---|---|
| (a) t ≤ −2 et écart < 0 | écart **−0,016** (QLIKE 0,340 → 0,324, −4,8 %) ; **t = −2,26** ; IC 95 % [−0,031 ; −0,002] | Réussi |
| (b) d moyen < 0 dans ≥ 3 fenêtres sur 4 | 4 sur 4 : −0,0005 ; −0,036 ; −0,029 ; −0,00002 | Réussi |
| (c) placebo (VIX d'un an plus tôt) t > −2 | t = +1,45 | Réussi |
| (d) signe du VIX stable | 0,64 ; 0,62 ; 0,65 ; **0,0003** (toujours positif) | Réussi |
| **Verdict** | | **Confirmé** : le risque du mois à venir est affiché |

**Constats** :
- **Apport du VIX lui-même** (HAR-X contre son placebo) : t = **−3,17**.
- **Ratio de QLIKE par crise** : 2008-09 0,81 ; 2011 0,87 ; 2015-16 0,98 ; fin 2018 1,06 ; 2020 0,90 ; 2022 0,96.
- **Biais médian** : +25 %.
- **S&P 500 nettoyé (reproduction)** : t = −3,35, écart −0,019 (−5,6 %), placebo t = +1,11.
- **Couverture** : le mauvais cas 5 % n'est dépassé que **1,5 %** des mois sur les midcaps et 1,8 % sur le S&P 500.

**Points d'honnêteté** (affichés ou suivis) :
1. **Seuil passé de justesse** : t = −2,26, pour un seuil à −2. Sur le S&P 500, la preuve est plus forte (t = −3,35).
2. **L'effet s'efface dans la fenêtre la plus récente** (4ᵉ, jusqu'en 2026) : coefficient du VIX ≈ 0 et gain ≈ 0. La règle (d) est réussie à la lettre
   (signe positif), mais le VIX n'a presque rien apporté ces dernières années. C'est pour ça que l'essai est **re-testé chaque mois**. L'appli suit le dernier verdict.
3. **Prévision prudente** : le « mauvais cas 5 % » n'est dépassé qu'environ 1,5 % des mois (biais +25 %). La baisse affichée est plutôt **trop forte** que trop faible.
   L'appli ne montre pas d'avertissement, puisque le seuil d'alerte (7,5 %) n'est pas atteint.
4. Le nettoyage a été décidé **après** le premier résultat (§ 15), mais **avant** de regarder les données nettoyées. Il porte sur la qualité des données
   (cours < 5 $, sauts > 50 %), pas sur le résultat. C'est un 13ᵉ essai compté, et son résultat est définitif.

**Décision** : le risque du mois à venir est publié par le serveur (`univers_facteurs.vol_1m`, avec le VIX et la date) **seulement si** le dernier
`examen_harx_1m_v2` dit « confirmé ». L'appli l'affiche dans la carte « Face aux chocs » de Portefeuille. Il ne change **rien** au portefeuille
(révision tous les 6 mois). Il sert seulement à ne pas être surpris.

### Hypothèses en vigueur (mise à jour du 23/11/2026)
- **Ordre des titres** : l'IA de volatilité. **Niveau à 6 mois** : HAR (§ 13, modèle figé).
- **Risque du mois à venir** : HAR-X (HAR + VIX × bêta²), données nettoyées, re-testé chaque mois sur les midcaps.
- **Stress test** : crises 2008, 2011, 2015-16, fin 2018, 2020 et 2022 rejouées sur le portefeuille (§ 14). Ce n'est pas une prévision.

---

## 17. Résultats de l'essai « Le risque baissier se prévoit-il, et dit-il le sens ? » (§ 4.19 ; lot du 23/11/2026 08:59 UTC, run n° 52)

487 titres membres du S&P 500, 1 378 dates hebdomadaires depuis 1999. Part baissière passée médiane : 47 %. Seuil de Holm à 5 % pour 4 tests.

| Test | IC moyen | t | IC 95 % | Blocs (4) | Holm | Règle | Verdict |
|---|---|---|---|---|---|---|---|
| A, persistance à 22 j | **−2,0 %** | −3,89 | [−3,0 % ; −1,0 %] | 4 négatifs | rejet | exige IC > 0 | **Non persistant** |
| A, persistance à 126 j | **−4,1 %** | −3,88 | [−6,3 % ; −1,9 %] | 4 négatifs | rejet | exige IC > 0 | **Non persistant** |
| B, sens à 22 j | +1,0 % | +1,84 | [−0,1 % ; +2,2 %] | 3 positifs | non (p = 0,07) | IC ≥ 2 % | **Ne prévoit pas le sens** |
| B, sens à 126 j | +0,5 % | +0,45 | [−1,9 % ; +3,0 %] | mixtes | non | IC ≥ 2 % | **Ne prévoit pas le sens** |

- **Placebo** (part mélangée entre titres) : |t| < 2 pour les 4 tests (le plus haut : −1,81). Propre.
- **Constat marché** (SPY) : corrélation de rang entre la part baissière passée et le rendement à 126 jours de −0,10, sur ~54 semestres indépendants. Pas de puissance.
- `t_max_attendu` pour 15 essais : 1,77.

**Lecture, selon la grille écrite à l'avance**
- **Ligne « A non »** : la répartition hausse / baisse du risque passé n'annonce pas un risque baissier durable. L'appli la montre comme une **mesure du passé**.
- **Constat hors règle (à ne pas utiliser comme preuve)** : le lien est significativement **négatif**, à 22 et à 126 jours, dans les 4 blocs. Un titre dont le risque est
  venu surtout des baisses a ensuite, en moyenne, une part baissière un peu **plus faible** : l'asymétrie se résorbe. L'effet est petit (IC −2 à −4 %).
  Le protocole ne prévoyait pas de l'exploiter, et il ne l'est pas.
- **B** : la part baissière ne prévoit pas le sens des rendements, conformément à la littérature. Le léger IC positif à 1 mois (+1 %, non significatif après
  correction) ressemble à l'effet connu de retournement à court terme. Il est sous le minimum économique de 2 %.

**Décision** : la carte « Face aux chocs » affiche la part baissière du risque **sur 1 an** (portefeuille et titres), avec la mention « mesure du passé ;
elle ne se répète pas ; le sens à venir n'est pas prévisible ». Rien ne change dans le choix des titres.

---

## 18. Premier audit des biais (§ 4.21 ; lot du 24/11/2026 20:24 UTC, PR #41, 920 dates de test 2008-2026, 320 000 prévisions)

### 18.1 Calibration du niveau (hybride publié : ordre de l'IA, niveau HAR)
- **En moyenne, presque juste** : rapport de variance prévue / réalisée **1,07** (HAR seul : 1,07). Biais médian de σ +27 % (asymétrie attendue, § 9).
- **Mais très variable dans le temps** : 0,86 ; **1,88** ; 1,01 ; 1,06 selon la fenêtre de test. La deuxième fenêtre (après la crise de 2008) surestime
  le risque de 88 % : HAR, appris sur une période de crise, met du temps à se calmer.
- **Aucune sous-estimation persistante** d'un groupe : le portefeuille n'est **pas attiré** vers des titres dont le risque serait caché. C'était le biais
  le plus dangereux, il n'est pas là.
- **4 alertes de surestimation persistante** (rapport > 1,25 dans au moins 3 fenêtres sur 4) : **Consumer Staples**, **Utilities**, quintile de bêta
  le plus **bas**, quintile de volatilité passée le plus **bas**. Les titres **calmes** sont jugés plus risqués qu'ils ne le sont. Cause probable : HAR est
  estimé en commun pour tous les titres ; sa constante rapproche chaque titre du risque moyen, ce qui gonfle celui des plus calmes.
  Conséquence : Markowitz les **sous-pondère** un peu. C'est prudent, pas dangereux, mais cela coûte de la diversification.

### 18.2 Classement
- IC de l'IA **0,78** contre 0,75 pour HAR, meilleur dans les 4 fenêtres.
- **Dans les secteurs** (titres d'un même secteur classés entre eux) : IA **0,72**, HAR 0,68. L'IA ne se contente pas de classer les secteurs entre
  eux : elle classe aussi mieux les titres à l'intérieur de chacun. Aucune alerte de classement creux.

### 18.3 Biais du survivant : bien plus fort qu'annoncé
- Part des membres du S&P 500 de l'époque présents dans les données : **48 % en 2008**, 55 % en 2011, 62 % en 2015, 72 % en 2018, 83 % en 2022,
  97 % en 2026. Le laboratoire ne téléchargeait que l'univers actuel (§ 4.22).
- Les verdicts passés restent des comparaisons **à données égales** entre méthodes (IA, HAR, GARCH…), mais sur des titres « survivants ».
  Correction : § 4.22.

### 18.4 Suites
1. **§ 4.22** : membres historiques retrouvés (correction de données, en cours).
2. **Proposé (essai compté, accord de l'utilisateur)** : HAR **relatif au titre** (variance rapportée à celle du titre sur un an), pour corriger la
   surestimation des titres calmes (§ 18.1).
3. **Proposé (essai compté)** : donner à l'IA les variances récentes de HAR (1 jour, 1 semaine, 1 mois) et la part baissière, pour mieux classer.

---

## 19. Résultats avec les membres historiques retrouvés (§ 4.22 ; lot du 24/11/2026 20:30 UTC, PR #41)

### 19.1 Biais du survivant : réduit, pas supprimé
| Année | Avant (univers actuel) | Après (+ anciens membres) |
|---|---|---|
| 2008 | 48 % | **61 %** |
| 2011 | 55 % | 66 % |
| 2014 | 60 % | 72 % |
| 2018 | 72 % | 82 % |
| 2022 | 83 % | 91 % |
| 2026 | 97 % | 98 % |

Prévisions jugées : 320 000 → **364 000**. Il reste 39 % de membres de 2008 absents : faillis et rachetés, que Yahoo ne fournit pas.

### 19.2 Les décisions ne changent pas (règle 1 du § 4.22)
- **IA contre HAR sur l'ordre** : IC 0,796 contre 0,767, gain +0,029, t = 5,5 > seuil 2,72 → **l'IA reste** (hybride). Avant : gain +0,034, t = 5,7.
- **Hybride** : **publié** (il classe mieux que la volatilité 3 mois et HAR ne le bat pas au seuil corrigé).
- **Re-test mensuel** (`risque_volatilite`, univers actuel, inchangé) : 6 mois **probant** ; 1 an non probant.
- **Production** : l'IC de l'IA bouge de **+0,013** entre les deux jeux de données, sous le seuil de 0,02 du § 4.22. L'entraînement de production
  reste sur l'univers actuel.

### 19.3 Ce qui change : le niveau est moins bon qu'on le croyait
- **QLIKE de l'hybride 0,413 contre 0,397 pour HAR** (Diebold-Mariano t = **+2,18** : l'hybride est **moins bon** que HAR en niveau, sans franchir
  le seuil corrigé de 2,63). Avant : 0,331 contre 0,332 (t = −1,49). Sur les survivants, convertir l'ordre de l'IA en niveaux HAR ne coûtait rien ;
  avec les titres sortis de l'indice, cela coûte un peu.
- **Calibration** : rapport de variance **1,16** (avant 1,07) ; par fenêtre 0,82 ; **2,37** ; 1,14 ; 1,20.
- **Audit** : **9 alertes**, toutes de **surestimation** (Communication Services, Consumer Staples, Industrials, Real Estate, Utilities ; bêtas et
  volatilités passées des deux quintiles les plus bas). Toujours **aucune sous-estimation persistante**.
- **Classement dans les secteurs** : IA 0,72 contre HAR 0,69 (inchangé).

### 19.4 Lecture
- L'apport de l'IA est **l'ordre** des titres, et il résiste à la correction du biais du survivant.
- Le **niveau** reste le point faible : il surestime le risque des titres calmes, de plus en plus nettement quand on ajoute les titres sortis.
  C'est l'essai « HAR relatif au titre » (§ 18.4, point 2) qui y répond. Il reste à lancer avec l'accord de l'utilisateur.

---

## 20. Résultats des essais « HAR relatif au titre » et « IA plus informée » (§§ 4.23-4.24 ; lot du 24/11/2026 21:06 UTC, PR #42)

### 20.1 HAR relatif au titre : **non adopté** (règles 1, 2 et 3 non réunies)
| Règle | Mesure | Résultat |
|---|---|---|
| 1. Niveau | QLIKE 0,337 contre 0,397 pour HAR (−15 %), t = −0,72, p unilatéral 0,24 (il fallait < 0,003) | **échoue** : l'écart n'est pas distinguable du hasard (n effectif ≈ 39, écart détectable ≈ 0,25) |
| 2. Crises | rapport QLIKE : 2008 **1,04** ; 2020 **1,72** ; 2022 0,72 | **échoue** : nettement pire pendant le choc du Covid |
| 3. Stabilité | meilleur dans 2 fenêtres sur 4 (très bon dans 2, nettement moins bon dans 2) | **échoue** |
| 4. Biais | alertes de surestimation **9 → 2**, aucune sous-estimation ; biais médian +38 % → +16 % | réussit |
| 5. Placebo | `L` d'un autre titre : moins bon que HAR (t = +1,77) | réussit : le gain vient bien du risque propre de chaque titre |

- **Lecture** : ancrer chaque titre sur **son** risque habituel corrige bien la surestimation des titres calmes (règle 4), comme prévu.
  Mais cet ancrage **freine la réaction aux chocs brutaux** : en 2020, le risque d'un titre calme qui s'agite d'un coup reste tiré vers son passé calme.
  C'est précisément la sous-estimation en crise que la règle 2 interdit. Les coefficients sont, eux, stables (constante ≈ 0,68 à 1,02).
- **Constat** : l'hybride construit sur le relatif aurait une QLIKE de 0,358 contre 0,413 pour l'hybride publié, et un rapport de variance de 1,19
  contre 1,16. Ce n'est pas une décision : même limite en crise.
- **Décision** : HAR reste le niveau publié. Le défaut connu (titres calmes surestimés, donc un peu sous-pondérés) reste ; il va dans le sens prudent.

### 20.2 IA plus informée : **non adoptée** (règle 2 non réunie)
| Règle | Mesure | Résultat |
|---|---|---|
| 1. Preuve | écart d'IC **+0,0042**, t = **5,1** > seuil 2,79 | réussit : l'amélioration est **réelle** |
| 2. Taille | 0,0042 < **0,005** ; positif dans **4 fenêtres sur 4** (0,002 à 0,006) ; 80 % des dates gagnantes | **échoue** de peu : trop petite pour changer le portefeuille |
| 3. Placebo | écart +0,0005, t = 1,43 | réussit |

- **Lecture** : la volatilité du dernier mois (`vol_1m`, 7 % de l'importance) et celle de la semaine (2 %) apportent une information réelle mais
  **faible** : IC 0,796 → 0,800. La part baissière n'apporte presque rien au classement (0,4 %), ce qui rejoint le § 17.
  La volatilité 3 mois reste de loin la première caractéristique (61 %).
- **Décision** : l'IA actuelle reste. La règle de taille, fixée avant l'essai, n'est pas assouplie après coup.

### 20.3 Bilan des deux essais et suites
- Le modèle publié **ne change pas**. Les deux essais confirment que **l'ordre des titres par l'IA** est solide, et que le **niveau** HAR est
  difficile à améliorer sans payer en crise.
- Famille « références » : 16 essais ; famille « classement » : 6 essais.
- **Pistes**, chacune serait un **nouvel essai compté** et suggérée **après** avoir vu ces résultats, donc à juger avec d'autant plus de prudence :
  1. un HAR relatif **protégé en crise** (le plus grand du relatif et de HAR quand le risque récent dépasse nettement le risque habituel) ;
  2. un « marché du jour » dans l'ordre des titres (VIX × bêta), déjà utile au niveau à 1 mois (§ 16).

---

## 21. Résultats des essais « HAR relatif protégé en crise » et « IA + climat de marché » (§§ 4.25-4.26 ; lot du 25/11/2026 21:00 UTC, PR #45)

### 21.1 HAR relatif protégé en crise : **non adopté** (règles 1, 2 et 3 non réunies)
| Règle | Mesure | Résultat |
|---|---|---|
| 1. Niveau | QLIKE 0,363 contre 0,399 pour HAR, t = −0,44, p 0,33 (il fallait < 0,0029) | **échoue** |
| 2. Crises | 2008 : 1,04 ; **2020 : 1,63** (relatif seul : 1,72) ; 2022 : 0,74 | **échoue** : la protection n'aide presque pas |
| 3. Stabilité | meilleur dans 1 fenêtre sur 4 | **échoue** |
| 4. Biais | alertes de surestimation 9 → 5, aucune sous-estimation | réussit |
| 5. Placebo | t = +1,79 | réussit |

- **Lecture** : la protection s'active pour 9 % des prévisions, quand le titre est **déjà** agité. Mais le défaut du relatif en 2020 vient des chocs
  **pas encore arrivés** : une prévision datée de février 2020, sur un titre calme, ne voit aucun choc et reste basse. Aucune règle fondée sur le
  passé du titre ne peut l'anticiper.
- **Ce que cela apprend sur HAR** : sa surestimation des titres calmes (§ 18) joue le rôle d'une **assurance** contre les chocs imprévus. La corriger
  améliore la calibration en temps normal, et le paie en crise. Ce n'est pas un défaut à supprimer, c'est un compromis.

### 21.2 IA + climat de marché : **non adoptée** (règles 1, 2 et 3 non réunies)
| Règle | Mesure | Résultat |
|---|---|---|
| 1. Preuve | écart d'IC +0,0034, t = 2,37 < seuil 2,85 | échoue |
| 2. Taille | 0,0034 < 0,005 ; positif dans 4 fenêtres, mais presque nul dans les deux dernières | échoue |
| 3. Placebo | VIX d'**un an plus tôt** : écart +0,0021, **t = 3,66** | **échoue** : un faux VIX « aide » presque autant |

- **Lecture** : un VIX décalé d'un an n'a aucune information sur le risque à venir, et il « aide » pourtant. Une variable identique pour tous les
  titres d'une date sert donc surtout au modèle de **repère de période** : il apprend « comment classer à telle époque », pas « comment classer
  quand le marché est nerveux ». Le placebo, fixé à l'avance, a détecté cet artefact. Importance des deux variables : 0,7 % et 0,5 %.
- **Décision** : l'IA actuelle reste.

### 21.3 Bilan des quatre essais d'amélioration (§§ 20-21)
- Le modèle publié **ne change pas** : ordre des titres par l'IA, niveau par HAR.
- Familles : « références » 17 essais ; « classement » 7 essais.
- Ce qui reste vrai et utile :
  1. l'IA classe mieux que HAR, y compris dans les secteurs et avec les anciens membres (§ 19) ;
  2. la surestimation des titres calmes par HAR est **prudente** et sert d'assurance contre les chocs (§ 21.1) ;
  3. les volatilités récentes apportent un gain **réel mais petit** au classement (§ 20.2).
- **Pas de nouvel essai proposé** : les pistes restantes seraient de plus en plus ajustées sur les résultats déjà vus (risque de sur-apprentissage
  du protocole lui-même). La surveillance continue (re-test et audit mensuels) prend le relais.

---

## 22. Résultats de l'audit des quatre autres modèles (§ 4.27 ; lot du 26/11/2026 11:03 UTC, PR #46)

### 22.1 Tableau de synthèse
| Modèle | Horizon | IC avant (survivants) | IC après (+ anciens membres) | t / seuil (nouveau comptage) | Verdict | Placebo |
|---|---|---|---|---|---|---|
| Rendement publié | 1 mois | — | 1,1 % (publié : momentum) | 1,20 / 3,00 | non probant | — |
| Rendement publié | 6 mois | 3,7 % | **2,2 %** | 1,26 / 3,25 | non probant | IC 0,1 %, t 0,09 : propre |
| Rendement publié | 1 an | 7,7 % | **4,4 %** | 1,55 / 3,67 | non probant | — |
| Ensemble XGBoost + linéaire | 6 mois | 4,2 % | 4,0 % | 2,50 / 3,25 | non probant | IC 0,2 %, t 0,25 : propre |
| Ensemble XGBoost + linéaire | 1 an | 7,1 % | 6,8 % | 2,76 / 3,67 | non probant | — |
| CNN sur les courbes | 6 mois | −0,4 % | −0,9 % | −0,71 / 3,25 | non probant | t 0,35 : propre |
| Régime (logistique) | 6 mois | AUC 0,52 | AUC 0,52 | −1,02 / 2,31 | non probant | t −1,63 : propre |
| Régime (XGBoost) | 6 mois | AUC 0,51 | AUC 0,51 | −0,88 / 2,31 | non probant | t −1,16 : propre |

- **Aucune fuite** (règle C) : les huit placebos sont nuls. **Aucun verdict ne change** (règle A). **Aucun signal concentré** sur les petites (règle D).
- **Comptage (règle B)** : la famille « rendement » compte **16** essais (et non 39 avec l'ancien comptage, qui incluait les examens de l'IA de risque).
  Les seuils baissent (6 mois : 3,61 → 3,25 ; 1 an : 4,15 → 3,67), mais aucun modèle ne les franchit avec l'un ou l'autre comptage.

### 22.2 Modèle de rendement publié : une partie de son signal venait du biais du survivant
- Avec les anciens membres, son IC **baisse de 40 %** : 3,7 % → 2,2 % à 6 mois, 7,7 % → 4,4 % à 1 an. Sur les seuls survivants, il semblait
  meilleur parce que les titres qui ont ensuite quitté l'indice (et souvent chuté) manquaient.
- À 1 mois, le classement publié est déjà le **momentum** (règle du serveur : le meilleur des trois en test), avec un IC de 1,1 %.
- L'appli le présente déjà comme une **hypothèse**, pas une prévision prouvée : rien à changer, sinon la correction de fidélité (F) des scores publiés.

### 22.3 Ensemble : le plus robuste, mais toujours sous le seuil
- Son IC ne bouge presque pas avec les anciens membres (4,2 % → 4,0 % à 6 mois ; 7,1 % → 6,8 % à 1 an), et il reste positif dans tous les quintiles
  de taille. C'est le modèle de rendement le plus solide, mais t = 2,5 et 2,8 restent sous les seuils (3,25 et 3,67). Limite : les comptes SEC des anciens
  membres sont souvent absents (rang neutre 0,5).

### 22.4 CNN : rien
- IC négatif et non significatif, comme avant. Aucun signal dans la forme des courbes.

### 22.5 Régime de marché : moins bon que la simple fréquence historique
- AUC **0,51 à 0,52** (0,50 = hasard), log-loss et score de Brier **moins bons que le taux de base** (une baisse de 10 % dans 23 % des semestres).
- **Sans 2008-2009**, AUC 0,48 : le peu de signal venait de cette seule crise (alerte de la règle E). Par décennie : 2000 : 0,52 à 0,60 ;
  2010 : 0,43 à 0,44 ; 2020 : 0,46 à 0,61.
- **Calibration** : la logistique annonce 55 % de risque dans son quintile le plus inquiet, pour 32 % de baisses réelles, et 5 % dans le plus
  calme, pour **25 %** de baisses réelles. Ses probabilités ne sont pas fiables.
- **Conséquence** : il n'est affiché nulle part dans l'appli (seulement dans la liste du laboratoire). Il ne doit pas l'être.

### 22.6 Bilan
- Des cinq modèles du projet, **seule l'IA de risque** (ordre des titres) est probante. Les modèles de rendement et de régime ne prévoient rien de
  façon prouvable, ce qui rejoint la littérature (le rendement est très difficile à prévoir, le risque beaucoup moins).
- L'appli est cohérente avec ces résultats : rendement attendu par le CAPM (une hypothèse réglable), classements de rendement présentés comme
  hypothèses, régime absent.

---

## 23. Critique d'ensemble des modèles et plan d'amélioration (26/11/2026)

### 23.1 Ce qui est établi
- **Prouvé** : l'IA de risque, pour **l'ordre** des titres (IC 0,80 contre 0,77 pour HAR, avec les anciens membres et dans les secteurs ; § 19).
- **Non prouvé** : le niveau de risque (laissé à HAR, prudent), le rendement (modèle publié, ensemble, CNN) et le régime de marché (§ 22).

### 23.2 Défauts communs
1. **Dividendes absents des rentabilités** : le défaut le plus concret. Correction au § 4.28.
2. **Biais du survivant résiduel** : 39 % des membres de 2008 absents (faillis, rachetés). Il est mesuré chaque mois, mais seule une source payante
   de titres disparus le corrigerait.
3. **Puissance faible** : 13 à 27 périodes indépendantes pour des cibles à 6 mois et 1 an. Un vrai IC de 3 à 5 % est presque indétectable.
   C'est la raison de fond des verdicts « non probant » du rendement, plus qu'un défaut des modèles.
4. **Secteur actuel appliqué au passé** ; secteur inconnu des anciens membres.
5. **Risque d'essais à rebours** : 17 essais de niveau, 7 de classement, dont plusieurs proposés après avoir vu les résultats (§§ 20-21).
   Le seuil corrigé protège, mais ajouter encore des variantes deviendrait du sur-ajustement du protocole lui-même.

### 23.3 Modèle par modèle
| Modèle | Ce qui va | Ce qui ne va pas |
|---|---|---|
| IA de risque (ordre) | Gain prouvé et robuste ; aucun groupe sous-estimé | Gain modeste (+0,03) ; `vol_3m` porte 61 % de l'importance ; le re-test mensuel portait sur l'univers actuel seulement |
| Niveau HAR | Prudent : sa surestimation des titres calmes protège des chocs | Rapport de variance 1,16, très variable dans le temps ; titres calmes un peu sous-pondérés |
| Rendement publié | Aucune fuite ; affiché comme hypothèse | IC divisé par 1,7 avec les anciens membres ; cible sans dividendes ; réentraîné 3 fois par jour pour rien (scores non affichés) |
| Ensemble | Le plus robuste (IC 4,0 % et 6,8 %), positif pour toutes les tailles | t = 2,5 et 2,8, sous les seuils ; comptes SEC des anciens membres souvent absents |
| CNN | — | IC négatif depuis le début ; coûte PyTorch dans deux workflows |
| Régime | Aucune fuite | Au niveau du hasard, moins bon que la fréquence historique ; une dizaine d'épisodes indépendants seulement |

### 23.4 Plan (dans l'ordre, une PR par étape, documentée ici)
1. **Rentabilités dividendes compris** (§ 4.28) : correction de données.
2. **Re-test mensuel de l'IA de risque sur les anciens membres aussi**, comme l'examen : correction.
3. **Rangement** : modèles de rendement réentraînés une fois par semaine ; CNN et régime retirés de la liste par défaut du laboratoire
   et PyTorch des workflows (code gardé).
4. **Un seul essai de confirmation de l'ensemble** sur le S&P MidCap 400 (protocole à écrire, essai compté, accord de l'utilisateur).
   S'il confirme, il devient le classement de rendement publié ; sinon la recherche sur le rendement est close et le CAPM reste seul.
5. **Constat au niveau du portefeuille** : volatilité prévue contre volatilité réalisée du portefeuille conseillé, semestre par semestre.
- **Non proposé** : de nouvelles variantes de niveau ou de classement (point 5 du § 23.2).

---

## 24. Résultats avec les rentabilités dividendes compris et le re-test aligné (§§ 4.28-4.29 ; lot du 26/11/2026 19:07 UTC)

### 24.1 IA de risque : renforcée
- **Re-test mensuel aligné** (`risque_volatilite`, univers actuel **et** anciens membres) : 6 mois **probant**, gain d'IC +0,041,
  t = 7,3 > seuil 2,97 (avant, sur les seuls survivants : +0,044 et t = 6,6). À **1 an**, il devient aussi **probant** (t = 3,6 > 3,3) ; avant, il
  ne l'était pas (t = 3,0). La publication ne porte que sur 6 mois : rien ne change dans l'appli.
- **Examen** : l'IA reste meilleure que HAR sur l'ordre (gain +0,029, t = 5,5 > 2,72) ; hybride publié.
  En niveau, l'hybride reste un peu moins bon que HAR (DM t = +2,41, sous le seuil corrigé 2,63), comme au § 19.3.
- **Audit des biais** : inchangé (rapport de variance 1,15, 9 alertes de surestimation, aucune sous-estimation).

### 24.2 Modèles de rendement : encore plus faibles avec les dividendes
| Modèle | Horizon | IC sans dividendes (§ 22) | IC avec dividendes | t / seuil | Verdict |
|---|---|---|---|---|---|
| Rendement publié | 1 mois | 1,1 % | 0,9 % | 0,96 / 3,00 | non probant |
| Rendement publié | 6 mois | 2,2 % | **1,4 %** | 0,69 / 3,25 | non probant ; **signal concentré sur les petites** (alerte D) |
| Rendement publié | 1 an | 4,4 % | **3,0 %** | 0,99 / 3,67 | non probant |
| Ensemble | 6 mois | 4,0 % | 4,3 % | 2,47 / 3,25 | non probant |
| Ensemble | 1 an | 6,8 % | 6,6 % | 2,50 / 3,67 | non probant |

- **Lecture** : une partie du « signal » du modèle publié venait de ce qu'il évitait les titres à fort dividende, comptés à tort comme
  sous-performants. Ce qui reste est faible et, à 6 mois, porté surtout par les petites capitalisations. L'**ensemble**, lui, ne bouge pas :
  c'est bien le seul candidat pour l'essai de confirmation (étape 4).
- Placebos nuls (pas de fuite). L'appli n'affiche pas ces scores : aucun changement visible.

### 24.3 Marge de « Je limite le risque » : nettement abaissée (automatique, déjà en service)
- `examen_marge` réapprend la marge à chaque passage et l'écrit dans `model_runs` (`marge_risque`), que l'appli lit. Avec les anciens membres
  (§ 4.22, première exécution de cet examen depuis) et les dividendes :
  - marge à 15 % : **0,89 → 0,70** (l'appli vise désormais 70 % de la limite choisie, au lieu de 89 %) ;
  - part des semestres où la limite est tenue avec la marge : 57 % → **43 %** ; verdict « insuffisante » ;
  - volatilité réelle du portefeuille « limite 15 % » du backtest : 19 % → **27 %** ; portefeuille « meilleur ratio » : 26 % → 34 %.
- **Lecture** : ajouter les titres sortis de l'indice rend le passé plus risqué, ce qui est attendu (certains ont chuté avant de sortir).
  **Mais l'ampleur doit être vérifiée** : les anciens symboles peuvent avoir des cours erronés (sauts, symboles réattribués) que le garde-fou de
  couverture ne détecte pas, et le nettoyage du § 4.17 (cours < 5 $, sauts > 50 %) n'est pas appliqué au backtest.
- **Décision** : la nouvelle marge reste en place, car elle va dans le sens **prudent** (moins de risque visé). La vérification est
  l'étape 5 du plan (§ 23.4) : risque prévu contre risque réalisé du portefeuille, **avec et sans** nettoyage des données des anciens membres.

---

## 25. Résultats de la vérification de la marge (§ 4.30 ; lot du 26/11/2026 21:00 UTC, PR #48)

### 25.1 Les trois calculs (révision tous les 6 mois, dividendes compris)
| | Marge IA + HAR, limite 15 % | Semestres tenus | Marge historique 3 ans, 15 % | Volatilité réelle « limite 15 % » | Volatilité réelle « meilleur ratio » |
|---|---|---|---|---|---|
| (a) Actuel (+ anciens membres) | **0,70** | 43 % | 0,81 | 26,6 % | 34,3 % |
| (b) Survivants seuls | **0,90** | 51 % | 0,88 | 19,0 % | 26,0 % |
| (c) Sans les pics aberrants | **0,66** | 46 % | 0,81 | 24,3 % | 32,3 % |

- **Pics aberrants** : 256 sur 19 titres, dont 255 chez d'anciens membres (exemple : `COMS`, plusieurs sauts de +100 à +375 % effacés
  en quelques jours entre 2010 et 2014, typique d'un symbole repris par une petite société). Les retirer baisse un peu le risque réalisé
  (26,6 % → 24,3 %), mais **pas la marge** : écart −0,03.

### 25.2 Décision (règle du § 4.30)
- La marge nettoyée ne dépasse pas l'actuelle de plus de 0,05 : **la marge publiée de 0,70 reste**. Le nettoyage n'est pas adopté.

### 25.3 Lecture
- **L'écart vient bien des anciens membres** : sur les seuls survivants, on retrouve la marge d'avant (0,90). Les titres qui ont ensuite quitté
  l'indice ont été, pendant qu'ils en faisaient partie, plus risqués que prévu. C'est le biais du survivant qui, jusque-là, rendait la promesse
  « Je limite le risque » trop optimiste.
- **Les erreurs de cours flagrantes n'expliquent pas l'écart** : les pics retirés sont réels mais peu nombreux et pèsent peu.
- **Limite** : un symbole réattribué dont la série est continue (sans pic) ne peut pas être détecté par cette règle. Une part de l'écart
  pourrait encore venir de telles séries ; c'est l'incertitude restante, dans le sens prudent.
- **Pour l'utilisateur** : avec la mesure IA + HAR et une limite de 15 %, l'appli vise environ 10,5 % ; avec l'historique 3 ans, environ 12,2 %.
  Même ainsi, la limite n'a été tenue que dans 43 % (IA + HAR) à 68 % (historique) des semestres du backtest : **la limite est un objectif,
  pas une garantie**, et l'historique 3 ans tient mieux la limite que l'IA + HAR à 15 %.

---

## 26. Résultat de la confirmation de l'ensemble sur le S&P MidCap 400 (§ 4.31 ; lot du 26/11/2026 22:14 UTC, run n° 75, PR #49)

### 26.1 Chiffres (un essai compté, le 17e de la famille rendement)
| | S&P MidCap 400 (330 titres jamais membres du S&P 500) | Rappel : S&P 500 avec anciens membres (§ 24.2) |
|---|---|---|
| IC moyen à 6 mois | **12,2 %** | 4,3 % |
| t / seuil corrigé | **7,65 / 3,28** (27 périodes indépendantes) | 2,47 / 3,25 |
| Placebo (cible mélangée) | IC 0,2 %, t = 0,16 : aucune fuite | nul |
| Écart entre quintiles extrêmes | 22 points sur 6 mois | — |
| Stabilité | IC de 11 à 13 % sur chacune des 4 fenêtres de 2012 à 2026 ; positif chaque année | — |

- Les 4 conditions de la règle sont remplies : **verdict de la règle, « confirmé »**.
- Comptes SEC disponibles pour 39 à 65 % des titres-dates selon le ratio. Environ 257 titres par date. Tests de 2012 à 2026.

### 26.2 Lecture critique : ce résultat est contaminé par le biais du survivant
Un IC presque **trois fois** celui du S&P 500, avec la même recette, est invraisemblable pour un signal de rendement. Les contrôles disent pourquoi.
- **Rendement réalisé (alpha sectoriel à 6 mois) par quintile** :

  | Quintile | Rendement réalisé |
  |---|---|
  | Titres les **moins échangés** (les plus petits à l'époque) | **+20 %** |
  | Les 4 autres quintiles de liquidité | entre −2 % et +3 % |
  | Volatilité passée la plus forte | +21 % |
  | Bêta le plus fort | +17 % |
  | Plus forte hausse sur 1 mois | +20 % |

  Aucun marché réel ne paie +20 % en 6 mois, en moyenne et chaque année, pour détenir les petits titres volatils.
- **Le mécanisme** : on ne connaît que les membres **actuels** du S&P 400. Un titre qui était petit et volatil en 2012 et qui fait partie
  aujourd'hui des midcaps a **forcément** monté. Ceux qui ont chuté (faillites, retour parmi les petites capitalisations) ont disparu de la liste.
  Choisir les titres d'après leur appartenance d'aujourd'hui revient à regarder l'avenir. Le modèle apprend « petit et volatil → hausse »,
  ce qui n'est vrai que parmi les survivants.
- **Preuve dans les groupes** : à taille comparable (à l'intérieur de chaque quintile de taille), l'IC tombe à **3 à 7 %**, l'ordre de grandeur
  du S&P 500. L'essentiel des 12 % vient donc du pari sur la taille, exactement celui que le biais du survivant fausse.
- **Erreur du protocole** : le § 4.31 annonçait un biais « dans un sens inconnu ». C'était faux. Pour un modèle qui utilise la taille et la
  volatilité, le sens est connu : il **gonfle** le résultat. Le § 19 l'avait déjà montré sur le S&P 500 : sur les seuls survivants, l'IC était
  1,7 fois plus haut. L'erreur est consignée ici plutôt que corrigée après coup.
- **Le placebo ne protège pas de ce biais** : il détecte une fuite dans le calcul, pas une sélection de l'échantillon sur l'avenir.

### 26.3 Décision
- **Selon la règle écrite, l'essai est « confirmé ».** Mais la conséquence prévue (publier l'ensemble comme classement de rendement) reposerait
  sur une preuve que les données elles-mêmes montrent biaisée. **L'ensemble n'est pas publié** sur cette base : rien ne change dans l'appli.
  Le CAPM reste le rendement utilisé par le portefeuille, et le modèle publié reste affiché comme une hypothèse.
- **Ce qu'on peut retenir** : à taille comparable, l'ensemble garde un IC de 3 à 7 % sur des titres nouveaux. Ce n'est pas contradictoire avec
  le S&P 500 (4,3 %), mais ce n'est pas une preuve : ce constat est fait après coup, et le biais du survivant joue aussi à l'intérieur de
  chaque quintile.
- **Essai consommé** : il ne sera pas relancé (garde-fou du code). Une confirmation propre demanderait la composition **historique** du S&P 400
  (source payante) ou une variante neutre à la taille, qui serait un nouvel essai compté (18e).
- **Recommandation** : clore la recherche sur le rendement, comme prévu en cas d'échec, faute de données capables de trancher.
  **Décision laissée à l'utilisateur** : clore, ou payer une source de composition historique.

---

## 27. Holm au lieu de Bonferroni : conséquences mesurées, pas adopté (27/11/2026)
- **Question de l'utilisateur** : le seuil corrigé monte à chaque essai, donc l'ordre des essais compte-t-il ?
  - **En pratique, non** : le re-test mensuel rejuge chaque variante d'une famille avec le nombre d'essais du moment, et l'appli lit le dernier
    verdict.
  - **Mais deux cas dépendent de l'ordre** :
    - les essais lancés une seule fois (examens, § 4.31) gardent le seuil de leur date ;
    - un échec ancien compte pour toujours.
- **Holm** : on classe les essais du plus fort au plus faible. Le 1er est comparé à 5 %/n, le 2e à 5 %/(n−1), et ainsi de suite, en s'arrêtant au
  premier échec. Le risque global reste de 5 %, l'ordre de passage ne compte plus, et la règle est un peu moins sévère.
- **Conséquences calculées sur les derniers résultats** (seuils de Student, mêmes périodes indépendantes) :
  - **rendement (17 essais)** : aucun changement. Seule la confirmation sur les midcaps passe, et elle passait déjà (§ 26). Le 2e plus fort
    (alpha sectoriel 6 mois, t = 2,74) reste sous son seuil de Holm (3,26), donc tout s'arrête là ;
  - **risque (8 essais)** : un seul changement. « IA de volatilité avec les comptes SEC, 1 an » passerait de justesse (t = 3,06 contre 3,04 ;
    Bonferroni : 3,29). Cette variante n'est pas publiée, donc **aucun changement visible dans l'appli** ;
  - la perte maximale (t = 2,40 et 2,26) reste sous ses seuils de Holm (2,68 et 2,56).
- **Décision** : pas adopté pour l'instant. Décision laissée à l'utilisateur, l'enjeu pratique étant nul aujourd'hui.

## 28. Monte Carlo interactif : la probabilité en chaque point (27/11/2026 ; affichage, aucun essai)
- **Demande** : afficher une **probabilité** plutôt qu'un rendement, en passant le doigt sur la courbe du Monte Carlo.
- **Pourquoi c'est légitime** : la dispersion des trajectoires vient du **risque**, qui se prévoit (IA de volatilité ou historique 3 ans). Le
  centre vient de l'hypothèse de rentabilité (CAPM), affichée comme hypothèse. Une probabilité de rendement titre par titre (« ce titre battra-t-il
  le marché ? ») ne serait pas plus prouvée que les classements testés (§§ 22-26) : elle n'est pas proposée.
- **Calcul** : pour chaque jour simulé, on garde les 101 centiles (0 à 100 %) des 1 000 trajectoires. Au point touché (date, montant), la part des
  trajectoires au-dessus est interpolée entre centiles. En dehors des trajectoires simulées, l'appli affiche « < 1 % » ou « > 99 % ».
- **Affichage** : pointillés sur la date et le montant visés, puis « Dans 15 mois, plus de 10 592 € (+6 % par rapport à la mise) : 52 % des
  trajectoires ». Le doigt glisse sur le graphique sans faire défiler la page.
- **Tests** : centiles croissants ; 50 % à la médiane ; 0 et 1 aux extrêmes ; cohérence avec la « probabilité de finir en perte ».

## 29. Clôture de la recherche sur le rendement (décision de l'utilisateur, 27/11/2026)
- **Décision** : pas de source payante de composition historique (son coût pèserait sur la rentabilité), et **recherche sur le rendement close**.
- **Ce qui reste** :
  - le portefeuille utilise le **CAPM** (taux sans risque + bêta × prime de 5 %), pondéré à 90 %, plus 10 % de rendement historique ;
  - le bêta est le coefficient directeur d'une régression par moindres carrés des rendements du titre sur ceux du marché. C'est la seule
    « régression » utile ici, car elle mesure du risque, qui se prévoit ;
  - le modèle de rendement publié reste réentraîné chaque semaine et affiché comme **hypothèse** ;
  - le re-test mensuel des variantes existantes continue, désormais avec Holm (§ 4.32). **Si un re-test rend une variante significative**, cela
    se verra dans le laboratoire. Son usage dans le portefeuille demanderait une décision de l'utilisateur et une PR : rien d'automatique.
- **Ce qui s'arrête** :
  - aucune nouvelle variante de rendement (ni droite de tendance, ni nouveau modèle) ;
  - la confirmation sur les midcaps ne sera pas relancée (garde-fou du code).
- **Pourquoi** :
  - 17 essais, aucun probant sur des données propres ;
  - la seule « confirmation » est contaminée par le biais du survivant (§ 26) ;
  - la puissance est faible (13 à 27 périodes indépendantes) : un vrai signal de 3 à 5 % resterait presque indétectable avec les données gratuites ;
  - une droite de tendance sur le cours est un momentum déjà testé (§ 26), et sa pente est trop imprécise (environ ±17 points par an sur 3 ans).
- **À la place** : les probabilités du Monte Carlo interactif (§ 28), dont la dispersion vient du risque.

### 29.1 Premier passage avec Holm (lot du 27/11/2026 13:09 UTC, run n° 78, PR #51)
- Le passage de la PR relance le re-test de l'IA de risque (`risque_volatilite`) et les examens. Les autres essais de la famille « risque » sont
  repris de leur dernier résultat.
  - **6 mois** : rang 1, seuil de Holm 2,97, identique à Bonferroni ; t = 7,34 : **probant**, inchangé (publication inchangée).
  - **1 an** : rang 3, seuil de Holm **3,14** (Bonferroni : 3,29) ; t = 3,65 : **probant**, inchangé.
- Les examens gardent leurs propres règles : hybride publié (t = 5,6) ; l'IA reste meilleure que HAR (t = 5,5) ; HAR-X confirmé ;
  audit des biais inchangé (9 alertes de surestimation).
- **Prochain rejugement complet** : le re-test mensuel du 2 décembre relance toutes les variantes de rendement et de risque. C'est là que
  « IA de volatilité avec les comptes SEC, 1 an » devrait passer, comme calculé au § 27. Elle n'est pas publiée : rien ne change dans l'appli.

## 30. Bouton « Ré-entraîner » dans l'en-tête (28/11/2026 ; affichage, aucun essai)
- **Constat de l'utilisateur** : la relance du calcul était introuvable. Elle était dans une carte repliée des Paramètres et en bas
  d'Analyse › Risque. Le ↻ de l'en-tête, seul visible, ne fait que recharger les données déjà calculées.
- **Changement** : sur l'Accueil, le Portefeuille et le Marché, un bouton à icône de puce est placé **à côté du ↻**. Le ↻ s'appelle désormais
  « Recharger les données (sans recalculer) ».
- **Minuteur dans le bouton** (mêmes délais que la fonction `relancer-calcul`) :
  - pendant la demande, puis pendant le calcul : temps écoulé (« 2:17 »), avec un contour qui pulse ;
  - après un calcul : **compte à rebours** avant de pouvoir relancer (10 min, « 6:38 »), en gris ;
  - au repos : l'icône. Un toucher demande confirmation, puis lance le calcul.
- **Inchangé** : il faut être connecté (onglet Positions) ; la barre de progression en haut de l'écran donne toujours l'étape et le pourcentage.

## 31. Légende de la zone hachurée du curseur « Je limite le risque » (28/11/2026 ; affichage)
- **Question de l'utilisateur** : à quoi correspond la barre hachurée sous le curseur ?
- **Sens** : les limites trop basses pour les titres retenus. Le portefeuille le plus calme possible a un risque `volMin`. Comme l'appli vise
  la limite × marge (§ 25), toute limite sous `volMin / marge` donne le même portefeuille.
- **Avant** : l'explication n'apparaissait que si le curseur était dans la zone.
- **Maintenant** : une légende permanente, avec un échantillon du motif hachuré, l'explique sous le curseur, avec les deux chiffres
  (risque le plus calme possible et limite correspondante).

## 32. Ratio de Sharpe à côté de « Rentabilité pour 1 % de risque » (28/11/2026 ; affichage)
- **Demande de l'utilisateur** : afficher les deux mesures, avec le taux sans risque, et expliquer l'hypothèse de rentabilité dans une bulle « i ».
- **Rentabilité pour 1 % de risque** = rentabilité ÷ volatilité (inchangée). Simple à lire, mais elle ne retire pas ce que rapporte un placement
  sans risque : elle flatte un peu les portefeuilles calmes.
- **Ratio de Sharpe** = (rentabilité − taux sans risque) ÷ volatilité. C'est la mesure de référence.
  - Le taux est celui des Paramètres : par défaut le taux du Trésor américain à 3 mois, publié par le serveur (§ 2.1). La bulle donne le calcul
    chiffré et l'origine du taux.
  - **Repère** : le S&P 500 dans les mêmes hypothèses (bêta 1) a un Sharpe = prime de risque ÷ 18 % ≈ 0,28.
- **Bulle « i » de la rentabilité de long terme** : 90 % CAPM (taux sans risque + bêta × prime 5 %) et 10 % de rendement des 3 dernières années,
  avec les valeurs réglées. C'est une hypothèse, pas une prévision (§ 29).
- **Où** : l'Accueil (portefeuille conseillé) et le Portefeuille (grille 2 × 2). Les tableaux de backtest gardent la mesure simple : le taux
  sans risque a varié sur la période.

---

## 33. Résultat de la vérification du Monte Carlo (§ 4.33 ; lot du 29/11/2026 21:41 UTC, run n° 80, PR #55)

### 33.1 Couverture de la bande 5 %-95 % (attendu : 90 %), backtest hybride 2006-2026
| Version | Horizon | « Meilleur ratio » | « Limite 15 % » | Sous la bande (attendu 5 %) | Au-dessus (attendu 5 %) |
|---|---|---|---|---|---|
| **A, actuelle** | 6 mois | 88 % | 87 % | 6 % | 5-7 % |
| **A, actuelle** | **1 an** | **84 %** | **84 %** | **4-5 %** | **11-12 %** |
| **A, actuelle** | 3 ans | 73 % | 77 % | 0-3 % | 23 % |
| B, long historique par blocs | 1 an | 79 % | 79 % | 5-6 % | 15-16 % |
| C, volatilité variable | 1 an | 81 % | 78 % | 4-5 % | 15-17 % |

- Environ 250 dates mensuelles, mais qui se chevauchent : environ **20 périodes indépendantes à 1 an**, 41 à 6 mois et 6 seulement à 3 ans.
- Rang moyen du résultat réel parmi les trajectoires : 0,56-0,58 à 6 mois, 0,60-0,62 à 1 an, 0,68-0,76 à 3 ans. Un Monte Carlo juste donnerait 0,50.

### 33.2 Décision (règle du § 4.33)
- A couvre 84 % à 1 an, juste sous la zone 85-95 %. B et C font **moins bien** (79-80 %), donc aucune ne gagne 5 points : **A reste**.
- Signal prévu par la règle : bande **trop étroite d'environ 6 points** à 1 an. Il est affiché dans l'appli, sous le Monte Carlo.

### 33.3 Lecture
- **Le mauvais cas est fiable** : le résultat réel n'est tombé sous la borne « défavorable 5 % » que 4 à 5 % du temps à 1 an, et 0 à 3 % à 3 ans.
  Ce qui compte le plus pour la prudence est donc respecté.
- **Les écarts sont des bonnes surprises** : le résultat réel a souvent **dépassé** la borne « favorable 95 % » (11-12 % du temps à 1 an,
  23 % à 3 ans). Le problème n'est pas la largeur des queues (risque), mais le **centre** : l'hypothèse de rentabilité (CAPM, prime 5 %) a été
  plus basse que ce qu'ont donné les marchés américains de 2006 à 2026, une période très favorable.
- **Pourquoi B et C font moins bien** : elles ajoutent des krachs et une volatilité qui monte après les baisses. Cela élargit surtout le **bas**
  de la distribution et abaisse la médiane. Or les écarts étaient en haut : elles corrigent un défaut que le Monte Carlo n'avait pas.
- **Prudence statistique** : avec environ 20 périodes indépendantes, l'incertitude sur une couverture de 90 % est d'environ ±7 points.
  84 % n'est donc **pas significativement** différent de 90 %. Et cette période n'est qu'**un seul** passé possible : une décennie plate
  donnerait l'inverse.
- **Conséquence** : on ne change ni le Monte Carlo ni l'hypothèse de rentabilité. Relever la prime de risque pour coller à 2006-2026 serait
  ajuster l'hypothèse sur le passé, ce que la clôture du § 29 exclut.

## 34. Poche sans risque en service (04/12/2026 ; § 4.34)
- **Vérifié avec les vraies données** (portefeuille du 19 nov. 2026, 1 000 €, limite 10 %, mesure historique 3 ans) :
  - le portefeuille d'actions le plus calme est à 9 % ; la limite de 10 % avec la marge vise environ 8 % ;
  - l'appli place donc **89 % en actions (888 €)** et **11 % (112 €) dans la poche** ; risque du mélange 8 %, rentabilité supposée 6,6 %/an ;
  - le plan d'achat, les montants par titre et les crises rejouées portent sur les 888 € en actions ; la projection et le Monte Carlo
    portent sur les 1 000 €.
- **Réglages** : Paramètres › « Comment je construis le portefeuille ? » (poche activée par défaut, rendement 2 %/an).

## 35. Scénarios bull / flat / bear en service (04/12/2026 ; § 4.35)
- **Vérifié avec les vraies données** (portefeuille du 19 nov. 2026, 1 000 €, limite 15 %, 1 an, scénarios ±20 %) :
  - **portefeuille** : bêta **0,42**, c'est un portefeuille défensif. Bull (marché +20 %) : **1 110 €** (+11 %/an). Flat : 1 025 €. Bear
    (marché −20 %) : **940 €** (−6 %/an). Écart propre ±9 %/an ;
  - **exemple de ligne, CRWD** (bêta 1,58) : pour 143 €, bull 184 € (+29 %/an), flat 139 €, bear 94 € (−34 %/an), écart propre ±41 %/an ;
  - **BNY** (bêta ≈ 0,8) : pour 200 €, bull 234 €, bear 169 €.
- **Lecture** : une limite de risque basse choisit des titres peu sensibles au marché. Le bear fait perdre bien moins que le marché, mais le
  bull rapporte aussi bien moins. C'est le prix de la prudence, désormais visible en courbes.
- **Où** :
  - Portefeuille, dans la réponse : graphique et 3 tuiles ;
  - « Ce que j'achète » : toucher une ligne déplie ses scénarios ;
  - fiche titre : pour le montant prévu dans le portefeuille, sinon pour 100 € ;
  - le Monte Carlo est remonté juste sous la réponse (« Probabilités ») ;
  - réglages dans Paramètres › « Comment je projette et je suis ? ».

## 36. Courbe « Ce qu'aurait donné la méthode » (§ 4.36 ; lot du 04/12/2026 14:34 UTC, run n° 47353158759, PR #62)
| Janvier 2006 – juin 2026, frais et dividendes compris | Par an | Risque réalisé | Pire chute | 100 € devenus |
|---|---|---|---|---|
| Appli, « limite 15 % » (hybride, révision tous les 6 mois) | **+13,5 %** | **27 %** | −43 % | 1 319 € |
| Appli, « meilleur ratio » | +14,9 % | 34 % | −65 % | 1 667 € |
| S&P 500 (SPY) | +11,0 % | 19 % | −55 % | 846 € |

- **Lecture** :
  - les portefeuilles de l'appli ont fait mieux que l'indice par an, mais avec **beaucoup plus de risque**. Le « limite 15 % » a eu 27 % de
    risque réel, et cette faiblesse de la promesse est déjà connue (§§ 24-25). C'est pourquoi l'appli vise désormais sous la limite (marge) ;
  - l'appli l'écrit sous la courbe.
- **Prudence** :
  - ce surplus de rendement n'est pas une preuve. Le rendement reste une hypothèse (§ 29), et le biais du survivant n'est corrigé qu'en partie,
    puisqu'environ 39 % des membres de 2008 n'ont pas de cours (§ 23) ;
  - un pic isolé en 2011 sur la courbe orange vient probablement d'un cours erroné d'un ancien membre (§ 25). Il ne change pas les conclusions.
- **Fin en juin 2026** : les six derniers mois n'ont pas encore de prévision de risque testable (cible à 6 mois).

## 37. Présomptions de sens : résultats (§§ 4.37-4.38 ; lot du 04/12/2026 17:11 UTC, run n° 47382558659, PR #63)

### 37.1 Par la durée (§ 4.37) : la seule présomption solide
- **Portefeuille** (1 000 €, limite 15 %, poche comprise), probabilité d'être en gain :

  | 6 mois | 1 an | 3 ans | 5 ans | 10 ans |
  |---|---|---|---|---|
  | 67 % | 74 % | 85 % | 91 % | 96 % |

- **Une action seule**, par exemple une ligne du portefeuille : 52 % à 6 mois, 53 % à 1 an et 59 % à 10 ans. Son risque propre noie la tendance.
  C'est l'argument chiffré de la diversification et de la durée.
- Ces probabilités reposent sur l'hypothèse d'une prime de risque positive (§ 29). La durée seule ne protège pas d'une décennie perdue.

### 37.2 Par les signaux (§ 4.38) : aucun ne bat le hasard
| Signal | Favorable : a battu la médiane (IC 95 %) | Défavorable (IC 95 %) |
|---|---|---|
| Momentum 12 mois | 48,6 % (45,4-51,7) | 49,9 % (46,5-53,4) |
| Tendance (moyenne 200 j) | 48,9 % (45,9-51,9) | 50,1 % (46,9-53,2) |
| Valorisation (bénéfice ÷ cours) | 50,5 % (46,6-54,3) | 48,6 % (46,0-51,2) |
| Rentabilité | 50,6 % (47,3-53,9) | 49,6 % (47,1-52,0) |
| Calme (volatilité 3 mois) | 49,4 % (45,0-53,8) | 49,5 % (45,8-53,3) |

- **Mesure** : 1 028 semaines de 2006 à 2026, environ 41 périodes indépendantes de 6 mois (33 pour les signaux SEC), membres de chaque date
  (anciens compris), dividendes compris. 525 titres actuels reçoivent un état du jour.
- **Lecture** :
  - aucun intervalle n'exclut 50 %. Comme les avis d'analystes, ces signaux existent mais ne disent rien de mesurable sur les 6 mois
    suivants ;
  - le momentum, souvent cité, a même été légèrement défavorable sur cette période, ce qui rejoint les tests des §§ 22-26 ;
  - la valorisation est le seul signal où « bon marché » fait un peu mieux que « cher » (50,5 % contre 48,6 %), mais l'écart reste dans le bruit.
- **Affichage** : la carte de la fiche titre le dit en tête (« aucun de ces signaux n'a battu le hasard »), et chaque ligne précise
  « pas différent du hasard ». Le faisceau n'entre pas dans le portefeuille.
- **Mesure refaite** chaque mois avec le laboratoire.

## 38. Titres hors S&P 500 dans « Ajuster les titres » (04/12/2026 ; § 4.39, aucun essai)
- **En service** : la recherche couvre tous les titres suivis. Un titre hors S&P 500 porte l'étiquette « hors S&P 500 » et entre dans le
  calcul seulement s'il est imposé.
- **Contrôle à l'écran** (vraies données du S&P 500, bloc `hors_sp500` simulé en attendant la prochaine synchronisation) : ASML, cherché
  puis imposé, entre dans le portefeuille « limite 15 % » avec l'étiquette « imposé » ; les autres lignes restent des titres du S&P 500.
  Les poids exacts dépendront des vraies données d'ASML.
- **Conseil par défaut** inchangé, même univers, même résultat.

## 39. Résultat de l'examen du change (§ 4.43 ; lot du 06/12/2026 13:26 UTC, run n° 47654849839, PR #69)

### 39.1 Part des semestres où la limite a tenu, risque réel mesuré en euros (2006-2026, marge apprise, révision tous les 6 mois)
| Source | Limite | Référence (tout en dollars) | A : limite en dollars, jugée en euros | B : marge apprise en euros | C : tout en euros |
|---|---|---|---|---|---|
| historique 3 ans | 10 % | 27 % | 11 % | 11 % | 11 % |
| historique 3 ans | 15 % | 68 % | 46 % | 59 % | 60 % |
| historique 3 ans | 20 % | 70 % | 62 % | 65 % | **71 %** |
| IA + HAR | 10 % | 5 % | 0 % | 0 % | 0 % |
| IA + HAR | 15 % | 46 % | 24 % | 24 % | 26 % |
| IA + HAR | 20 % | 65 % | 62 % | 62 % | 63 % |
| **Moyenne des 6 cas** | | **47 %** | **34 %** | **37 %** | **39 %** |

- La colonne « Référence » redonne les chiffres du § 25 (68 % pour l'historique à 15 %), ce qui contrôle le calcul.
- C compte 35 semestres au lieu de 37 : les révisions dont le change manque sur plus de 10 % des 3 ans précédents sont
  sautées (règle du § 4.43).

### 39.2 Constats (2006-2026, ne décident de rien)
- **Volatilité du S&P 500** : 19,2 %/an en dollars, **20,9 %/an vu d'euros**. Le change seul : 11,1 %/an.
- **Corrélation du S&P 500 et du dollar (en euros)** : −0,13 en quotidien, −0,25 en hebdomadaire. Le dollar monte un peu quand la
  bourse baisse, mais pas assez pour compenser sa propre volatilité.
- **Crises (S&P 500)** : 2008 −56 % en dollars, −51 % vu d'euros ; 2011 −19 % / −10 % ; 2015-2016 −14 % / −16 % ; fin 2018
  −20 % / −18 % ; 2020 −34 % / −33 % ; 2022 −25 % / **−12 %**. Le dollar a amorti 5 crises sur 6 (à peine en 2020), nettement en 2011 et 2022.

### 39.3 Décision (règles du § 4.43)
- **R1** non : A n'atteint 70 % dans aucun cas. **R2** non : C n'atteint 70 % qu'une fois (historique, 20 %). **R3** non.
- **R4 : rien ne change.** La limite, la prévision et la marge restent en dollars ; `marge_risque_eur` n'est pas créée.

### 39.4 Lecture
- **Pour un investisseur en euros, la limite tient moins souvent** : 34 % des semestres en moyenne contre 47 % mesurée en dollars. Le
  change ajoute sa propre volatilité, et ne l'amortit qu'en partie pendant les crises.
- **Passer le calcul en euros n'y change presque rien** (39 % au mieux). La difficulté n'est pas la monnaie : même en dollars, la
  limite n'atteint pas 70 % (§ 25). Avec 12 lignes au plus, le risque réel varie bien plus que prévu.
- **Dans l'appli** : la bulle « Vu d'euros » donne ce résultat. La « Fiabilité du risque » reste mesurée en dollars, comme éprouvée.

## 40. Résultat de la vérification de la zone du suivi réel (§ 4.44 ; lot du 06/12/2026 13:52 UTC, run n° 47657405587, PR #70)

### 40.1 Part des écarts réels dans la zone habituelle (attendu : 90 %), 257 dates de 2006 à 2026, variante IA + HAR
| Portefeuille | 1 mois | 3 mois | 6 mois | Demi-largeur médiane de la zone (1 / 3 / 6 mois) |
|---|---|---|---|---|
| sharpe_max | 95 % | 95 % | 93 % | 9,0 / 15,5 / 22,0 points |
| risque_12 | 94 % | 93 % | 91 % | 5,7 / 9,8 / 13,9 points |
| risque_15 | 95 % | 94 % | 92 % | 5,8 / 10,1 / 14,2 points |
| **Moyenne** | **95 %** | **94 %** | **92 %** | |

- Hors de la zone, le portefeuille est plus souvent **au-dessus** qu'en dessous (à 6 mois : 7 % au-dessus, 1 % en dessous en
  moyenne). Une part vient du taux sans risque pris à 0 dans l'examen : pour un bêta inférieur à 1, il abaisse un peu l'attendu.

### 40.2 Lecture
- **La zone tient, avec un peu de marge** : elle contient un peu plus que les 90 % annoncés. Le risque propre mesuré sur 3 ans
  surestime légèrement l'écart à venir. L'appli affiche la part mesurée (« 95 % des fois » à 1 mois), sans corriger la zone.
- **La zone est large** : à 1 mois, un écart de ±6 points avec l'attendu reste habituel pour un portefeuille « limite 12 % ». Quelques
  semaines d'écart avec l'indice ne disent donc presque rien de la méthode, ce que la carte rappelle.
- Aucune décision n'était attachée à cet examen (§ 4.44).

## 41. Résultat de l'examen fiscal du compte-titres (§ 4.45 ; lot du 06/12/2026 14:21 UTC, run n° 47659355121, PR #71)

### 41.1 Rentabilité annuelle avant et après la flat tax de 31,4 % (composition historique du S&P 500, 2006-2026, 20,4 ans, en dollars)
| Cas | Révision | Avant impôt | Après impôt (tout vendu à la fin) | Coût de l'impôt | Ordres par an |
|---|---|---|---|---|---|
| historique 3 ans, `risque_15` | 1 mois | 7,5 % | 4,0 % | 3,5 points | 170 |
| | 6 mois | 10,7 % | 7,6 % | 3,1 points | 34 |
| | 12 mois | 11,0 % | 8,0 % | 3,0 points | 19 |
| IA + HAR, `risque_15` | 1 mois | 10,5 % | 6,3 % | 4,2 points | 178 |
| | 6 mois | 13,5 % | 9,4 % | 4,1 points | 34 |
| | 12 mois | 11,0 % | 8,1 % | 2,9 points | 20 |
| historique 3 ans, `sharpe_max` | 1 mois | 7,3 % | 3,8 % | 3,4 points | 177 |
| | 6 mois | 10,4 % | 7,5 % | 2,9 points | 36 |
| | 12 mois | 13,3 % | 9,7 % | 3,7 points | 23 |
| IA + HAR, `sharpe_max` | 1 mois | 9,2 % | 5,4 % | 3,8 points | 163 |
| | 6 mois | 14,9 % | 10,5 % | 4,4 points | 38 |
| | 12 mois | 14,0 % | 10,1 % | 3,9 points | 26 |

- Coût moyen de l'impôt : **3,7 points par an** (révision mensuelle), **3,6** (6 mois), **3,4** (12 mois). Cela représente environ
  30 % de la rentabilité avant impôt avec une révision à 6 ou 12 mois, et plus de 40 % avec une révision mensuelle.

### 41.2 Décision (règle du § 4.45)
- **Écart après impôt, révision annuelle moins semestrielle** :
  - +0,43 point (historique, `risque_15`) ;
  - −1,36 (IA + HAR, `risque_15`) ;
  - +2,17 (historique, `sharpe_max`) ;
  - −0,32 (IA + HAR, `sharpe_max`).
  - Moyenne : +0,23 point.
- La règle demandait au moins +0,25 point **dans les 4 cas** : **non**. Le réglage par défaut (6 mois) ne change pas. L'aide du réglage
  « Révision du portefeuille conseillé » donne seulement le coût mesuré.

### 41.3 Lecture
- **L'écart entre 6 et 12 mois vient surtout du marché, pas de l'impôt.** Avant impôt, les deux rythmes diffèrent déjà de −2,5 à
  +3,0 points, selon les dates où tombent les révisions. Le coût de l'impôt seul n'est que de 0,23 point par an plus bas avec la
  révision annuelle, en moyenne. Le sens varie d'un cas à l'autre (de −1,1 à +0,8 point).
- **La révision mensuelle est à éviter sur un compte-titres** : environ 5 fois plus d'ordres, une rentabilité avant impôt plus faible
  dans les 4 cas, et un impôt qui en prend plus de 40 %.
- **Repère, par calcul simple (non rejoué)** : un placement gardé 20,4 ans et imposé une seule fois à la fin perdrait environ 1,7 point
  par an à 10 % de rentabilité (1,9 point à 13 %). Les révisions coûtent donc, sur le compte-titres, environ 1 à 2,5 points d'impôt
  par an de plus que de tout garder. Ce sont les deux moyens d'y échapper que l'appli propose :
  - le PEA, où vendre n'est pas imposé tant qu'on ne retire rien ;
  - le rééquilibrage avec de l'argent neuf (« Sans rien vendre », onglet Positions).
- **Limites** :
  - le calcul est en dollars ; en réalité, la plus-value imposée est celle mesurée en euros, change compris ;
  - l'impôt sur les dividendes est laissé de côté ;
  - l'impôt est prélevé sur le portefeuille, ce qui ne crée pas de nouvelle plus-value (§ 4.45).

## 42. Résultats du laboratoire européen (§ 4.47 ; lot du 06/12/2026 14:57 UTC, run n° 47663393885, PR #73)

Ce lot ne contient que des **survivants** : 254 titres des indices de la zone euro d'aujourd'hui, sans les sociétés disparues ou
sorties. L'indice est EXSI.DE et le taux sans risque de 2 %.

### 42.1 IA de volatilité et hybride (test de février 2015 à 2026, environ 19 périodes indépendantes à 6 mois)
| Examen | Résultat | Seuil | Verdict |
|---|---|---|---|
| `risque_volatilite_eu` 6 mois | IC 0,741 contre 0,712 (volatilité passée), gain +0,029, t = 4,77 ; 87 % des dates gagnantes | Holm 2,44 (2 essais) | **probant** |
| `risque_volatilite_eu` 1 an | IC 0,736 contre 0,716, gain +0,019, t = 2,12 ; 9 périodes indépendantes | Holm 2,29 | non probant |
| `examen_hybride_eu` | ordre : IC 0,741 contre 0,712 (volatilité 3 mois), t = 4,77 ; niveau : QLIKE 0,2347 contre 0,2375 pour HAR (HAR pas meilleur, t = −1,63) | 2,77 (4 essais) | **hybride publiée** |
| `examen_ia_contre_har_eu` | IC 0,741 contre 0,711 pour HAR, gain +0,030, t = 3,97 ; 84 % des dates gagnantes | 2,87 (5 essais) | **l'IA reste** |

- **Décision (règle du § 4.47)** : les trois conditions sont réunies. La volatilité prévue « IA + HAR » sera donc publiée pour
  l'Europe (PR suivante), avec le re-test mensuel européen. C'est la même conclusion qu'aux États-Unis, sur des données indépendantes.

### 42.2 Marges de « Je limite le risque » (backtest de juin 2011 à juin 2026, 25 semestres)
| Limite | Historique 3 ans : marge (part tenue) | IA + HAR : marge (part tenue) | États-Unis, historique / IA + HAR |
|---|---|---|---|
| 10 % | 0,82 (52 %) | 0,64 (4 %) | 0,81 / 0,72 |
| 12 % | 0,82 (64 %) | 0,66 (48 %) | 0,85 / 0,72 |
| 15 % | 0,89 (72 %) | 0,65 (68 %) | 0,81 / 0,68 |
| 20 % | 0,89 (64 %) | 0,71 (60 %) | 0,93 / 0,62 |
| 25 % | 0,92 (68 %) | 0,77 (64 %) | 0,93 / 0,65 |

- L'appli prend, pour chaque limite, la plus prudente des deux marges (§ 4.40). En Europe, avec l'historique, c'est la marge
  européenne à 12 %, 20 % et 25 %, et l'américaine à 10 % et 15 %. Avec IA + HAR, c'est l'européenne à 10 %, 12 % et 15 %, et
  l'américaine à 20 % et 25 %.
- **IA + HAR en Europe** : sans marge, le portefeuille « limite 15 % » a eu un risque réel de 21 %/an, au-dessus de sa limite 65 % des
  semestres. Avec HAR seul : 17,5 % et 48 %. L'ordre de l'IA est meilleur titre par titre, mais le portefeuille qu'il construit
  sous-estime davantage son risque. La marge le corrige (0,65, limite tenue 68 % des semestres avec elle), d'où son importance.
- **La limite de 10 % n'est presque jamais tenue avec IA + HAR (4 %)**. En pratique, la poche sans risque fait le travail sous ce niveau (§ 4.34).

### 42.3 Rendements rejoués : à ne pas croire (biais du survivant)
- Révision tous les 6 mois : « limite 15 % » **24,9 %/an**, meilleur ratio 25,2 %/an, contre **8,8 %/an** pour EXSI.DE (2011-2026).
  Pertes maximales : −39 %, −39 % et −38 %.
- Cet écart vient surtout du biais du survivant : on rejoue la méthode sur les sociétés qui sont aujourd'hui dans les indices, souvent
  parce qu'elles ont monté. Aux États-Unis, avec les anciens membres, l'écart avec l'indice était de 2,5 points par an (13,5 %
  contre 11,0 %, § 36), contre 16 points ici.
- Décision : la courbe n'est pas affichée en Europe (écart au § 4.47, écrit plus haut).
- Rythmes de révision (même biais, à lire seulement entre eux) : tous les mois 23,1 %/an (148 ordres par an), tous les 6 mois 24,9 %
  (37), tous les ans 23,0 % (19). Comme aux États-Unis, la révision mensuelle n'apporte rien.

### 42.4 Faisceau européen (3 signaux de cours, depuis 2006, 254 titres)
- Momentum : 52,8 % [49,5-56,1] quand il est favorable. Tendance : 52,5 % [49,4-55,6]. Calme : 50,3 % [46,4-54,2].
- **Aucun signal n'est différent du hasard**, comme aux États-Unis (§ 37). Le faisceau est affiché en Europe avec cette mention.


## 43. Volatilité prévue en Europe en service, et re-test mensuel rendu robuste (06/12/2026 ; § 4.49)

### 43.1 Premier passage (synchronisation du 06/12/2026, 17 h UTC, PR #75 et #76)
- **Conditions du § 4.47 au dernier re-test** :
  - `risque_volatilite_eu` à 6 mois est probant (t 4,77 > Holm 2,44) ;
  - `examen_hybride_eu` est « publié » ;
  - `examen_ia_contre_har_eu` donne « l'IA reste ».
  - Source publiée : **IA + HAR**.
- **Publication** :
  - 237 des 256 titres européens ont une prévision dans `titres_snapshot_eu`. Les autres n'ont pas l'historique nécessaire et
    gardent la volatilité sur 3 ans.
  - Médiane prévue : **28,6 %**, contre 24,9 % sur 3 ans pour les mêmes titres. Les niveaux HAR sont plus hauts que l'historique,
    comme aux États-Unis (biais de +27 % mesuré au § 8), ce qui va dans le sens de la prudence.
- **Révision du 3 décembre complétée une fois** (amendement du § 4.49) : 235 des 252 titres de l'univers ont reçu la prévision.
  La révision américaine du 19/11/2026, qui avait déjà la sienne, n'a pas été touchée.
- **Suivi réel** : 237 prévisions enregistrées au 04/12/2026 dans `suivi_volatilite_eu`. Premier bilan possible le **31/05/2027**
  (`model_runs` « risque_volatilite_reel_eu », « en attente »).
- **Dans l'appli** (vérifié sur téléphone simulé, données réelles) :
  - le choix « Historique 3 ans | Prévision IA + HAR » est actif en Europe ;
  - avec la limite de risque de 15 %, l'appli vise 9,7 %, et la limite a été tenue 68 % des semestres au backtest européen
    depuis 2011 (marge la plus prudente des deux laboratoires, § 42) ;
  - la mention « survivants seulement » apparaît aux trois endroits prévus ;
  - aux États-Unis, rien n'a changé, sauf la période de test, désormais lue dans l'essai (« 2012-2026 » au lieu du « 2013-2026 »
    figé, la première date de test étant le 16/10/2012).

### 43.2 Re-test sur la PR #75 : la liste mêlée États-Unis + Europe fonctionne
Run n° 47675618971 : 31 minutes pour les 8 essais, sous la limite de 3 heures. Les verdicts sont reproduits.

| Essai | États-Unis | Europe |
|---|---|---|
| IA de volatilité à 6 mois | probant (t 7,35 > Holm 2,97) | probant (t 4,77 > Holm 2,44) |
| Examen de l'hybride | publié | publié |
| IA contre HAR | l'IA reste (t 6,75 > 2,72) | l'IA reste (t 3,97 > 2,87) |

### 43.3 Incident : le re-test mensuel de décembre perdu sur une panne réseau
- **Constat** : le re-test programmé (lancé par GitHub le 03/12/2026 à 03 h 47 UTC, run n° 47030335432) a échoué en 3 minutes.
  - La toute première lecture de la base a dépassé son délai (« The handshake operation timed out »).
  - Aucun essai n'a tourné, et rien ne relançait avant le mois suivant.
  - Les verdicts américains sont restés à jour, mais seulement parce que le re-test a été relancé à la main le 4 décembre.
- **Correction** (`db.avec_relances`) : après une panne réseau passagère, une lecture ou une écriture est relancée jusqu'à 4 fois.
  - Les attentes sont de 20, 40 puis 80 secondes.
  - Les autres erreurs remontent tout de suite.
  - La correction s'applique aux lectures paginées et aux écritures de la synchronisation, à la première lecture du laboratoire
    et à l'enregistrement de chaque résultat. Un résultat calculé en 30 minutes ne se perd donc plus sur une coupure.
  - **Limite** : si une écriture a abouti mais que sa réponse s'est perdue, la relance peut enregistrer le même résultat deux fois.
    C'est sans effet, car le dernier fait foi et les deux sont identiques.
- **Aucun essai ni verdict n'en dépend** : c'est de l'exploitation, pas de la méthode.

## 44. Résultats affichés : le dernier de chaque essai, et l'onglet Risque par marché (06/12/2026 ; affichage, aucun essai)
- **Défaut** : l'appli lisait les N dernières lignes de la table `experiences` (40 pour les examens, 60 pour le laboratoire).
  - Chaque re-test mensuel repoussait hors de cette fenêtre les épreuves faites une seule fois.
  - Au 06/12/2026, la carte « Examen approfondi » n'en montrait plus que 3 sur 10. Ne s'affichaient plus : méthodes reconnues,
    calibration, crises, placebo, sensibilité, MidCap 400, frais réels (toutes du 19/11/2026).
  - Les résultats étaient bien en base. Ce qui manquait, c'était leur affichage, donc la preuve visible.
- **Correction** :
  - Une vue `derniers_essais` donne la dernière ligne de chaque couple (essai, horizon). Elle respecte les droits de la table
    (`security_invoker`).
  - L'appli y lit les examens et le laboratoire, et chaque examen affiché porte sa date.
- **Par marché** : en Europe, l'onglet « Modèles IA » ne montre que les essais européens.
  - Les rendements des backtests européens n'y sont pas affichés, pour la même raison que la courbe masquée (survivants, § 42.3).
  - Aux États-Unis, les essais européens n'apparaissent pas. Détail : docs/UX_2026-12.md § 20.

## 45. Résultat de l'essai stop-loss (§ 4.58 ; lot du 07/12/2026 18:34 UTC, run n° 47889587443, PR #91)

### 45.1 Décision : aucune règle de stop retenue
- **Verdict** : « aucune règle de stop retenue : la protection reste la part en actions ».
  - Aucune des 6 règles ne passe S3 (réplication sur les deux moitiés), pour aucun des deux portefeuilles.
  - Les liquidités sont rémunérées au taux FRED DGS3MO, série disponible.
- **Référence** (méthode actuelle sans stop, 2006-2026, PEA) :
  - meilleur ratio de Sharpe : 14,5 %/an, perte maximale −65,3 % (de l'été 2008 à mars 2009) ;
  - « Je limite le risque » à 15 % : 13,2 %/an, perte maximale −43,4 %.
- Chaque moitié est comparée à son propre mélange de même perte. Les rentabilités sont annuelles, nettes de frais.
- **Meilleur ratio de Sharpe** (référence : 16,1 %/an sur 2006-2015, 13,2 %/an sur 2016-2026) :

| Règle | Rentabilité | Perte max | Mélange de même perte | 2006-2015 : stop / mélange | 2016-2026 : stop / mélange | Perte max 2016-2026 : stop / réf. | S1 | S2 | S3 |
|---|---|---|---|---|---|---|---|---|---|
| Titre −20 % | 11,7 % | −39,1 % | 9,3 % (49 % en actions) | 15,9 / 10,2 % | 7,9 / 11,1 % | −28,2 / −38,0 % | oui | oui | non |
| Titre −30 % | 12,1 % | −50,4 % | 11,6 % (68 %) | 15,1 / 12,9 % | 9,5 / 12,8 % | −36,3 / −38,0 % | oui | oui | non |
| Titre 1 σ | 13,2 % | −59,0 % | 13,3 % (85 %) | 15,5 / 14,8 % | 11,2 / 12,9 % | −36,9 / −38,0 % | oui | non | non |
| Titre 1,5 σ | 13,0 % | −62,6 % | 14,0 % (94 %) | 13,9 / 15,6 % | 12,4 / 13,2 % | −38,0 / −38,0 % | non | non | non |
| Portefeuille −15 % | 9,6 % | −41,8 % | 9,9 % (54 %) | 17,2 / 10,9 % | 2,9 / 13,2 % | −41,2 / −38,0 % | oui | non | non |
| Portefeuille −20 % | 14,0 % | −47,0 % | 10,9 % (62 %) | 20,1 / 12,1 % | 8,6 / 13,2 % | −38,0 / −38,0 % | oui | oui | non |

- **« Je limite le risque » à 15 %** (référence : 16,5 %/an sur 2006-2015, 10,2 %/an sur 2016-2026) :

| Règle | Rentabilité | Perte max | Mélange de même perte | 2006-2015 : stop / mélange | 2016-2026 : stop / mélange | Perte max 2016-2026 : stop / réf. | S1 | S2 | S3 |
|---|---|---|---|---|---|---|---|---|---|
| Titre −20 % | 8,8 % | −32,1 % | 10,4 % (70 %) | 12,1 / 12,9 % | 5,9 / 9,5 % | −31,7 / −34,9 % | oui | non | non |
| Titre −30 % | 10,0 % | −37,0 % | 11,7 % (83 %) | 12,5 / 14,5 % | 7,7 / 10,0 % | −33,6 / −34,9 % | oui | non | non |
| Titre 1 σ | 11,2 % | −38,4 % | 12,0 % (87 %) | 14,6 / 15,0 % | 8,1 / 10,2 % | −34,6 / −34,9 % | oui | non | non |
| Titre 1,5 σ | 11,4 % | −43,2 % | 13,2 % (100 %) | 14,1 / 16,5 % | 8,9 / 10,1 % | −34,3 / −34,9 % | non | non | non |
| Portefeuille −15 % | 12,1 % | −36,4 % | 11,5 % (81 %) | 17,9 / 12,9 % | 6,9 / 10,2 % | −36,4 / −34,9 % | oui | oui | non |
| Portefeuille −20 % | 11,5 % | −39,5 % | 12,3 % (90 %) | 16,5 / 15,3 % | 7,0 / 10,2 % | −37,8 / −34,9 % | oui | non | non |

### 45.2 Pourquoi : les stops ont protégé en 2008, puis coûté
- **2006-2015** : plusieurs règles battent leur mélange, et parfois la référence elle-même. Elles le doivent presque entièrement à
  2008, une baisse lente de 17 mois où la chute a continué après la vente.
- **2016-2026** : toutes les règles font moins bien que leur mélange, de 0,8 à 10,2 points par an.
  - Les baisses ont été rapides et suivies de rebonds rapides (fin 2018, 2020).
  - Le stop vendait près du creux, gardait l'argent en liquidités jusqu'à la révision et manquait le rebond.
- **Effet de scie** : sur 2016-2026, les stops sur le portefeuille ont même **aggravé** la perte maximale (Sharpe à −15 % :
  −41,2 % contre −38,0 % ; risque 15 % à −20 % : −37,8 % contre −34,9 %). On vend après une baisse, on rachète plus haut à la
  révision, puis la baisse suivante part de là.
- **Crises**, portefeuille au meilleur ratio de Sharpe (perte pendant la chute de l'indice / rentabilité dans les 12 mois après son
  creux) :

| Crise | Référence | Titre −20 % | Portefeuille −15 % | Mélange de même perte que « Portefeuille −15 % » (54 % en actions) |
|---|---|---|---|---|
| 2008 | −51 % / +117 % | −23 % / +62 % | −25 % / +118 % | −29 % / +55 % |
| 2020 | −33 % / +90 % | −25 % / +25 % | −32 % / +18 % | −18 % / +43 % |
| 2022 | −22 % / −3 % | −16 % / +2 % | −26 % / −3 % | −11 % / +1 % |

  - En 2020, le stop sur le portefeuille a cumulé les deux défauts : presque toute la chute, puis presque pas de rebond.
  - Le rebond de 2008 qu'il a gardé tient au calendrier : il avait racheté à la révision de janvier 2009 et ne s'est pas redéclenché
    avant le creux de mars. Un résultat qui dépend de la date des révisions n'est pas un résultat solide.
- **Lecture** : c'est le cas décrit par Kaminski et Lo (2014). Un stop rapporte quand les baisses se prolongent et coûte quand
  elles se retournent vite. Rien ne permet de savoir à l'avance de quel type sera la prochaine crise.

### 45.3 Constats
- **Ventes par stop** : de 0,8 à 7,5 par an ; part du temps en liquidités de 0,9 % à 18,6 % (le plus : titre −20 %, Sharpe).
- **Compte-titres** (flat tax 31,4 %) : toutes les règles font moins bien que la référence après impôt. Les ventes du stop
  réalisent des plus-values.
  - Sharpe : 10,3 %/an sans stop, de 6,7 à 9,8 % avec.
  - Risque 15 % : 9,3 %/an sans stop, de 6,3 à 8,6 % avec.
- **Écart mensuel avec la référence** : négatif dans les 12 cas, de −6 à −46 points de base par mois. Aucun n'est significatif
  après Holm. Le plus net est titre −20 % sur le risque 15 % : −38 points de base par mois, t = −2,98, p = 0,009, au-dessus du seuil
  de Holm (0,0083).

### 45.4 Seuil appris pour chaque action (question de l'utilisateur)
- **Données** : 20 fenêtres de 6 mois pour l'apprentissage (2006-2015), 21 pour la vérification (2016-2026), soit 6 445 et
  9 176 couples (fenêtre, titre).
  - Seuls les titres avec des cours sont présents. En 2006-2015, il manque à peu près un tiers des membres de l'époque, sortis de la
    cote sans historique disponible (limite du § 4.22).
- **Apprentissage** :
  - le meilleur seuil **commun** est « **aucun stop** » ;
  - le meilleur multiple de la volatilité est **k = 3**, le plus large, qui ne vend presque jamais ;
  - 364 actions ont reçu leur propre seuil, éparpillé sur toute la grille : 61 à 10 %, 59 à 15 %, 48 à 20 %, 48 à 25 %, 49 à 30 %,
    43 à 40 %, 27 à 50 % et 29 sans stop ;
  - **aucun lien avec le risque du titre** (corrélation de rang avec la volatilité : −0,02).
- **En échantillon** (2006-2015), le seuil par action paraît excellent : gain moyen par fenêtre de 6,3 % contre 5,5 % sans stop,
  et 5 % pires fenêtres à −30,7 % contre −44,9 %.
- **Hors échantillon** (2016-2026) :
  - gain moyen de 6,1 % contre 6,8 % sans stop, soit −0,73 point par semestre (t = −2,65 sur 21 dates) ;
  - 5 % pires fenêtres à −35,0 % contre −37,6 %.
- **Lecture écrite à l'avance** : c'est du **sur-apprentissage**.
  - Le seuil par action ne fait pas mieux que le seuil commun (aucun stop), ni que k × volatilité : à k = 3, l'écart avec « aucun
    stop » n'est que de 0,03 point par fenêtre.
  - **Calcul complémentaire**, pas une règle prévue : même avec des liquidités à 0 %, garder 93 % du titre (7 % en liquidités) donne
    la même moyenne des 5 % pires fenêtres (−35,0 %), avec un gain moyen de 6,35 %, au-dessus des 6,1 % du seuil par action.

### 45.5 Ce qui change
- **Rien dans le conseil.** La protection proposée reste la part en actions (poche sans risque, § 4.34), choisie pour que la perte
  maximale rejouée corresponde à la perte acceptée.
- L'idée d'un stop sur l'ensemble du portefeuille, évoquée dans la discussion avant l'essai, **n'est pas confirmée** : elle a
  fonctionné en 2008 et coûté sur 2016-2026.
- Le résultat est affiché dans l'onglet Risque › Modèles IA › Examen approfondi (UX § 26), avec une entrée dans « Nouveautés ».
- Le § 4.59 (seuils par horizon tirés du temps passé sous le prix d'achat) a été écrit **avant** ce résultat ; son résultat est
  au § 46.

## 46. Résultat des seuils par horizon (§ 4.59 ; lot du 07/12/2026 19:06 UTC, run n° 47894968405, PR #92)

### 46.1 Décision : règle non retenue, les seuils servent de repères
- **Verdict** : « règle non retenue : les seuils servent de repères seulement ».
  - B1 ne retient **aucun** horizon. B2 échoue pour les deux portefeuilles.
  - Liquidités au taux FRED DGS3MO.
- Pour chaque horizon, 100 000 achats tirés au hasard. Il en reste de 49 756 à 51 951 à partir de 2016 pour la vérification.

### 46.2 Partie A : le temps passé sous le prix d'achat (2006-2026, toutes classes)

| Horizon | Passe sous le prix d'achat | Séances dessous (médiane / 90e centile) | Finit au-dessus du prix d'achat | Passe sous −10 % | … et finit au-dessus du prix d'achat | Passe sous −20 % | … et finit au-dessus |
|---|---|---|---|---|---|---|---|
| 1 mois (21 séances) | 85 % | 8 / 20 | 57 % | 15 % | 9 % | 3 % | 5 % |
| 3 mois (63) | 91 % | 23 / 60 | 60 % | 33 % | 20 % | 11 % | 9 % |
| 6 mois (126) | 93 % | 40 / 118 | 63 % | 44 % | 30 % | 21 % | 14 % |
| 1 an (252) | 94 % | 68 / 234 | 66 % | 54 % | 42 % | 32 % | 24 % |

- **Rendement moyen à l'horizon** : +1,1 % (1 mois), +3,1 % (3 mois), +6,2 % (6 mois), +12,6 % (1 an).
- **Passer sous le prix d'achat est la règle, pas l'exception.** Plus de 8 achats sur 10 y passent, même sur un mois.
  - Chez ceux qui y passent, la moitié finit tout de même au-dessus à 1 mois, et 64 % à 1 an.
- **Selon le risque** (6 mois) : 27 % des actions calmes passent sous −10 %, contre 53 % des agitées. Sous −20 % : 8 % contre 30 %.
- **Seuil tenu** (niveau sous le prix d'achat qu'un achat sur 10 tient 10 séances d'affilée), sur 2006-2026 :

| Horizon | Action calme | Action moyenne | Action agitée | Toutes |
|---|---|---|---|---|
| 1 mois | −2,9 % | −4,9 % | −7,4 % | −5,0 % |
| 3 mois | −8,2 % | −13,8 % | −20,1 % | −14,2 % |
| 6 mois | −12,7 % | −22,1 % | −31,3 % | −22,5 % |
| 1 an | −20,2 % | −33,6 % | −43,8 % | −33,4 % |

  - **Un achat sur 20** : 1 mois −4,5 / −7,4 / −11,5 % ; 3 mois −11,5 / −18,7 / −28,4 % ; 6 mois −17,7 / −28,8 / −43,8 % ;
    1 an −27,8 / −43,6 / −59,2 % (calme / moyenne / agitée).
  - **Stabilité** (6 mois, appris en 2006-2015 puis mesurés en 2016-2026) : calme −10,7 puis −15,2 % ; moyenne −22,9 puis
    −21,2 % ; agitée −37,9 puis −25,6 %. Les seuils bougent d'une période à l'autre : 2008 pèse sur la première.

### 46.3 Partie B : vendre quand le seuil est tenu
- **B1, achats au hasard à partir de 2016**, seuils appris avant 2016 :

| Horizon | Ventes déclenchées | Gain moyen : règle / garder / mélange | 5 % pires : règle / garder | Écart avec le mélange (t EWC) | Après la vente : action / liquidités |
|---|---|---|---|---|---|
| 1 mois | 10,3 % | 1,23 / 1,24 / 1,20 % | −19,2 / −20,0 % | +0,03 point (t = 1,48 ; p = 0,17) | +0,24 / +0,04 % |
| 3 mois | 9,5 % | 3,25 / 3,52 / 3,52 % | −29,7 / −29,2 % | −0,27 point (t = −1,99) | +4,4 / +0,2 % |
| 6 mois | 8,7 % | 6,37 / 6,87 / 6,87 % | −39,5 / −37,1 % | −0,50 point (t = −1,59) | +10,1 / +0,4 % |
| 1 an | 6,9 % | 13,34 / 13,96 / 13,96 % | −49,4 / −45,9 % | −0,62 point (t = −1,39) | +19,4 / +0,7 % |

  - **1 mois** : seul écart positif, minuscule (+0,03 point par mois) et non significatif après Holm. Il n'est pas positif dans les
    3 classes (moyenne : −0,01 point).
  - **De 3 mois à 1 an**, la règle fait moins bien en moyenne **et** sur les 5 % pires achats. Le mélange est alors l'action gardée
    entière (100 %).
- **Constat, le « pattern » cherché** : après 10 séances d'affilée sous son seuil, une action n'a **pas** continué de baisser en
  moyenne.
  - À 1 mois, elle a fait à peine mieux que les liquidités sur le reste du mois.
  - À 3 mois, 6 mois et 1 an, elle a nettement **rebondi** (colonne « après la vente »). Vendre revenait à encaisser la baisse et à
    manquer la remontée.
  - **Réserves** :
    - 2016-2026 contient le krach de 2020 et son rebond très rapide, qui pèse lourd dans ces moyennes ;
    - les titres sortis de la cote sans historique disponible manquent (environ 13 % des membres sur cette période), ce qui peut
      flatter un peu le rebond.
- **B2, le vrai portefeuille sur 2016-2026** (seuils de 6 mois appris avant 2016 : calme 10,7 %, moyenne 22,9 %, agitée 37,9 %) :
  - meilleur ratio de Sharpe : 11,4 %/an, contre 13,2 % sans règle et 12,9 % pour le mélange de même perte (97 % en actions) ;
    perte maximale −36,9 % contre −38,0 % (S1 : 1,1 point, il en faut 5) ;
  - « Je limite le risque » à 15 % : 8,9 %/an, contre 10,2 % et 10,0 % (96 % en actions) ; perte maximale −33,7 % contre −34,9 % ;
  - 2,4 à 2,5 ventes par an, 2,8 à 2,9 % du temps en liquidités.

### 46.4 Ce qui change
- **Rien dans le conseil.**
- Les seuils tenus sont affichés comme **repères** dans Risque › Modèles IA › Examen approfondi (UX § 26), avec une entrée dans
  « Nouveautés ». Ils disent ce qui est normal pour un horizon et un type d'action, pas quand vendre.
- **Bilan des deux essais (§§ 45 et 46)** :
  - sur ces données, aucune règle de vente sous un seuil ne bat le fait de garder moins d'actions, à aucun horizon de 1 mois à 1 an ;
  - le seul pattern visible après une baisse prolongée va dans le sens du **rebond**.
- **Suite** : un essai dédié aux patterns à court terme (§ 4.60), dont la liste a été fixée avec l'utilisateur avant de regarder les
  données. Son résultat est au § 47.

## 47. Résultat des patterns à court terme après une chute (§ 4.60 ; lot du 07/12/2026 22:03 UTC, run n° 47927184538, PR #95)

### 47.1 Décision : aucun pattern exploitable
- **Verdict** : « aucun pattern exploitable : rien de net avant 2016 ».
- **Données** : 129 592 chutes, dont 50 654 en découverte (fenêtre finie avant 2016) et 78 405 en confirmation (depuis 2016).
  329 ont été écartées par le filtre de qualité.
- **Patterns testables** : 39 sur 54 en découverte. Les chutes « de marché » de 10 et 15 % n'ont que 1 à 21 mois avec événement,
  sous le minimum de 30.
- **Le plus net en découverte** : après une chute d'au moins 10 % en 1 séance propre à l'action, +3,22 points sur 10 séances au-delà
  de β × marché (110 mois, t = 4,11, p = 0,0026).
  - Le seuil de Holm pour 54 essais est 0,05 / 54 = 0,00093 : **aucun candidat**.
- **Constat, ces « presque » après 2016** : ils ont disparu. Même retenus, ils auraient échoué à la confirmation.

| Chute propre à l'action, mesure | 2006-2015 : écart (t) | 2016-2026 : écart (t) |
|---|---|---|
| ≥ 10 % en 1 séance, 10 séances | +3,22 points (4,11) | −0,33 point (−0,93) |
| ≥ 15 % en 1 séance, 5 séances | +3,27 points (4,12) | −0,43 point (−0,66) |
| ≥ 10 % en 1 séance, 21 séances | +2,41 points (3,55) | +0,02 point (0,05) |
| ≥ 10 % en 5 séances, 10 séances | +0,80 point (2,83) | +0,15 point (0,67) |

### 47.2 Reprise moyenne et rebond en y jours (amendement ; depuis la clôture du jour de la chute ; 2006-2026)

| Chute propre à l'action | Chutes | Reprise en 5 séances | En 21 séances (dont marché / propre) | Médiane en 21 séances | Revenue en 21 séances (normal) | Délai médian du retour |
|---|---|---|---|---|---|---|
| ≥ 5 % en 1 séance | 10 987 | +0,34 % | +1,84 % (+1,49 / +0,35) | +1,21 % | 43 % (36 %) | 8 séances |
| ≥ 10 % en 1 séance | 2 420 | +0,32 % | +2,34 % (+0,97 / +1,37) | +1,19 % | 27 % (15 %) | 8 séances |
| ≥ 15 % en 1 séance | 829 | +2,90 % | +4,87 % (+1,57 / +3,30) | +1,54 % | 27 % (8 %) | 6 séances |
| ≥ 5 % en 5 séances | 21 640 | +0,52 % | +1,18 % (+1,03 / +0,15) | +0,90 % | 39 % (36 %) | 9 séances |
| ≥ 10 % en 5 séances | 7 919 | +1,18 % | +2,64 % (+1,95 / +0,69) | +1,83 % | 27 % (15 %) | 10 séances |
| ≥ 15 % en 5 séances | 2 674 | +1,71 % | +3,57 % (+1,88 / +1,69) | +2,30 % | 21 % (7 %) | 10 séances |

- **La moyenne trompe** : la médiane est nettement plus basse quand la chute est forte. Après au moins 15 % en 1 séance, la moyenne
  est de +4,87 % et la médiane de +1,54 % : quelques gros rebonds tirent la moyenne.
- **La plupart ne reviennent pas en un mois** : dès 10 % de chute, plus de 7 actions sur 10 n'ont pas retrouvé leur cours d'avant
  21 séances plus tard. Celles qui y arrivent le font en 6 à 10 séances (médiane).
- **Plus souvent que la chance normale**, mais l'écart s'explique au moins en partie par le risque :
  - après une chute, l'action bouge plus fort dans les deux sens, alors que la chance normale est mesurée à des dates ordinaires ;
  - le test de direction (au-delà du marché, à partir du lendemain, § 47.1) ne trouve rien de fiable.
- **Les rebonds ont rétréci après 2016** :
  - après au moins 15 % en 1 séance, reprise en 21 séances de +7,41 % avant 2016 et de +2,51 % depuis ;
  - retour au cours d'avant dans 42 % des cas avant 2016, contre 13 % depuis.
  - Après au moins 10 % en 1 séance : +2,83 % puis +1,98 %, retour dans 36 % puis 21 % des cas.
- **Le premier jour n'est pas exploitable** : la reprise mesurée depuis la clôture de la chute comprend le lendemain, qu'un achat
  décidé à la clôture ne capte pas (le test du § 47.1 part du lendemain).

### 47.3 Chutes de tout le marché
- **L'action suit le marché.** Après une chute d'au moins 10 % en 1 séance de marché (692 chutes, quelques jours de krach) :
  −0,57 % en 5 séances, puis +3,84 % en 21 séances, dont +4,91 % du marché et −1,07 % propre à l'action.
- **Le S&P 500 après ses propres chutes** (constat ; trop peu d'épisodes pour conclure) :

| Chute du S&P 500 | Épisodes | 5 séances après | 21 séances après | En hausse après 21 séances |
|---|---|---|---|---|
| ≥ 5 % en 1 séance | 7 | +0,51 % | +0,22 % | 57 % |
| ≥ 5 % en 5 séances | 32 | +1,13 % | +0,93 % | 59 % |
| ≥ 5 % en 10 séances | 46 | +0,37 % | +1,36 % | 63 % |
| ≥ 10 % en 5 séances | 7 | +2,73 % | +0,99 % | 57 % |
| ≥ 10 % en 10 séances | 11 | −0,46 % | +2,12 % | 64 % |
| ≥ 15 % en 10 séances | 4 | +3,34 % | +6,04 % | 75 % |

  - Une seule chute d'au moins 10 % en 1 séance : le 16/03/2020, suivie de +16,5 % en 21 séances.

### 47.4 Ce qui change
- **Rien dans le conseil.**
- Le résultat est affiché dans Risque › Modèles IA › Examen approfondi (UX § 27, médiane ajoutée), avec une entrée dans
  « Nouveautés ».
- **Bilan des trois essais (§§ 45, 46, 47)** :
  - sur 2006-2026, ni stop-loss, ni seuil par horizon, ni pattern après une chute ne donne une règle fiable ;
  - après une chute, le comportement moyen est un rebond modeste, surtout porté par le marché, plus faible depuis 2016 et trop
    incertain pour être exploité une fois les frais payés.

## 48. Résultats des trois candidats : hausses, résultats trimestriels, figures de graphique (§§ 4.61 à 4.63 ; lot du 08/12/2026, run n° 47961137758, PR #97)

### 48.1 Décision : aucun pattern exploitable, dans aucune des trois familles
- **Verdict des trois essais** : « aucun pattern exploitable : rien de net avant 2016 ».
- Aucun pattern n'approche le seuil de Holm en découverte. Les p les plus petits sont 0,093 (hausses), 0,066 (résultats) et 0,117
  (figures).
- Avec les 54 patterns du § 4.60, cela fait **132 patterns** testés sur 2006-2026 et **aucun confirmé**.

### 48.2 Après une forte hausse (§ 4.61)
- **Données** : 154 089 hausses, dont 61 230 en découverte et 92 538 en confirmation. 248 ont été écartées par le filtre de
  qualité, et 36 patterns sur 54 étaient testables.
- **Écart au-delà de β × marché** : il est légèrement négatif presque partout, de −0,1 à −0,3 point, avant comme après 2016.
  - C'est un petit repli, dans le sens du « retour à la moyenne » de court terme, mais loin d'être significatif et loin sous les
    0,5 point de frais.
  - Le plus net : une hausse d'au moins 5 % en 5 séances de marché, mesurée sur 10 séances, donne −0,19 point (t = −1,94,
    p = 0,093) puis −0,22 point après 2016.
- **Reprise** (constat, depuis la clôture du jour de la hausse, 2006-2026, hausses propres à l'action) :

| Hausse propre à l'action | Hausses | 5 séances | 21 séances (médiane) | Dont marché / propre | Rendue en 21 séances (normal) |
|---|---|---|---|---|---|
| ≥ 5 % en 1 séance | 12 235 | +0,47 % | +1,31 % (+1,16 %) | +1,24 / +0,07 | 39 % (35 %) |
| ≥ 10 % en 1 séance | 2 640 | +0,06 % | +1,39 % (+0,79 %) | +0,71 / +0,67 | 31 % (20 %) |
| ≥ 15 % en 1 séance | 996 | +0,20 % | +3,71 % (+1,96 %) | +1,76 / +1,94 | 31 % (15 %) |
| ≥ 10 % en 5 séances | 9 808 | −0,05 % | +0,81 % (+0,70 %) | +1,32 / −0,51 | 24 % (19 %) |

  - « Rendue » : le cours est revenu sous son niveau d'avant la hausse.
  - Comme pour les chutes, l'écart avec la chance normale vient au moins en partie du risque plus élevé après un grand mouvement.

### 48.3 Après les résultats trimestriels (§ 4.62)
- **Données** :
  - 53 407 communiqués de résultats (8-K item 2.02) pour 690 titres ; 48 256 retenus, à raison d'un par 20 séances ;
  - **512 titres sans identifiant SEC actuel**, c'est-à-dire des sociétés rachetées ou disparues, qui sont absentes (limite écrite
    au § 4.62) ;
  - 35 % des annonces font réagir le cours d'au moins 5 % au-delà du marché, sur 3 séances.
  - **Réaction moyenne** : +9,1 % et −9,3 % dans les classes de ±5 % ; +14,7 % et −15,0 % dans celles de ±10 %.
  - 12 387 événements au total, une annonce pouvant compter dans deux classes.
- **Découverte** : rien de net. Le plus proche est une dérive de +0,62 point sur 21 séances après une réaction d'au moins +5 %
  (t = 2,09, p = 0,066).
- **Confirmation, 2016-2026, sur 63 séances** :
  - après une réaction d'au moins +5 % : −0,79 point (t = −1,69) ;
  - après une réaction d'au moins +10 % : +0,70 point (t = 0,52) ;
  - après une réaction d'au plus −5 % : −0,87 point (t = −1,21) ;
  - après une réaction d'au plus −10 % : −1,84 point (t = −2,17).
- **Lecture** :
  - pas de dérive après les bonnes nouvelles ;
  - après les mauvaises, un léger retard sur le marché depuis 2016. Mais avant 2016, le sens était inverse (+1,76 et +1,44 point
    sur 63 séances). Un effet qui change de signe d'une période à l'autre n'est pas un pattern.
  - C'est conforme à la lecture écrite d'avance : la dérive après l'annonce n'est plus exploitable sur les grandes valeurs
    américaines.

### 48.4 Figures de graphique (§ 4.63)
- **Données** : 24 891 signaux, dont 9 325 cassures de résistance, 4 376 cassures de support, 5 548 croisements haussiers et
  5 642 croisements baissiers. 27 ont été écartés par le filtre de qualité.
- **Découverte** : rien de net. Le plus proche est le croisement haussier, mesuré sur 21 séances : +0,35 point (t = 1,73,
  p = 0,117).
- **Confirmation, 2016-2026, sur 63 séances** :
  - cassure de résistance : −0,87 point (t = −3,13) ;
  - cassure de support : +0,59 point (t = 0,41) ;
  - croisement haussier : −0,58 point (t = −0,91) ;
  - croisement baissier : −0,26 point (t = −0,52).
  - Dans chaque cas, à peu près une action sur deux fait mieux que β × marché (46 à 53 %).
- **Constat, une piste seulement** :
  - depuis 2016, une cassure du plus haut de l'année est suivie d'un léger **retard** sur le marché : −0,47 point sur 21 séances
    (t = −4,29) et −0,87 point sur 63 séances. C'est l'inverse de ce qu'enseigne l'analyse technique ;
  - avant 2016, l'écart était positif et non significatif (+0,51 et +0,27 point).
  - Comme il n'apparaît qu'en confirmation, ce n'est pas un pattern au sens du protocole (§ 4.12, règle 7). L'éprouver
    demanderait un protocole séparé sur des données nouvelles (autre marché, années à venir).

### 48.5 Ce qui change
- **Rien dans le conseil.**
- Les trois résultats sont affichés dans Risque › Modèles IA › Examen approfondi (UX § 28), avec une entrée dans « Nouveautés ».
- **Bilan des §§ 45 à 48** : sur 2006-2026 et les grandes valeurs américaines, aucune règle de vente (stop-loss, seuil par
  horizon) et aucun des 132 patterns testés ne donne un avantage fiable une fois les frais payés.
  - Ce qui se prévoit, c'est le **risque** (§ 4.9), pas la direction des cours. La méthode garde donc son principe : choisir la
    part en actions et la diversification, pas le moment d'acheter ou de vendre.

## 49. Résultat : base + 10 % de poche risquée, rejoué depuis 2006 (§ 4.66 ; lot du 08/12/2026, PR #100)

- **Base A** (« Je limite le risque » à 15 %, hybride, révision tous les 6 mois, frais réels) :
  - 12,1 %/an, volatilité réalisée 26,7 %, perte maximale −48,4 %, ratio de Sharpe 0,39 ;
  - pertes dans les crises : −41 % (2008), −30 % (2020), −32 % (2022).
  - La volatilité réalisée sur toute la période dépasse nettement la limite. C'est déjà connu (essai de la marge du 04/12/2026 :
    27,0 %) : les crises la font bondir, alors que la limite est tenue la plupart des semestres. Ce n'est pas un effet de la poche
    risquée.

| Poche risquée (10 %) | Seule : rendement / volatilité / perte max | Corrélation avec la base | B : rendement / volatilité / perte max / Sharpe | Part du risque (B) | C (risque constant) : rendement / volatilité / perte max | Part en actions de la base (C) |
|---|---|---|---|---|---|---|
| Nasdaq-100 (QQQ) | 15,9 % / 22 % / −53 % | 0,51 | 12,6 % / 25,2 % / −48,2 % / 0,43 | 5 % | identique à B | 100 % |
| Petites capitalisations (IWM) | 8,8 % / 24 % / −59 % | 0,49 | 11,9 % / 25,4 % / −48,1 % / 0,40 | 5 % | 11,9 % / 25,3 % / −48,1 % | 100 % |
| 10 actions les plus volatiles | 11,8 % / 43 % / −79 % | 0,61 | 12,5 % / 26,9 % / −51,1 % / 0,40 | 11 % | 12,2 % / 26,2 % / −50,0 % | 97 % en moyenne |

- **Crises**, perte de B puis de C :
  - 10 volatiles : 2008 −44 / −43 %, 2020 −32 / −30 %, 2022 −30 / −28 % ;
  - Nasdaq-100 : −42, −30, −32 % (B et C identiques).
- **Lecture** :
  1. Une poche de 10 % change peu l'ensemble : elle prend de 5 à 12 % du risque, et la perte maximale varie de +0,3 à −2,7 points.
  2. Le Nasdaq-100 et les petites capitalisations ont un risque proche de celui de la base, et ne lui sont liés qu'à moitié
     (corrélation 0,5). Ils ont même **baissé** la volatilité réalisée (−1,3 à −1,5 point) : c'est l'effet de la diversification.
     Le risque constant n'a alors rien eu à corriger.
  3. Les 10 actions les plus volatiles sont vraiment risquées : −79 % au pire seules, soit environ −8 % du total à 10 %. Sans
     ajustement, elles ont aggravé la perte maximale de 2,7 points. Avec le risque constant, la base est passée à 97 % d'actions en
     moyenne et la volatilité réalisée est restée sous celle de la base (−0,5 point).
  4. **Le risque constant a tenu** : dans les trois cas, la volatilité réalisée de C est inférieure ou égale à celle de A.
- **Ce qui change** : rien. La poche risquée et le risque constant (§ 4.65) restent tels quels dans l'appli.

## 50. Résultat : apports vers la cible figée ou vers une cible recalculée (§ 4.70 ; lot du 10/12/2026, run n° 48577132758)

| 200 € tous les 2 mois, 2006-2026 | Rendement (pondéré par le temps) | Volatilité réalisée | Perte maximale | Sharpe | Valeur finale (24 800 € versés) | Ordres par an | Frais (20 ans) |
|---|---|---|---|---|---|---|---|
| A : cible de la révision, 1 €/ordre | 12,6 %/an | 28,2 % | −44,6 % | 0,39 | 111 267 € | 71 | 3 218 € |
| B : cible recalculée, 1 €/ordre | 11,8 %/an | 26,6 % | −43,8 % | 0,38 | 106 420 € | 77 | 3 242 € |
| A sans frais d'ordre | 13,8 %/an | 28,0 % | −43,3 % | 0,43 | 118 072 € | | |
| B sans frais d'ordre | 13,3 %/an | 26,6 % | −42,1 % | 0,44 | 114 175 € | | |

- **Par moitié**, avec 1 € par ordre, B fait **−1,6 point par an** sur 2006-2015 (13,6 % contre 15,2 %) et **autant** que A sur
  2016-2026 (10,3 %).
- **Règle de décision** (§ 4.70) : la règle du rendement échoue sur 2006-2026 (−0,8 point, tolérance −0,5) et sur 2006-2015. La
  volatilité et la perte maximale passent : B est même un peu moins volatil (−1,6 point) et perd un peu moins (+0,7 point).
- **Décision : la cible figée est gardée pour les apports.** La carte « J'ajoute de l'argent » le lit dans ce résultat et l'écrit :
  « Cible de la révision… (essai du labo : la cible recalculée n'a pas fait mieux) ». Rien à changer dans l'appli.
- **Constat sur les frais** : avec 1 € par ordre, environ 71 ordres par an coûtent 3 200 € en 20 ans, soit 13 % des sommes versées.
  Chaque apport de 200 € est réparti sur une dizaine de lignes. Répartir chaque apport sur moins de lignes réduirait ces frais. C'est
  une piste d'essai, non testée ici.
- **Rappel** : la volatilité réalisée de la méthode dépasse sa limite de 15 % sur 2006-2026 (26,7 % pour la base seule, § 49). Elle
  est la même pour A et B, et ne change donc pas la comparaison.

## 51. Résultat : combien de lignes ? 6, 8, 10 ou 12 (§ 4.72 ; lot du 10/12/2026 21:07 UTC, run n° 48644703911, PR #121)

| 200 € tous les 2 mois, 1 €/ordre, 2006-2026 | Rendement (pondéré par le temps) | Volatilité réalisée | Perte maximale | Sharpe | Valeur finale (24 800 € versés) | Lignes tenues (moyenne) | Ordres par an | Frais par an |
|---|---|---|---|---|---|---|---|---|
| 6 lignes au plus | 12,1 %/an | 28,4 % | −40,8 % | 0,37 | 83 581 € | 6,0 | 41 | 135 € |
| 8 lignes au plus | 12,3 %/an | 28,0 % | −42,5 % | 0,38 | 94 485 € | 8,0 | 52 | 138 € |
| 10 lignes au plus | 11,3 %/an | 28,5 % | −46,6 % | 0,34 | 93 026 € | 9,7 | 63 | 143 € |
| **12 lignes au plus (en service)** | **12,8 %/an** | **28,2 %** | **−44,6 %** | **0,39** | **114 548 €** | 11,1 | 71 | 159 € |

| Par moitié | Rendement 2006-2015 | Rendement 2016-2026 | Perte maximale 2016-2026 |
|---|---|---|---|
| 6 lignes | 17,2 %/an | 7,5 %/an | −40,0 % |
| 8 lignes | 16,4 %/an | 8,6 %/an | −30,7 % |
| 10 lignes | 13,9 %/an | 9,0 %/an | −32,4 % |
| 12 lignes | 15,2 %/an | 10,6 %/an | −31,2 % |

- **Règle de décision** (§ 4.72) : **aucun nombre plus petit ne passe**.
  - 6 lignes échoue sur le rendement (2006-2026 : −0,65 point ; 2016-2026 : −3,1 points) et sur la perte maximale de 2016-2026
    (−8,8 points).
  - 8 lignes passe partout sauf sur le rendement de 2016-2026 (−2,0 points).
  - 10 lignes échoue sur le rendement des trois périodes et sur la perte maximale de 2006-2026 et de 2006-2015 (−2,1 points,
    tolérance −2 : la même chute, dans la première moitié).
- **Décision : 12 lignes au plus restent le réglage par défaut.** Rien ne change dans l'appli. Le réglage « Nombre de lignes
  maximum » de Paramètres reste libre.
- **Moins de lignes économise peu.** Les frais comptent 1 € par ordre et 0,1 % d'écart de prix sur chaque montant échangé.
  - De 12 à 6 lignes, il y a 30 ordres de moins par an, soit 616 € d'ordres en moins sur 20 ans. Mais l'écart de prix coûte 118 € de
    plus : un portefeuille plus concentré bouge davantage à chaque révision. Le gain net est de 498 € en 20 ans, environ 24 € par an.
  - En face, la valeur finale perd 30 967 € avec 6 lignes et 20 063 € avec 8 lignes.
  - L'écart de valeur finale est bien plus grand que l'écart de rendement annuel, parce que l'essentiel de l'argent versé est investi
    sur 2016-2026. C'est la moitié où les portefeuilles à moins de lignes font nettement moins bien (−1,6 à −3,1 points par an).
- **Correction du § 50** : les 3 200 € de frais en 20 ans ne sont pas tous des frais d'ordre. Avec 12 lignes, dans ce passage, les
  ordres coûtent 1 461 € et l'écart de prix 1 804 €.
- **L'ordre n'est pas régulier** : 10 lignes fait moins bien que 8. Les écarts dépendent sans doute en partie des quelques titres
  retenus à chaque révision, donc du hasard. La règle protège contre ce hasard : elle exige que la variante tienne sur 20 ans **et** sur
  chaque moitié.
- **Reproduction** : la référence à 12 lignes donne ici 12,8 %/an et 114 548 €. Le § 50 donnait 12,6 %/an et 111 267 € pour la même
  méthode, le même jour.
  - Le modèle a une graine fixe (`random_state=42`). L'écart vient donc probablement des cours, téléchargés à 6 h d'écart : dernier
    jour en cours de séance, cours ajustés des dividendes.
  - Un écart d'environ 0,2 point peut donc venir du seul passage. C'est à garder en tête pour les résultats serrés, comme 8 lignes
    (−0,4 point sur 20 ans).
- **Sans apports**, pour information (10 000 € placés en une fois, révision tous les 6 mois) :

  | | Rendement | Volatilité | Ordres par an | Frais par an |
  |---|---|---|---|---|
  | 6 lignes | 12,3 %/an | 27,3 % | 21 | 160 € |
  | 8 lignes | 13,1 %/an | 27,0 % | 25 | 154 € |
  | 10 lignes | 12,1 %/an | 27,3 % | 30 | 131 € |
  | 12 lignes | 13,6 %/an | 27,0 % | 34 | 151 € |

  Le classement est le même : 12 lignes fait le mieux. Moins de lignes ne réduit pas les frais : 6 lignes coûte même plus que 12,
  car l'écart de prix pèse plus que les ordres économisés.
- **Limites** :
  - l'essai suppose des fractions d'action, ce que permet le compte-titres de Trade Republic. Dans un PEA, avec des actions entières
    seulement (UX § 42) et 200 € par apport, beaucoup de lignes ne peuvent pas être achetées à chaque apport. Ce cas n'est pas mesuré
    ici ;
  - la piste du § 50 reste ouverte : garder 12 lignes, mais n'acheter que les 2 ou 3 lignes les plus en retard à chaque apport. Elle
    réduirait les ordres sans réduire la diversification. Elle n'est pas testée.

## 52. Résultat : apports sur 2 ou 3 lignes, et PEA en actions entières (§ 4.73 ; lot du 10/12/2026 22:05 UTC, run n° 48656462913, PR #123)

### 52.1 États-Unis (compte-titres, fractions)

| 200 € tous les 2 mois, 1 €/ordre, 2006-2026 | Rendement | Volatilité | Perte maximale | Sharpe | Valeur finale (24 800 € versés) | Ordres par an | Frais par an | Écart moyen à la cible |
|---|---|---|---|---|---|---|---|---|
| Toutes les lignes en retard (en service) | 12,6 %/an | 28,2 % | −44,6 % | 0,39 | 111 267 € | 71 | 157 € | 5,3 % |
| **2 lignes par apport** | **13,4 %/an** | 28,3 % | −44,4 % | 0,41 | 114 636 € | **47** | **136 €** | 5,5 % |
| 3 lignes par apport | 13,0 %/an | 28,2 % | −44,7 % | 0,40 | 113 194 € | 52 | 140 € | 5,7 % |

- **Par moitié**, rendement : référence 15,2 % puis 10,3 % ; 2 lignes 16,9 % puis 10,3 % ; 3 lignes 16,0 % puis 10,3 %. La volatilité
  et la perte maximale ne bougent pas de plus de 0,2 point sur aucune période.
- **Règle de décision** : 2 lignes passe toutes les règles, sur 2006-2026 et sur chaque moitié. **2 lignes par apport est retenu** pour
  « J'ajoute de l'argent » sur le compte-titres.
- **Lecture** :
  - 24 ordres de moins par an, et 21 € de frais en moins par an ;
  - le gain de rendement vient entièrement de 2006-2015 (+1,7 point par an), rien sur 2016-2026. Acheter les lignes les plus en
    retard revient à acheter celles qui ont fait le moins bien depuis la révision. Un gain sur une seule moitié peut tenir en partie
    au hasard : ce n'est pas une promesse, la règle demandait seulement de ne pas faire pire ;
  - le portefeuille s'écarte à peine plus de sa cible entre deux révisions (5,5 % mal placé en moyenne, contre 5,3 %).

### 52.2 Europe (PEA, titres de la zone euro, survivants seulement)

| 200 € tous les 2 mois, 1 €/ordre, 2011-2026 | Rendement | Volatilité | Perte maximale | Sharpe | Valeur finale (18 200 € versés) | Ordres par an | Frais par an | Écart moyen à la cible | Espèces (moyenne) |
|---|---|---|---|---|---|---|---|---|---|
| F : fractions (référence théorique) | 22,4 %/an | 21,3 % | −38,7 % | 0,96 | 213 658 € | 79 | 144 € | 5,0 % | 0 % |
| E : actions entières (en service) | 22,4 %/an | 21,3 % | −38,8 % | 0,96 | 198 606 € | 64 | 126 € | 9,1 % | 2,1 % |
| **E2 : actions entières, 2 lignes** | **22,8 %/an** | 21,2 % | −38,7 % | 0,98 | 199 292 € | **41** | **102 €** | 10,5 % | 3,9 % |
| E3 : actions entières, 3 lignes | 22,7 %/an | 21,2 % | −38,8 % | 0,98 | 198 589 € | 47 | 108 € | 9,8 % | 3,2 % |

- **Attention aux niveaux** : 22 % par an, c'est le biais du survivant. On ne garde que les titres d'aujourd'hui, donc les gagnants
  connus après coup (§ 4.40). Seules les comparaisons entre variantes comptent ici, pas les niveaux.
- **Par moitié**, rendement (2011-2018 puis 2019-2026) :
  - F : 9,0 % puis 37,3 % ;
  - E : 9,6 % puis 36,6 % ;
  - E2 : 10,1 % puis 36,7 % ;
  - E3 : 10,1 % puis 36,6 %.
- **Règle de décision** : E2 n'est pas pire que E sur aucune période. **2 lignes par apport est retenu aussi pour le PEA.**
- **Coût des actions entières** (E contre F), pour information :
  - aucun coût sur le rendement annuel pondéré par le temps (22,4 % dans les deux cas), ni sur la volatilité ou la perte maximale ;
  - 2 % du portefeuille reste en espèces en moyenne, et l'écart à la cible a presque doublé (9,1 % contre 5,0 %) : les actions
    chères ne s'achètent pas avec 200 € ;
  - la valeur finale est 7 % plus basse (198 606 € contre 213 658 €) : sur 2019-2026, quand l'essentiel de l'argent est placé, E fait
    0,8 point de moins par an. Sur 2011-2018, il fait 0,7 point de mieux. Ces écarts de sens opposé tiennent surtout au hasard des
    titres qu'on peut ou non acheter.

### 52.3 Suite et correction

- **Appli** : les deux règles retenues touchent « J'ajoute de l'argent », dans Portefeuille. On demande d'abord l'accord de
  l'utilisateur.
- **Correction du § 51 (reproduction)** :
  - la référence de cet essai (12,6 %/an, 111 267 €) est **identique** à celle du § 50, mesurée 7 h plus tôt ;
  - les cours téléchargés à des heures différentes n'expliquent donc pas l'écart avec la référence à 12 lignes du § 51 (12,8 %/an,
    114 548 €), contrairement à ce que disait le § 51 ;
  - le code des deux chemins est le même (`frontiere_lambdas` avec `n_max=12` ou par défaut). La cause n'est pas trouvée : sans doute
    un calcul non reproductible d'un passage à l'autre ;
  - les décisions restent valables : chaque règle compare des variantes calculées dans **le même passage**, avec la même IA et les
    mêmes données. Un écart d'environ 0,2 point entre deux passages reste possible ; à vérifier lors d'un prochain lot.

## 53. Résultat du contrôle de reproduction (§ 4.74 ; lot du 11/12/2026 10:31 UTC, run n° 48763933346)

- **Dans un même passage, tout est identique** : A, A bis et le chemin `n_max_lignes=(12,)` donnent les mêmes répartitions aux 258
  dates, le même ordre de l'IA (98 753 lignes, écart 0) et les mêmes apports (12,5 %/an, 112 907 €, 71 ordres par an).
- **Lecture** (règle écrite avant) : le labo est reproductible dans un passage, et le chemin `n_max_lignes` ne change rien. L'essai
  du § 51 reste donc valable tel quel.
- **D'un passage à l'autre, le résultat bouge** : la même méthode a donné 12,6 %/an (§§ 50 et 52, le 10/12), 12,8 %/an (§ 51, le
  10/12 au soir) et 12,5 %/an (ici, le 11/12).
  - Le 11/12, les cours ont un jour de plus : l'IA est réentraînée sur des données un peu différentes, ce qui suffit à changer
    quelques choix de titres sur 20 ans.
  - L'écart du § 51 n'est pas expliqué. Le passage peut avoir reçu des cours légèrement différents, par exemple un dividende
    corrigé entre-temps chez Yahoo.
  - **Conséquence pour la méthode** : environ ±0,2 point par an d'un passage à l'autre. Les règles de décision ne comparent que des
    variantes d'un même passage ; aucune décision prise n'est remise en cause. Ne jamais comparer deux nombres de passages différents.

## 54. Résultat : regrouper les apports dans le PEA (§ 4.75 ; même lot, run n° 48763933346)

| PEA, actions entières, 2 lignes par apport, 2011-2026 | Rendement | Volatilité | Perte maximale | Sharpe | Valeur finale (versé) | Ordres par an | Frais par an | Espèces (moyenne) |
|---|---|---|---|---|---|---|---|---|
| G2 : 200 € tous les 2 mois (en service) | 22,8 %/an | 21,2 % | −38,7 % | 0,98 | 199 292 € (18 200 €) | 41 | 102 € | 3,9 % |
| G4 : 400 € tous les 4 mois | 23,3 %/an | 21,4 % | −38,7 % | 0,99 | 201 634 € (18 400 €) | 38 | 100 € | 3,6 % |
| **G6 : 600 € tous les 6 mois, aux révisions** | **23,9 %/an** | 21,1 % | −38,7 % | 1,03 | 226 092 € (18 600 €) | **37** | 107 € | 3,1 % |

- **Rappel** : niveaux gonflés par le biais du survivant (§ 52.2) ; seules les comparaisons comptent. G2 reproduit exactement E2 du
  § 52.
- **Par moitié** (2011-2018 puis 2019-2026) : G2 10,1 % puis 36,7 % ; G4 11,3 % puis 36,2 % ; G6 11,9 % puis 36,9 %.
- **Règle de décision** :
  - G4 échoue : sa volatilité de 2011-2018 dépasse celle de G2 de 0,54 point (tolérance 0,5) ;
  - G6 passe toutes les règles ; **G6 est retenu**.
- **Lecture** :
  - G6 verse tout aux révisions : l'apport suit alors la remise à la cible, sans la règle des 2 lignes. C'est plus simple, avec 2 fois
    par an au lieu de 6 ;
  - le gain sur les ordres est faible (37 par an contre 41), car les révisions en passent l'essentiel ;
  - l'écart de valeur finale (+27 000 €) dépasse de loin l'écart de rendement. Il tient pour beaucoup au chemin pris par quelques
    titres très gagnants de l'univers des survivants. Ce n'est pas une promesse : la règle demandait seulement de ne pas faire pire.
- **Appli** : la règle prévoit une phrase de conseil dans « J'ajoute de l'argent » (onglet Europe). On demande d'abord l'accord de
  l'utilisateur.

## 55. Résultat : rendement attendu sans la part historique (§ 4.79 ; lot du 11/12/2026 19:27 UTC, run n° 48858364916, PR #132)

| États-Unis, 2006-2026 (20,5 ans), source hybride, révision 6 mois, frais | Rendement net | Volatilité | Perte maximale | Ordres par an | Erreur de suivi | Corrélation avec l'indice |
|---|---|---|---|---|---|---|
| `sharpe_max`, **H10** (en service) | **14,6 %/an** | 34,3 % | −65,3 % | 38 | 27,5 % | 0,60 |
| `sharpe_max`, H0 (CAPM seul) | 8,4 %/an | 28,5 % | −72,8 % | 36 | 15,1 % | 0,87 |
| `risque_15`, **H10** (en service) | **13,3 %/an** | 27,0 % | −43,4 % | 34 | 23,3 % | 0,54 |
| `risque_15`, H0 (CAPM seul) | 10,4 %/an | 23,6 % | −55,3 % | 34 | 18,6 % | 0,64 |

- **Règle de décision** : H0 passe la volatilité (R1) dans les deux portefeuilles, mais échoue sur la perte maximale (R2 : −7,5 et
  −11,9 points, tolérance −2) et sur la rentabilité (R3 : −6,1 et −2,9 points, tolérance −0,5). **La part historique est gardée** ;
  rien ne change.
- **Constat prévu par le protocole** : écart-type entre titres de la part CAPM du rendement attendu **1,6 point**, de la part
  historique **1,6 point**. Les deux pèsent autant, comme l'estimait la revue (§ F2).
- **Lecture** :
  - sans la part historique, le conseil se rapproche bien de l'indice (corrélation 0,87 au lieu de 0,60, erreur de suivi divisée
    par près de 2), comme la théorie le prévoit ;
  - mais il fait nettement moins bien. La part historique fonctionne ici comme un **pari de tendance sur 3 ans**, et ce pari a payé
    sur 2006-2026 ;
  - ce n'est **pas une preuve** que ce pari paiera : un seul chemin historique, et le biais du survivant le flatte (il manque au
    laboratoire des faillis, que la tendance passée aurait pu faire retenir avant leur chute, § 19.1). La règle ne demandait pas de
    preuve pour garder ce qui est en service, seulement de ne pas retirer ce qui coûte.

## 56. Résultat : la méthode contre un ETF S&P 500 (§ 4.80 ; même lot, run n° 48858364916)

| 2006-2026 (20,5 ans), 5 000 € au départ, source « Historique 3 ans », révision 6 mois | Rendement net | Après tout impôt | Volatilité | Perte maximale | Ordres par an |
|---|---|---|---|---|---|
| **A** — portefeuille conseillé `sharpe_max`, compte-titres | 7,5 %/an | **7,2 %/an** | 22,5 % | −59,4 % | 36 |
| **A** — portefeuille conseillé `risque_15`, compte-titres | 7,6 %/an | 7,3 %/an | 17,7 % | −54,3 % | 34 |
| **B** — ETF S&P 500 dans un PEA | 10,6 %/an | **9,7 %/an** | 19,3 % | −55,5 % | 1 ordre en 20 ans |
| **C** — ETF S&P 500 sur un compte-titres | 10,6 %/an | 8,9 %/an | 19,3 % | −55,5 % | 1 ordre en 20 ans |

- « Rendement net » : après frais, et pour A après l'impôt payé en route (plus-values des révisions et dividendes) ; « après tout
  impôt » : tout vendu à la fin.
- **Règle d'affichage** (`sharpe_max`) : A − B = **−2,5 points par an**, sous le seuil de +0,6 point. Verdict : **« l'ETF a fait au
  moins aussi bien »**. La carte « Et un simple ETF ? » s'ouvre et le dit en tête (UX § 49).
- **Lecture** :
  - l'écart tient d'abord à l'impôt : sur le compte-titres, chaque révision réalise des plus-values (impôt payé en route : 4,9 % du
    capital de départ par an pour `sharpe_max`), et 33,6 % de chaque dividende part en retenue et prélèvements sociaux. L'ETF, lui,
    ne paie rien avant la sortie ;
  - même à impôt égal (C, ETF sur un compte-titres), l'ETF fait mieux que A, de 1,7 point par an ;
  - le biais du survivant flatte A : l'écart réel est probablement **plus grand** ;
  - avec la source « IA + HAR » au lieu de l'historique, le § 41 donnait 10,5 %/an après la flat tax pour `sharpe_max`, mais sans
    l'impôt des dividendes, qui retire encore environ 0,3 point (écart entre le § 41 et A ci-dessus, mêmes réglages avec la source
    historique) : on retrouverait à peu près le niveau de B. Ce n'est pas le protocole
    (qui suit le réglage par défaut de l'appli) et ce n'est pas un test.
- **Ce que cela change** : rien dans le calcul du conseil ; l'appli dit, en tête de la carte, qu'un ETF S&P 500 dans un PEA a fait au
  moins aussi bien, plus simplement. La question de fond (garder un conseil titre par titre sur un compte-titres) revient à
  l'utilisateur.
- **Note du propriétaire (12/12/2026)** : l'ETF dans un PEA allège la fiscalité par rapport aux actions seules. Décomposition des
  2,5 points : 0,8 point vient de l'enveloppe PEA (B contre C) ; 1,7 point se perd déjà sur un même compte-titres (C contre A), par
  l'impôt payé à chaque révision, l'impôt sur les dividendes et la méthode elle-même, que ces chiffres ne séparent pas. Piste gardée
  en mémoire (ETAT_ACTUEL § 3 bis).

## 57. Résultat : bêtas de Blume et covariance à corrélation constante (§ 4.81 ; lot du 11/12/2026 20:10 UTC, run n° 48865949139, PR #132)

| États-Unis, 2006-2026 (20,5 ans), source hybride, révision 6 mois, frais | Rendement net | Volatilité | Perte maximale | Ordres par an |
|---|---|---|---|---|
| `sharpe_max`, **S** (en service) | 14,6 %/an | 34,3 % | −65,3 % | 38 |
| `sharpe_max`, B (bêtas de Blume) | 12,1 %/an | 33,6 % | −64,1 % | 37 |
| `sharpe_max`, C (corrélation constante) | 12,5 %/an | 35,2 % | −71,3 % | 39 |
| `risque_15`, **S** (en service) | 13,5 %/an | 27,0 % | −43,4 % | 34 |
| `risque_15`, B | 13,5 %/an | 26,8 % | −42,1 % | 34 |
| `risque_15`, C | 13,2 %/an | 26,3 % | −44,0 % | 35 |

- **Précision du bêta** (158 599 couples titre × date, 258 dates de rééquilibrage du backtest) : erreur quadratique moyenne face au
  bêta réalisé sur les 126 séances suivantes **0,209** pour le bêta brut, **0,219** pour Blume. Blume fait **4,4 % moins bien** :
  condition 1 non remplie.
- **Précision du risque** : écart moyen entre volatilité prévue et réalisée du portefeuille, `sharpe_max` 12,0 points (S) contre
  12,3 (C) ; `risque_15` 8,7 contre 8,8. La corrélation constante ne prévoit pas mieux : condition 1 non remplie.
- **Décision** (règle du § 4.81) : **rien ne change** ; bêtas bruts et cible identité gardés.
- **Lecture** :
  - sur des bêtas estimés sur 3 ans de cours quotidiens, le retour vers 1 de Blume (calibré sur des bêtas mensuels des années 1930-60)
    corrige trop ; un rétrécissement pondéré par la précision (Vasicek) serait le seul candidat restant, et le protocole ne le prévoyait
    que si B échouait **de peu** : ce n'est pas le cas ;
  - les deux variantes coûtent de toute façon 2,0 à 2,5 points par an au portefeuille `sharpe_max` : la condition 2 aurait aussi
    échoué ;
  - les rentabilités de S reproduisent celles du § 55 à 0,2 point près (bruit mesuré au § 53).

## 58. Résultat : verdicts relancés avec l'inférence EWC (§ 4.82 ; lots du 11/12/2026, runs n° 48884938489 et 48889393491, PR #132)

Relance demandée par le § 4.82 : chaque examen touché par le changement d'écart-type, avec les mêmes données et le même code
qu'avant, sauf l'inférence. « Avant » : lot du 11/12/2026 20:52 UTC (run n° 48873322477) pour le jeu mensuel, et le dernier résultat
consigné pour les autres. Le run n° 48886292199 (même code, quelques minutes plus tard) redonne les mêmes verdicts.

### 58.1 Jeu mensuel (ce qui décide de la publication)

| Examen | Avant (t ; seuil ; n effectif) | Après (t ; seuil ; n effectif) | Verdict |
|---|---|---|---|
| IA de risque à 6 mois, États-Unis | 7,34 ; 2,97 ; — | **10,35 ; 3,26** ; 19 | probant, **inchangé** : la volatilité prévue reste publiée |
| IA de risque à 1 an, États-Unis | 3,76 ; 3,14 | 5,72 ; 3,86 ; **7** | **probant → non probant** |
| IA de risque à 6 mois, Europe | 4,77 ; 2,44 | 5,82 ; 2,69 | probant, inchangé |
| IA de risque à 1 an, Europe | 2,15 ; 2,29 | 3,71 ; 2,78 ; **5** | non probant, inchangé (désormais faute de recul) |
| L'IA bat HAR sur l'ordre, États-Unis | 6,76 ; 2,72 ; 36,5 | 5,64 ; 2,88 ; 19 | l'IA reste, inchangé |
| L'IA bat HAR sur l'ordre, Europe | 3,98 ; 2,87 ; 19,3 | 5,87 ; 3,25 ; 10 | l'IA reste, inchangé |
| Hybride contre HAR en niveau (Diebold-Mariano), États-Unis | t = +2,31 | t = +1,79 | publié, inchangé |
| Hybride contre HAR en niveau, Europe | t = −1,65 | t = −1,20 | publié, inchangé |
| MCS et StepM (§ 4.57), HAR-X à 1 mois (§ 4.18), audit des biais (§ 4.21) | — | — | inchangés : ils utilisaient déjà le bootstrap par blocs ou EWC |

- **Le seul verdict qui bascule** : le risque à **1 an** aux États-Unis. Le t monte, mais le nombre effectif de périodes tombe à 7 :
  des prévisions à 1 an faites chaque semaine sur 2008-2026 ne donnent qu'environ 7 années indépendantes, et la règle en exige 8
  (`MIN_PERIODES_SIGNAL`). C'est l'ancienne règle N/h qui comptait trop large. **Effet sur l'appli : aucun** ; la volatilité publiée
  et le portefeuille n'utilisent que l'horizon 6 mois. La liste du laboratoire affiche « non probant » pour 1 an.
- **Les t montent souvent** : EWC estime directement la variance de la moyenne au lieu de diviser par un nombre de périodes ;
  quand les prévisions se chevauchent sans vagues fortes, il est moins sévère (§ 4.82, simulation). En échange, le **seuil** monte, car
  il a moins de degrés de liberté. Les deux effets se compensent ici sans changer de décision.
- Les chiffres « avant » et « après » des examens de l'hybride diffèrent un peu en QLIKE (0,422 et 0,417 pour l'hybride américain) :
  les cours reçus entre deux lots changent un peu (bruit d'un passage à l'autre, § 53), sans rapport avec l'inférence.

### 58.2 Autres examens touchés

| Examen | Dernier résultat consigné | Après | Verdict |
|---|---|---|---|
| Sensibilité aux 4 réglages de l'IA | gain positif partout | gain positif partout, t de 5,8 à 9,9 | réussi, inchangé |
| IA appliquée telle quelle au S&P MidCap 400 | même résultat | gain d'IC +0,015, t = 5,33 | même résultat, inchangé |
| XGBoost sur le niveau (§ 8) | non candidate, t = −0,24 | non candidate, t = −0,90 | inchangé |
| HAR remis à l'échelle (§ 9) | non candidat, t = −0,19 | non candidat, t = −1,08 | inchangé |
| IA plus informée (§ 20.2) | non adoptée (règle 2), t = 5,1 | non adoptée, t = −0,06 (gain d'IC nul) | inchangé ; le gain du § 20.2 a disparu, ce que l'inférence n'explique pas (données et modèle ont changé depuis le 24/11) |
| IA + climat de marché (§ 21.2) | non adoptée, t = 2,37 | non adoptée, t = 1,36 | inchangé |
| Faisceau de signaux, États-Unis | aucun signal différent du hasard | 0 sur 5 (21 périodes indépendantes au lieu d'environ 40) | inchangé |
| Faisceau, Europe | aucun signal différent du hasard | 0 sur 3 | inchangé |
| IA contre EWMA, GARCH et HAR (§ 4.8, § 6.1) | « bascule sur HAR » | **« bascule sur GARCH »** | voir 58.3 |

### 58.3 Références : la meilleure en niveau est désormais GARCH (sans lien avec l'inférence)

| Méthode | QLIKE (§ 6.1, survivants seulement) | QLIKE (11/12/2026, avec les anciens membres) |
|---|---|---|
| GARCH(1,1) | 0,374 | **0,383** |
| HAR | **0,332** | 0,396 |
| Volatilité 3 mois | 0,449 | 0,451 |
| IA | 0,425 | 0,457 |
| EWMA | 0,493 | 0,504 |

- La règle 1 du § 4.8 (« l'IA reste si elle bat la meilleure référence, sinon l'appli bascule sur cette référence ») choisit la
  meilleure référence **sur la moyenne**, sans test entre références. Depuis l'ajout des anciens membres (§ 19), GARCH a une perte
  moyenne un peu plus basse que HAR. Le choix de la référence ne dépend pas de l'écart-type : **ce changement n'est pas dû au § 4.82**.
  Il n'avait pas été vu, cet examen ne faisant pas partie du jeu mensuel.
- **Ce que disent les tests prévus pour ce cas** (§ 4.57, jeu mensuel du même jour) : HAR et GARCH sont **tous deux** dans l'ensemble
  des meilleures méthodes à 90 % (p-value MCS de HAR 0,91) ; StepM ne montre pas que GARCH bat l'hybride publié (t = −0,34). L'écart
  GARCH − HAR n'est donc pas distinguable du hasard.
- **Décision : rien ne change dans l'appli.** Le niveau publié vient de HAR par la règle de l'hybride (§ 4.9), re-testée chaque mois, et
  le § 4.57 la confirme. Basculer sur GARCH sur la foi d'un écart non significatif serait exactement le choix sur bruit que le § 4.76
  interdit. Remplacer HAR par GARCH dans l'hybride serait un **essai compté**, avec son protocole écrit avant ; il n'est pas lancé.
- **Correction de texte** : le verdict « bascule sur … » de cet examen ne commande rien ; il se lit désormais « meilleure référence
  en moyenne », et la page d'état le dit (ETAT_ACTUEL § 3).
- **Note du propriétaire (12/12/2026)** : pas d'essai pour l'instant ; la piste « GARCH à la place de HAR pour le niveau » est gardée
  en mémoire (ETAT_ACTUEL § 3 bis).
