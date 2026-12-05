# Univers « Europe · PEA » (docs/METHODE.md § 4.40)

Construit le 2026-12-05 : **255 titres retenus**, 9 exclus, 3 doublons de cotation, 14 trop peu échangés (moins de 1 M€ par jour), 0 sans symbole trouvé.

## Pages lues
- **CAC 40** (40 membres attendus) : 20 tableaux
  - tableau 1 : 7 lignes, colonnes ['CAC 40 (PIL)', 'Unnamed: 1']
  - tableau 4 : 40 lignes, colonnes ['Company', 'Sector', 'GICS Sub-Industry', 'Ticker']
  - **retenu** : 40 lignes, colonnes ['Company', 'Sector', 'GICS Sub-Industry', 'Ticker']
- **DAX** (40 membres attendus) : 19 tableaux
  - tableau 1 : 7 lignes, colonnes ['DAX Combined Index (DAXA)', 'Unnamed: 1']
  - tableau 4 : 40 lignes, colonnes ['Ticker', 'Logo', 'Company', 'Prime Standard Sector', 'Index weighting (%)1', 'Employees']
  - **retenu** : 40 lignes, colonnes ['Ticker', 'Logo', 'Company', 'Prime Standard Sector', 'Index weighting (%)1', 'Employees', 'Founded']
- **FTSE MIB** (40 membres attendus) : 15 tableaux
  - tableau 2 : 40 lignes, colonnes ['Ticker', 'Company', 'ISIN', 'ICB Sector']
  - **retenu** : 40 lignes, colonnes ['Ticker', 'Company', 'ISIN', 'ICB Sector']
- **IBEX 35** (35 membres attendus) : 17 tableaux
  - tableau 1 : 7 lignes, colonnes ['IBEX Mini (BIBX)', 'Unnamed: 1']
  - tableau 2 : 35 lignes, colonnes ['Ticker', 'Company', 'Sector']
  - **retenu** : 35 lignes, colonnes ['Ticker', 'Company', 'Sector']
- **AEX** (25 membres attendus) : 22 tableaux
  - tableau 2 : 8 lignes, colonnes ['AEX Index (FTI)', 'Unnamed: 1']
  - tableau 3 : 25 lignes, colonnes ['Ticker', 'Company', 'ICB Sector', 'Index weighting (%)']
  - **retenu** : 25 lignes, colonnes ['Ticker', 'Company', 'ICB Sector', 'Index weighting (%)']
- **BEL 20** (20 membres attendus) : 18 tableaux
  - tableau 2 : 20 lignes, colonnes ['Company', 'ICB Sector', 'Ticker symbol', 'Index weighting (%)', 'In index since']
  - tableau 4 : 41 lignes, colonnes ['Company', 'ICB Sector', 'Ticker symbol', 'Period in BEL 20']
  - **retenu** : 20 lignes, colonnes ['Company', 'ICB Sector', 'Ticker symbol', 'Index weighting (%)', 'In index since']
- **PSI** (16 membres attendus) : 16 tableaux
  - tableau 2 : 18 lignes, colonnes ['Company', 'Industry', 'Ticker', 'Weight (%)']
  - **retenu** : 18 lignes, colonnes ['Company', 'Industry', 'Ticker', 'Weight (%)']
- **ATX** (20 membres attendus) : 15 tableaux
  - tableau 1 : 20 lignes, colonnes ['Company', 'Industry', 'Sector']
  - **retenu** : 20 lignes, colonnes ['Company', 'Industry', 'Sector']
- **OMX Helsinki 25** (25 membres attendus) : 15 tableaux
  - tableau 1 : 25 lignes, colonnes ['Ticker', 'Company', 'GICS sector']
  - **retenu** : 25 lignes, colonnes ['Ticker', 'Company', 'GICS sector']
- **ISEQ 20** (20 membres attendus) : 15 tableaux
  - tableau 0 : 20 lignes, colonnes ['MNEM code', 'Company', 'Domicile']
  - **retenu** : 20 lignes, colonnes ['MNEM code', 'Company', 'Domicile']

## Par indice
- FTSE MIB : 40
- DAX : 39
- CAC 40 : 36
- IBEX 35 : 33
- OMX Helsinki 25 : 24
- BEL 20 : 20
- AEX : 20
- ATX : 17
- ISEQ 20 : 12
- PSI : 12
- CAC 40 · DAX : 1
- AEX · CAC 40 : 1

## Par pays
- Germany : 38
- Italy : 37
- France : 34
- Spain : 33
- Netherlands : 26
- Finland : 24
- Belgium : 18
- Austria : 17
- Ireland : 12
- Portugal : 11
- Luxembourg : 4
- Switzerland : 1

## Par secteur
- Financials : 52
- Industrials : 50
- Consumer Discretionary : 28
- Utilities : 23
- Materials : 21
- Information Technology : 18
- Consumer Staples : 17
- Health Care : 17
- Real Estate : 11
- Communication Services : 10
- Energy : 8

## Exclus
- IAG.MC (International Consolidated Airlines Group S.A.) : siège hors UE/EEE (United Kingdom)
- DSFIR.AS (DSM-Firmenich AG) : siège hors UE/EEE (Switzerland)
- REN.AS (RELX PLC) : siège hors UE/EEE (United Kingdom)
- SHELL.AS (Shell plc) : siège hors UE/EEE (United Kingdom)
- UNA.AS (Unilever PLC) : siège hors UE/EEE (United Kingdom)
- SONC.LS (Sonae Capital) : type NONE
- IIA.VI (Immofinanz) : inconnu de Yahoo
- KOJAMO.HE (Kojamo) : inconnu de Yahoo
- HMSO.IR (Hammerson Plc) : cotation en GBP

## Trop peu échangés
- COR.LS (Corticeira Amorim, S.G.P.S., S.A.) : 0.84 M€ par jour
- DQ7A.IR (Donegal Investment Group plc) : 0.00 M€ par jour
- EG7.IR (FBD Holdings plc) : 0.30 M€ par jour
- GRP.IR (Greencoat Renewables) : 0.00 M€ par jour
- IBS.LS (Ibersol, S.G.P.S., S.A.) : 0.25 M€ par jour
- KMR.IR (Kenmare Resources plc) : 0.02 M€ par jour
- MIO.IR (Mincon Group plc) : 0.02 M€ par jour
- MLC.IR (Malin Corporation plc) : 0.00 M€ par jour
- NBA.LS (Novabase S.G.P.S., S.A.) : 0.01 M€ par jour
- OIZ.IR (Origin Enterprises plc) : 0.42 M€ par jour
- PHR.LS (Pharol, S.A.) : 0.10 M€ par jour
- POST.VI (Österreichische Post AG) : 0.88 M€ par jour
- SBO.VI (SBO AG) : 0.73 M€ par jour
- SEM.LS (Semapa - Sociedade de Investimento e Gestão, SGPS, S.A.) : 0.35 M€ par jour

## Symboles corrigés
- Aperam (BEL 20) : APAM.BR -> APAM.AS
- Ryanair Holdings (ISEQ 20) : RY4C.IR -> RYA.IR

## Doublons de cotation
- ArcelorMittal S.A. : gardé MT.AS, retiré MTS.MC
- Stellantis N.V. : gardé STLAM.MI, retiré STLAP.PA
- STMicroelectronics N.V. : gardé STMMI.MI, retiré STMPA.PA

## Sans symbole trouvé

