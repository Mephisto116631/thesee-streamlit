"""Tests des ratios calculés depuis les bilans Alpha Vantage (sans réseau)."""

from thesee import data_pipeline as dp

BS = {
    "totalAssets": "1000", "totalLiabilities": "600", "totalShareholderEquity": "400",
    "totalCurrentAssets": "300", "totalCurrentLiabilities": "200", "retainedEarnings": "250",
    "commonStockSharesOutstanding": "10", "cashAndCashEquivalentsAtCarryingValue": "50",
    "shortLongTermDebtTotal": "200",
}
INC = {"totalRevenue": "800", "ebit": "120", "ebitda": "150", "netIncome": "80", "operatingIncome": "100"}


def test_ratios_fondamentaux():
    r = dp.ratios_depuis_bilans(BS, INC, prix=30.0)
    assert r["roe"] == 0.2            # 80 / 400
    assert r["margin"] == 0.125       # 100 / 800
    assert r["debt_eq"] == 0.5        # 200 / 400
    assert r["ev_ebitda"] == 3.0      # (300 + 200 - 50) / 150


def test_z_score_altman():
    r = dp.ratios_depuis_bilans(BS, INC, prix=30.0)
    # 1.2*0.1 + 1.4*0.25 + 3.3*0.12 + 0.6*0.5 + 1.0*0.8
    assert r["z_score"] == round(0.12 + 0.35 + 0.396 + 0.3 + 0.8, 3)


def test_valeurs_manquantes():
    bs = dict(BS, totalShareholderEquity="None", shortLongTermDebtTotal="None",
              longTermDebt="150", shortTermDebt="30")
    r = dp.ratios_depuis_bilans(bs, dict(INC, ebitda="None"), prix=0.0)
    assert r["roe"] is None and r["debt_eq"] is None   # pas de fonds propres -> pas de ratio
    assert r["ev_ebitda"] is None                      # pas de prix ni d'EBITDA
    assert dp.ratios_depuis_bilans({"totalAssets": "0"}, INC, 10.0) is None


def test_donnee_manquante_jamais_zero():
    """§ 4.83 : une composante absente rend le ratio inconnu, jamais calculé avec 0."""
    r = dp.ratios_depuis_bilans(dict(BS, cashAndCashEquivalentsAtCarryingValue="None"), INC, prix=30.0)
    assert r["ev_ebitda"] is None                      # trésorerie inconnue : la valeur d'entreprise l'est aussi
    r = dp.ratios_depuis_bilans(dict(BS, shortLongTermDebtTotal="None", longTermDebt="150"), INC, prix=30.0)
    assert r["debt_eq"] is None                        # dette à court terme inconnue : pas de dette totale
    r = dp.ratios_depuis_bilans(dict(BS, shortLongTermDebtTotal="None", longTermDebt="150", shortTermDebt="50"), INC, prix=30.0)
    assert r["debt_eq"] == 0.5
    r = dp.ratios_depuis_bilans(dict(BS, retainedEarnings="None"), INC, prix=30.0)
    assert r["z_score"] is None and r["roe"] == 0.2    # Z-Score incomplet : non calculé ; le reste l'est
    assert dp.ratios_depuis_bilans(BS, dict(INC, ebit="-"), prix=30.0)["z_score"] is None
    assert dp.ratios_depuis_bilans(BS, INC, prix=0.0)["z_score"] is None   # pas de capitalisation


def test_vrai_zero_garde():
    r = dp.ratios_depuis_bilans(dict(BS, shortLongTermDebtTotal="0"), INC, prix=30.0)
    assert r["debt_eq"] == 0.0                         # société sans dette : un vrai 0


def test_zeros_anciens_seulement():
    import pandas as pd
    from thesee import publish
    f = pd.DataFrame({"symbol": ["A", "B"], "roe": [0.0, 0.0], "margin": [0.1, 0.0], "ev_ebitda": [5.0, 5.0], "debt_eq": [0.0, 0.0]})
    g = publish.zeros_anciens_inconnus(f, pd.Series(["2026-12-01", "2026-12-20"]))
    assert g.loc[0, ["roe", "debt_eq"]].isna().all()           # ligne ancienne : 0 peut être une donnée manquante
    assert (g.loc[1, ["roe", "margin", "debt_eq"]] == 0).all()  # ligne récente : vrai 0
    assert publish.zeros_anciens_inconnus(f, None)["roe"].isna().all()


def test_message_alpha_vantage():
    assert "premium" in dp._av_message({"Information": "This is a premium endpoint."})
