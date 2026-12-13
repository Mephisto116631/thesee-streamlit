"""Volatilité prévue en Europe (docs/METHODE.md § 4.49) : publiée seulement si les trois conditions du § 4.47 tiennent au
dernier re-test ; calculée et suivie à chaque passage dans des tables européennes ; États-Unis inchangés."""
from types import SimpleNamespace

import pandas as pd
import pytest

from thesee import modele_horizon as mh
from thesee import modele_risque
from thesee import publish
from thesee import publish_europe
from thesee import marches
from thesee.marches import EU

PROBANT = {"probant": True, "verdict": "probant", "t_stat": 4.8, "seuil": 2.4}


@pytest.mark.parametrize("fiab, hybride, ia_har, attendu", [
    (dict(PROBANT), "hybride", "hybride", True),                 # les trois conditions : publié
    ({"probant": False, "verdict": "non probant"}, "hybride", "hybride", False),
    (dict(PROBANT), "har", "hybride", False),                    # hybride non retenu
    (dict(PROBANT), None, "hybride", False),                     # examen hybride jamais lancé
    (dict(PROBANT), "hybride", "har", False),                    # l'IA ne reste pas
    (dict(PROBANT), "hybride", None, False),                     # examen IA contre HAR jamais lancé
])
def test_conditions_europe(fiab, hybride, ia_har, attendu):
    f = publish.conditions_europe(fiab, hybride, ia_har)
    assert f["probant"] is attendu and f["source"] == "hybride"   # jamais « har » seul en Europe
    assert ("raison" in f) is (not attendu)


def _essais(monkeypatch, lignes):
    lus = []

    def dernier(nom, colonnes, horizon=None):
        lus.append(nom)
        return lignes.get(nom, [])
    monkeypatch.setattr(publish, "dernier_essai", dernier)
    return lus


def test_source_europe_lit_les_essais_europeens(monkeypatch):
    lus = _essais(monkeypatch, {
        "risque_volatilite_eu": [{"nom": "risque_volatilite_eu", "horizon": "6m", "verdict": "probant", "t_stat": 4.8,
                                  "seuil_t_global": 2.4, "cree_le": "2026-12-06"}],
        "examen_hybride_eu": [{"decision": "hybride"}], "examen_ia_contre_har_eu": [{"decision": "hybride"}],
        # Résultats américains contraires : ne doivent rien changer en Europe
        "examen_ia_contre_har": [{"decision": "har"}],
    })
    f = publish.source_volatilite("_eu")
    assert f["probant"] is True and f["source"] == "hybride" and f["t_stat"] == 4.8
    assert set(lus) == {"risque_volatilite_eu", "examen_hybride_eu", "examen_ia_contre_har_eu"}


def test_source_us_inchangee(monkeypatch):
    lus = _essais(monkeypatch, {"examen_ia_contre_har": [{"decision": "har"}]})
    f = publish.source_volatilite()
    assert f["source"] == "har" and f["probant"] is True        # HAR seul : publié aux États-Unis (§ 4.9)
    assert set(lus) == {"risque_volatilite", "examen_hybride", "examen_ia_contre_har"}


def test_verdict_labo_par_nom():
    lignes = [{"nom": "risque_volatilite_eu", "horizon": "6m", "verdict": "probant", "cree_le": "2026-12-06"}]
    assert modele_risque.verdict_labo(lignes)["verdict"] == "jamais testé"
    assert modele_risque.verdict_labo(lignes, "risque_volatilite_eu")["probant"] is True


def test_indice_remis_meme_en_cas_d_erreur():
    with pytest.raises(RuntimeError):
        with marches.sur_le_marche(EU):
            assert mh.indice() == EU.indice
            raise RuntimeError("panne")
    assert mh.indice() == "SPY"


# ------------------------------------------------------------------------------
# Passage européen : tables européennes seulement
# ------------------------------------------------------------------------------
class _Requete:
    def __init__(self, journal, nom):
        self.journal, self.nom = journal, nom

    def update(self, valeurs):
        self.journal.append(("effacement", self.nom, valeurs))
        return self

    @property
    def not_(self):                 # propriété dans le vrai client (postgrest)
        return self

    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=[])


class _Client:
    def __init__(self, journal):
        self.journal = journal

    def table(self, nom):
        self.journal.append(("lecture", nom, None))
        return _Requete(self.journal, nom)


