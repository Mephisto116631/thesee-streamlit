# Thésée — état actuel de la méthode

Page de **référence**, courte : ce qui est en service aujourd'hui, sur quelle preuve, et où le lire. Le
[journal de la méthode](METHODE.md) reste la source : il dit *pourquoi*, dans l'ordre où les choses ont été décidées. Cette page en
est un index ; elle est mise à jour avec chaque décision qui change ce qui est publié (revue de décembre 2026, § D7).

Dernière mise à jour : 13/12/2026. Le code de production est dans `thesee/`, le laboratoire dans `labo/` (le premier
n'importe jamais le second).

---

## 1. Ce que l'appli publie, et sur quelle preuve

| Ce qui est publié | Statut | Preuve et garde-fou | Où le lire |
|---|---|---|---|
| **Risque de chaque titre à 6 mois** (États-Unis) | Prévision prouvée | Ordre des titres par l'IA, niveau par HAR. Publiée seulement si le **dernier** re-test mensuel est probant | METHODE §§ 4.9, 7, 13 |
| Risque de chaque titre à 6 mois (Europe) | Prévision prouvée | Mêmes conditions, re-testées sur les données européennes | §§ 4.47, 4.49, 42, 43 |
| **Risque du mois à venir** | Prévision prouvée | HAR-X (HAR + VIX), confirmé sur données nettoyées ; suivi en conditions réelles chaque semaine | §§ 4.16 à 4.18, 15, 16 |
| **Rendement attendu** | **Hypothèse**, pas une prévision | 90 % CAPM (taux du jour + bêta × 5 %) et 10 % de rendement historique. Aucun modèle de rendement n'est probant ; la recherche est close | §§ 2, 3, 29 |
| **Portefeuille conseillé** | Construction, pas une prévision | Markowitz (Sharpe max ou risque limité) sur tout le S&P 500, hors détresse financière ; cours aberrants écartés avant le calcul | §§ 4.6, 4.42, 4.77, 5 |
| Face aux chocs | Constat historique | Crises passées rejouées sur les titres d'aujourd'hui (survivants : la chute est sous-estimée, l'appli le dit) | § 14 ; UX § 53 |
| Fourchette de projection | Hypothèse | Loi de Student à 5 degrés, fourchette de 90 % ; probabilité de gain aussi montrée après inflation (2 %) et avec une prime de 3 % | §§ 7.5, 28 ; UX §§ 51, 54 |

Les hypothèses chiffrées (taux sans risque, prime de risque, contraintes, révision tous les 6 mois…) sont dans le tableau du
**§ 2** du journal.

---

## 2. Règles du laboratoire

- **Un essai** : protocole et règle de décision écrits et commités **avant** le code ; chaque protocole dit en une ligne quelle
  décision changerait selon le résultat (§ 4.76, règle 5).
- **Seuils** : corrigés du nombre d'essais de la famille (Bonferroni, puis Holm, § 4.32). Prévisions qui se chevauchent : partout la
  même variance de long terme EWC et la loi de Student à ν degrés de liberté, ν ≤ T/(2h) ; au moins 8 périodes effectives pour conclure
  (§ 4.82, appliqué rétroactivement, verdicts relancés au § 58).
- **Budget** : 12 essais comptés par année civile à partir de 2027, toutes familles confondues (§ 4.76). Décompte tenu au § 1.
- **Effet minimal** : pas de décision sur un écart de rentabilité de moins de 0,6 point par an sans test (3 fois le bruit mesuré au
  § 53).
- **Validation** : les données postérieures au 31/12/2026 servent à confirmer, jamais à concevoir (§ 4.76).
- **Reproductibilité** : versions des bibliothèques et empreinte des données enregistrées avec chaque essai (`diagnostics.donnees`).
- **Production et laboratoire** : la production n'importe jamais le laboratoire (test `tests/test_frontiere_labo.py`) ; le
  laboratoire appelle le code de production pour tester ce qui est publié (§ 4.20).

---

## 3. Derniers résultats

| Essai | Protocole | Résultat |
|---|---|---|
| Rendement attendu sans la part historique | § 4.79 | **Résultat (§ 55)** : la part historique est gardée ; sans elle, le conseil suit mieux l'indice mais fait moins bien sur 2006-2026 |
| La méthode contre un ETF S&P 500 | § 4.80 | **Résultat (§ 56)** : un ETF S&P 500 dans un PEA a fait au moins aussi bien (9,7 %/an après impôt, contre 7,2 % pour le conseil sur un compte-titres) ; l'appli le dit (UX § 49) |
| Bêtas de Blume ; Ledoit-Wolf vers la corrélation constante | § 4.81 | **Résultat (§ 57)** : ni l'un ni l'autre n'estime mieux (bêta futur, risque réalisé) ; les estimateurs en service sont gardés |
| Inférence EWC partout, rétroactive | § 4.82 | **Résultat (§ 58)** : aucune décision publiée ne change ; le risque à **1 an** devient non probant (7 périodes effectives sur 8 exigées) ; le suivi réel ne pourra conclure qu'en **février 2034** |
| Examen des références (hors jeu mensuel) | § 4.8 | **Constat (§ 58.3)** : GARCH a désormais la perte moyenne la plus basse, devant HAR (0,383 contre 0,396), sans écart significatif (MCS) ; le niveau publié reste HAR. Remplacer HAR par GARCH serait un essai compté, non lancé |

---

## 3 bis. Pistes gardées en mémoire (non lancées)

Notes du propriétaire : rien n'est testé ni changé, mais la piste reste visible ici pour un jour.

| Piste | Pourquoi la garder | Pourquoi ne pas la lancer maintenant | Où le lire |
|---|---|---|---|
| **GARCH à la place de HAR pour le niveau de risque** (dans l'hybride : ordre par l'IA, niveau par GARCH) | Depuis l'ajout des anciens membres, GARCH a la perte moyenne la plus basse des méthodes classiques (QLIKE 0,383 contre 0,396 pour HAR) | L'écart n'est pas distinguable du hasard (HAR et GARCH tous deux dans l'ensemble des meilleures, MCS) ; ce serait un essai compté dans le budget annuel. Décision du 12/12/2026 : pas d'essai pour l'instant | METHODE § 58.3 |
| **ETF S&P 500 dans un PEA plutôt que des actions américaines sur un compte-titres** | Sur 2006-2026, l'ETF dans un PEA a fait 9,7 %/an après impôt, contre 7,2 % pour le conseil `sharpe_max` sur un compte-titres (−2,5 points). La fiscalité y pèse beaucoup, comme le note le propriétaire | Décomposition des 2,5 points : **0,8 point** vient de l'enveloppe PEA elle-même (ETF dans un PEA contre ETF sur un compte-titres : 9,7 contre 8,9 %) ; **1,7 point** se perd déjà sur un même compte-titres (ETF 8,9 % contre conseil 7,2 %), du fait de l'impôt payé à chaque révision, de l'impôt sur les dividendes et de la méthode elle-même, que ces chiffres ne permettent pas de séparer. Garder ou non un conseil titre par titre reste une décision du propriétaire | METHODE § 56 ; carte « Et un simple ETF ? » (UX § 49) |

---

## 4. Limites connues

- **Biais du survivant** : le laboratoire ne retrouve qu'une partie des membres passés du S&P 500 (§ 19) et seulement les titres
  encore cotés en Europe (§ 42). Il flatte la méthode, jamais l'indice : les niveaux absolus des backtests sont optimistes.
- **Rendement** : 17 essais, aucun probant (§ 29). Le conseil repose sur le risque, qui se prévoit, et sur une hypothèse de rendement.
- **Bruit d'un passage à l'autre** : ±0,2 point par an sur un même backtest (§ 53).
- **Impôt du compte-titres** : les révisions coûtent 3 à 4 points par an d'impôt (§ 41). Sur 2006-2026, un ETF S&P 500 dans un PEA
  a fait mieux que le portefeuille conseillé sur un compte-titres (§ 56).
- **Données** : Yahoo Finance est une source non officielle ; les comptes viennent de la SEC (États-Unis seulement) ; Alpha Vantage ne sert
  plus qu'aux titres sans comptes SEC, et une donnée manquante n'y vaut plus 0 (§ 4.83).
- **Suivi réel** : la prévision de risque ne pourra être jugée en conditions réelles qu'en février 2034 (§ 4.82).
- **Un seul chemin historique** : un backtest n'est pas un test statistique, sauf mention contraire.

---

## 5. Index du journal par thème

| Thème | Protocoles (§ 4.x) | Résultats (§ N) |
|---|---|---|
| Rendement (recherche close) | 4.1, 4.2, 4.31, 4.32 | 3, 26, 27, 29 |
| Risque à 6 mois : IA, HAR, hybride | 4.3, 4.8 à 4.15, 4.19 à 4.26, 4.28 à 4.30, 4.57 | 6 à 13, 17 à 21, 24, 25 |
| Risque du mois à venir | 4.16 à 4.18 | 15, 16 |
| Projections et Monte Carlo | 4.33, 4.35, 4.37 | 28, 33, 35, 37 |
| Portefeuille et backtests | 4.6, 4.34, 4.36, 4.39, 4.41, 4.42, 4.44, 4.51 à 4.56, 4.65, 4.66, 4.68, 4.70 à 4.73, 4.75, 4.77 à 4.81 | 5, 34, 36, 38, 49 à 52, 54 à 57 |
| Fiscalité et change | 4.43, 4.45, 4.80 | 39, 41, 56 |
| Europe | 4.40, 4.47 à 4.49, 4.71 | 42, 43 |
| Patterns et timing (non probants) | 4.38, 4.58 à 4.64 | 45 à 48 |
| Reproductibilité, inférence et règles du laboratoire | 4.4, 4.20, 4.74, 4.76, 4.82, 4.83 | 53, 58 |
