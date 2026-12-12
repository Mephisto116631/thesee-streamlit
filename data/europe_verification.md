# Vérification des données européennes (docs/METHODE.md § 4.40)

Le 2026-12-12.

## Indice de marché
| Candidat | Catégorie | Début | Fin | Part des jours | Ajusté / brut au début |
|---|---|---|---|---|---|
| EXSI.DE | 1 · ETF zone euro large | 2008-01-02 | 2026-12-10 | 97.3% | 0.674 |
| CSEMU.MI | 1 · ETF zone euro large | 2010-03-09 | 2026-12-10 | 97.3% | 1.000 |
| SXRV.DE | 1 · ETF zone euro large | 2010-05-07 | 2026-12-10 | 96.1% | 1.000 |
| IQQM.DE | 1 · ETF zone euro large | 2008-12-22 | 2026-12-10 | 97.0% | 0.729 |
| SMEA.MI | 1 · ETF zone euro large | 2010-01-18 | 2026-12-10 | 87.2% | 1.000 |
| CEMU.DE | 1 · ETF zone euro large | — | — | 0 % | — |
| EXW1.DE | 2 · ETF EURO STOXX 50 | 2008-01-02 | 2026-12-10 | 97.4% | 0.650 |
| SX5EEX.DE | 2 · ETF EURO STOXX 50 | — | — | 0 % | — |
| MSE.PA | 2 · ETF EURO STOXX 50 | 2008-01-02 | 2026-12-10 | 98.1% | 1.000 |
| C50.PA | 2 · ETF EURO STOXX 50 | 2008-09-16 | 2026-12-10 | 98.0% | 1.000 |
| ^STOXX50E | 3 · indice EURO STOXX 50 | 2007-03-30 | 2026-12-11 | 96.1% | 1.000 |
| ^STOXX | info · STOXX Europe 600 | 2004-12-01 | 2026-12-11 | 96.3% | 1.000 |

**Choix par la règle : aucun candidat ne remplit les critères**

## Volatilité implicite (VSTOXX)
- ^V2TX : aucune donnée
- V2TX.DE : aucune donnée
- ^VSTOXX : aucune donnée
- fichier STOXX (h_v2tx.txt) : 19.37 au 2026-12-11, depuis 1999-01-04
- substitut, volatilité réelle de l'Euro Stoxx 50 sur 21 séances : 20.6 %, plus haute que 69 % des jours depuis 2007-05-03

**Choix par la règle (§ 4.71) : VSTOXX (fichier STOXX)**

## Taux sans risque (€STR)
- FRED ECBESTRVOLWGTTRMDMNRT : 2.443% au 2026-12-10

## Historique des titres de l'univers
- 255 titres dans data/zone_euro.csv
- **252 candidats** : 3 ans de cours sur au moins 95 % des jours
- 174 avec des cours depuis 2005 (laboratoire)
- sans aucun cours Yahoo : aucun