@pytest.fixture
def base(monkeypatch):
    journal, appels = [], {}
    monkeypatch.setattr(publish.db, "get_client", lambda: _Client(journal))
    monkeypatch.setattr(publish.db, "upsert_rows",
                        lambda table, records, on_conflict, chunk_size=500: journal.append(("ecriture", table, records)))
    monkeypatch.setattr(publish.db, "_select_all", lambda f: [])

    def predire(raw, symboles, composition=None, nom="6m", niveaux="vol_3m", exclus=()):
        appels.update(indice=mh.indice(), composition=composition, niveaux=niveaux, exclus=set(exclus), symboles=symboles)
        return pd.Series({"AI.PA": 0.21, "MC.PA": 0.27, EU.indice: 0.16})
    monkeypatch.setattr(modele_risque, "predire_volatilite", predire)
    publish.avertissements().clear()
    return journal, appels


def _cours():
    dates = pd.bdate_range("2025-01-01", periods=80)
    return pd.DataFrame([{"date": d, "symbol": s, "close": 100 + i * (1 + k)} for i, d in enumerate(dates)
                         for k, s in enumerate(["AI.PA", "MC.PA", EU.indice])])


def test_publication_europe_si_conditions(monkeypatch, base):
    journal, appels = base
    monkeypatch.setattr(publish, "source_volatilite", lambda suffixe="": publish.conditions_europe(dict(PROBANT), "hybride", "hybride"))
    raw = _cours()
    snap = pd.DataFrame({"symbol": ["AI.PA", "MC.PA", EU.indice], "date": [raw["date"].max()] * 3})
    vol = publish_europe.publier_volatilite_europe(raw, raw, snap)
    assert vol is not None and vol["AI.PA"] == 0.21
    # calcul : indice européen pendant le calcul, sans composition, niveaux HAR, l'ETF jamais classé ; SPY remis
    assert appels["indice"] == EU.indice and appels["composition"] is None and appels["niveaux"] == "har"
    assert appels["exclus"] == {EU.indice} and mh.indice() == "SPY"
    ecrites = {t for k, t, _ in journal if k == "ecriture"}
    assert ecrites == {"titres_snapshot_eu", "suivi_volatilite_eu", "model_runs"}
    run = next(r for k, t, r in journal if k == "ecriture" and t == "model_runs")[0]
    assert run["kind"] == "risque_volatilite_reel_eu" and run["diagnostics"]["vol_ia_publiee"] is True
    lues = {t for k, t, _ in journal if k == "lecture"}
    assert "suivi_volatilite" not in lues and "titres_snapshot" not in lues
    assert not publish.avertissements()


def test_rien_publie_sans_conditions_mais_suivi(monkeypatch, base):
    journal, _ = base
    monkeypatch.setattr(publish, "source_volatilite", lambda suffixe="": publish.conditions_europe(dict(PROBANT), "har", "hybride"))
    raw = _cours()
    snap = pd.DataFrame({"symbol": ["AI.PA", "MC.PA"], "date": [raw["date"].max()] * 2})
    assert publish_europe.publier_volatilite_europe(raw, raw, snap) is None
    assert ("effacement", "titres_snapshot_eu", {"vol_ia": None}) in journal          # l'appli revient à l'historique
    assert not any(k == "ecriture" and t == "titres_snapshot_eu" for k, t, _ in journal)
    suivi = next(r for k, t, r in journal if k == "ecriture" and t == "suivi_volatilite_eu")
    assert {r["symbol"] for r in suivi} == {"AI.PA", "MC.PA", EU.indice}             # la prévision reste suivie
    run = next(r for k, t, r in journal if k == "ecriture" and t == "model_runs")[0]
    assert run["diagnostics"]["vol_ia_publiee"] is False and run["diagnostics"]["labo"]["raison"] == "hybride non retenu"


def test_panne_du_calcul_avertit_et_remet_l_indice(monkeypatch, base):
    def panne(*a, **k):
        raise ValueError("cours manquants")
    monkeypatch.setattr(modele_risque, "predire_volatilite", panne)
    monkeypatch.setattr(publish, "source_volatilite", lambda suffixe="": publish.conditions_europe(dict(PROBANT), "hybride", "hybride"))
    raw = _cours()
    assert publish_europe.publier_volatilite_europe(raw, raw, pd.DataFrame({"symbol": ["AI.PA"], "date": [raw["date"].max()]})) is None
    assert mh.indice() == "SPY" and any("volatilité prévue non calculée" in a for a in publish.avertissements())


# ------------------------------------------------------------------------------
# Amendement : la révision du semestre sans prévision la reçoit une seule fois
# ------------------------------------------------------------------------------
class _Revisions:
    def __init__(self, ligne):
        self.ligne, self.ecrit = ligne, []

    def table(self, nom):
        return _ReqRevision(self, nom)


class _ReqRevision:
    def __init__(self, base, nom):
        self.base, self.nom, self.valeurs, self.cle = base, nom, None, None

    def update(self, valeurs):
        self.valeurs = valeurs
        return self

    def eq(self, col, val):
        self.cle = (col, val)
        return self

    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        if self.valeurs is not None:
            self.base.ecrit.append((self.nom, self.cle, self.valeurs))
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[self.base.ligne] if self.base.ligne else [])


def _revision(date="2026-12-03", vol_ia=None):
    u = {"symbols": ["AI.PA", "MC.PA", "SAP.DE"], "mu_hist": [0.1, 0.1, 0.1]}
    if vol_ia is not None:
        u["vol_ia"] = vol_ia
    return {"date": date, "univers_facteurs": u, "titres": {"AI.PA": {"nom": "Air Liquide"}, "SAP.DE": {"nom": "SAP"}}}


VOL = pd.Series({"AI.PA": 0.21, "MC.PA": 0.27})


def test_revision_sans_prevision_completee_une_fois(monkeypatch):
    base = _Revisions(_revision())
    monkeypatch.setattr(publish.db, "get_client", lambda: base)
    assert publish.completer_revision_vol(VOL, "2026-12-04", "revisions_portefeuille_eu") is True
    (table, cle, valeurs), = base.ecrit
    assert table == "revisions_portefeuille_eu" and cle == ("date", "2026-12-03")
    assert valeurs["univers_facteurs"]["vol_ia"] == [0.21, 0.27, None]       # aligné sur les symboles ; SAP sans prévision
    assert valeurs["univers_facteurs"]["symbols"] == ["AI.PA", "MC.PA", "SAP.DE"]   # le reste de la révision est inchangé
    assert valeurs["titres"]["AI.PA"] == {"nom": "Air Liquide", "vol_ia": 0.21} and "vol_ia" not in valeurs["titres"]["SAP.DE"]
    # Passage suivant : la révision a maintenant une prévision, elle n'est plus touchée
    base.ligne = {**base.ligne, "univers_facteurs": valeurs["univers_facteurs"]}
    assert publish.completer_revision_vol(pd.Series({"AI.PA": 0.50}), "2026-12-11", "revisions_portefeuille_eu") is False
    assert len(base.ecrit) == 1


@pytest.mark.parametrize("ligne, vol, date", [
    (_revision(vol_ia=[0.2, None, None]), VOL, "2026-12-04"),        # déjà une prévision (cas américain du 19/11/2026)
    (_revision(vol_ia=[]), VOL, "2026-12-04"),                       # clé présente : jamais modifiée
    (_revision(date="2026-03-15"), VOL, "2026-12-04"),               # liste qui n'est plus en vigueur (§ 4.51)
    (_revision(), None, "2026-12-04"),                               # rien de publié
    (_revision(), pd.Series({"ASML.AS": 0.3}), "2026-12-04"),        # aucun titre de la révision prévu
    (None, VOL, "2026-12-04"),                                       # pas encore de révision
])
def test_revision_jamais_modifiee_sinon(monkeypatch, ligne, vol, date):
    base = _Revisions(ligne)
    monkeypatch.setattr(publish.db, "get_client", lambda: base)
    assert publish.completer_revision_vol(vol, date, "revisions_portefeuille_eu") is False
    assert base.ecrit == []


def test_liste_de_novembre_toujours_en_vigueur_en_janvier(monkeypatch):
    """§ 4.51 : la liste du 19/11/2026 couvre le premier semestre 2027 ; sans prévision, elle la reçoit encore en janvier."""
    base = _Revisions(_revision(date="2026-11-19"))
    monkeypatch.setattr(publish.db, "get_client", lambda: base)
    assert publish.completer_revision_vol(VOL, "2027-01-05", "revisions_portefeuille_eu") is True
