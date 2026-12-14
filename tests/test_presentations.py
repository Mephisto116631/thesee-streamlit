"""Présentation des entreprises (docs/UX_2026-12.md § 35), sans réseau."""
from io import StringIO

import pandas as pd

from thesee import presentations as pr


def test_resumer_deux_phrases_sans_parentheses():
    t = ("Apple Inc. (prononcé [ˈæpəl]) est une entreprise multinationale américaine qui conçoit des produits électroniques. "
         "Elle a été fondée en 1976 (à Cupertino) par Steve Jobs. Son siège est à Cupertino. Elle emploie beaucoup de monde.")
    r = pr.resumer(t)
    assert r == ("Apple Inc. est une entreprise multinationale américaine qui conçoit des produits électroniques. "
                 "Elle a été fondée en 1976 par Steve Jobs.")
    # Initiales et abréviations : pas de coupure ; crochets de prononciation retirés.
    t2 = "A. O. Smith Corporation est un fabricant de chauffe-eau. Elle a été fondée en 1874. Troisième phrase."
    assert pr.resumer(t2) == "A. O. Smith Corporation est un fabricant de chauffe-eau. Elle a été fondée en 1874."
    assert pr.resumer("Apple Inc. [ˈæpəl] est une entreprise. J.B. Hunt Transport Services, Inc. aussi. Fin.") == \
        "Apple Inc. est une entreprise. J.B. Hunt Transport Services, Inc. aussi."
    long = "Mot " * 200 + "fin."
    r2 = pr.resumer(long)
    assert len(r2) <= pr.MAX_CAR + 1 and r2.endswith("…")


def test_titre_lien():
    assert pr.titre_lien(("Apple Inc.", "/wiki/Apple_Inc.")) == "Apple Inc."
    assert pr.titre_lien(("x", "/wiki/L%27Or%C3%A9al")) == "L'Oréal"
    assert pr.titre_lien(("3M", "https://en.wikipedia.org/wiki/3M")) == "3M"            # lien complet (pages réelles)
    assert pr.titre_lien(("x", "//en.wikipedia.org/wiki/Elisa_(company)#Histoire")) == "Elisa (company)"
    assert pr.titre_lien(("x", "https://fr.wikipedia.org/wiki/Accor")) is None          # autre langue : pas un titre anglais
    assert pr.titre_lien(("x", "/w/index.php?title=Inconnue&action=edit&redlink=1")) is None
    assert pr.titre_lien(("x", "https://en.wikipedia.org/wiki/File:Logo.svg")) is None
    assert pr.titre_lien(("x", "/wiki/File:Logo.svg")) is None
    assert pr.titre_lien(("x", "https://www.nyse.com/quote/AAPL")) is None
    assert pr.titre_lien("texte seul") is None


def _html(lignes, entetes=("Symbol", "Security", "GICS Sector")):
    corps = "".join(f"<tr><td><a href='https://nyse.com/{s}'>{s}</a></td><td><a href='/wiki/{t.replace(' ', '_')}'>{n}</a></td>"
                    f"<td>Tech</td></tr>" for s, n, t in lignes)
    return f"<table><tr>{''.join(f'<th>{e}</th>' for e in entetes)}</tr>{corps}</table>"


def test_liens_tables():
    tables = pd.read_html(StringIO(_html([("AAPL", "Apple Inc.", "Apple Inc."), ("BRK.B", "Berkshire", "Berkshire Hathaway")])),
                          extract_links="body")
    l = pr.liens_tables(tables, n_min=1)
    assert ("AAPL", "Apple Inc.", "Apple Inc.") in l and ("BRK.B", "Berkshire", "Berkshire Hathaway") in l
    # Le tableau des entrées et sorties (deux lignes d'en-tête) est ignoré : un ancien titre ne prend pas un symbole repris.
    histo = ("<table><tr><th>Date</th><th colspan='2'>Added</th></tr><tr><th>Date</th><th>Ticker</th><th>Security</th></tr>"
             "<tr><td>2020</td><td>AAPL</td><td><a href='/wiki/Ancienne_Apple'>Ancienne</a></td></tr></table>")
    assert pr.liens_tables(pd.read_html(StringIO(histo), extract_links="body"), n_min=1) == []


def test_associer_eu_par_ticker_puis_par_nom():
    univers = pd.DataFrame({"symbol": ["MC.PA", "OR.PA", "SAN.MC"], "nom": ["LVMH Moët Hennessy", "L'Oréal S.A.", "Santander"]})
    lignes = [("EPA: MC", "LVMH", "LVMH"), ("", "L'Oréal", "L'Oréal")]
    assert pr.associer_eu(lignes, ".PA", univers) == {"MC.PA": "LVMH", "OR.PA": "L'Oréal"}


class _Rep:
    def __init__(self, j=None, text=""):
        self._j, self.text, self.status_code = j, text, 200

    def json(self):
        return self._j


def test_titres_fr_et_extraits_suivent_les_redirections(monkeypatch):
    def faux_get(url, params=None, headers=None, timeout=None):
        if "en.wikipedia" in url and params["prop"] == "langlinks":
            return _Rep({"query": {"normalized": [{"from": "Apple_Inc.", "to": "Apple Inc."}],
                                   "redirects": [{"from": "Alphabet", "to": "Alphabet Inc."}],
                                   "pages": [{"title": "Apple Inc.", "langlinks": [{"lang": "fr", "title": "Apple"}]},
                                             {"title": "Alphabet Inc.", "langlinks": [{"lang": "fr", "title": "Alphabet (entreprise)"}]},
                                             {"title": "Sans FR"}]}})
        if params["prop"] == "extracts":
            return _Rep({"query": {"pages": [{"title": "Apple", "extract": "Apple est une entreprise américaine."},
                                             {"title": "Alphabet (entreprise)", "extract": ""}]}})
        raise AssertionError(url)

    monkeypatch.setattr(pr.requests, "get", faux_get)
    monkeypatch.setattr(pr, "PAUSE", 0)
    fr = pr.titres_fr(["Apple_Inc.", "Alphabet", "Sans FR"])
    assert fr == {"Apple_Inc.": "Apple", "Alphabet": "Alphabet (entreprise)"}
    ex = pr.extraits(["Apple", "Alphabet (entreprise)"], "fr")
    assert ex == {"Apple": ("Apple", "Apple est une entreprise américaine.")}   # extrait vide : ignoré


def test_construire(monkeypatch):
    monkeypatch.setattr(pr, "liens_symboles", lambda: {"AAPL": "Apple Inc.", "ZZZ": "Zed Corp", "XLK": "Ignoré", "SAP.DE": "SAP",
                                                        "BRK-B": "Berkshire Hathaway"})
    monkeypatch.setattr(pr, "titres_fr", lambda t: {"Apple Inc.": "Apple", "SAP": "SAP (entreprise)", "Berkshire Hathaway": "Berk"})
    monkeypatch.setattr(pr, "noms_eu", lambda: {"OMV.VI": "OMV Aktiengesellschaft", "SAP.DE": "SAP SE", "KAL.HE": "Kalmar Oyj"})
    vus = {}

    def faux_chercher(cibles, stricts=frozenset(), a_verifier=None, refuses=None):
        vus.update(cibles)
        vus["stricts"] = set(stricts)
        vus["refuses"] = refuses
        a_verifier.update({"KAL.HE": "Kalmar (commune)", "SAP.DE": None})
        return {"OMV.VI": "OMV (entreprise)", "ZZZ": "Zed (entreprise)"}

    monkeypatch.setattr(pr, "chercher_fr", faux_chercher)

    def faux_ext(titres, lang):
        base = {"fr": {"Apple": ("Apple", "Apple est une entreprise américaine qui fabrique des iPhone. Fondée en 1976. Autre."),
                       "Berk": ("Berk", "Berk est court."),
                       "OMV (entreprise)": ("OMV (entreprise)", "OMV est une entreprise autrichienne du secteur pétrolier et gazier."),
                       "Zed (entreprise)": ("Zed (entreprise)", "Zed est une entreprise américaine qui fabrique des zeds."),
                       "Kalmar (commune)": ("Kalmar (commune)", "La commune de Kalmar est une commune suédoise du comté de Kalmar.")},
                "en": {"Zed Corp": ("Zed Corp", "Zed Corp is an American company making zeds for everyone in the world."),
                       "Berkshire Hathaway": ("Berkshire Hathaway", "Berkshire Hathaway is an American multinational conglomerate.")}}
        return {t: base[lang][t] for t in titres if t in base[lang]}

    monkeypatch.setattr(pr, "extraits", faux_ext)
    lignes, compte = pr.construire()
    par = {x["symbol"]: x for x in lignes}
    assert par["AAPL"]["langue"] == "fr" and par["AAPL"]["url"] == "https://fr.wikipedia.org/wiki/Apple"
    assert par["AAPL"]["texte"] == "Apple est une entreprise américaine qui fabrique des iPhone. Fondée en 1976."
    assert par["ZZZ"]["langue"] == "fr" and par["ZZZ"]["url"] == "https://fr.wikipedia.org/wiki/Zed_%28entreprise%29"
    assert par["BRK-B"]["langue"] == "en"                       # introduction française trop courte : l'anglaise la remplace
    assert par["OMV.VI"]["langue"] == "fr"                      # titre européen non lié : trouvé par la recherche directe
    # Cibles du second passage : sans texte français (ZZZ, BRK-B, SAP.DE lié sans texte), ou européen non lié (OMV.VI, KAL.HE).
    assert set(vus) - {"stricts", "refuses"} == {"ZZZ", "BRK-B", "SAP.DE", "OMV.VI", "KAL.HE"} and vus["OMV.VI"] == ("OMV", "OMV Aktiengesellschaft")
    assert vus["stricts"] == {"ZZZ", "BRK-B"}                  # page anglaise exacte : règle stricte
    assert par["XLK"]["source"] == "thesee" and "Tech" not in par["XLK"]["texte"] and "technologies" in par["XLK"]["texte"]
    # Sans présentation vérifiée : groupe « À vérifier », avec la page candidate ou un lien de recherche (UX § 35)
    av = "a_verifier:"                                          # clé préfixée : jamais lue par une ancienne version de l'appli
    assert "KAL.HE" not in par and "SAP.DE" not in par
    assert par[av + "KAL.HE"]["source"] == "a_verifier" and par[av + "KAL.HE"]["titre"] == "Kalmar (commune)"
    assert par[av + "SAP.DE"]["source"] == "a_verifier" and par[av + "SAP.DE"]["titre"] is None
    assert par[av + "SAP.DE"]["url"] == "https://fr.wikipedia.org/w/index.php?search=SAP"
    # Nettoyage : la vérifiée d'un titre devenu « à vérifier », et l'ancienne « à vérifier » d'un titre devenu vérifié
    assert pr.a_supprimer(lignes, [av + "AAPL", av + "KAL.HE", av + "OMV.VI"]) == (["KAL.HE", "SAP.DE"], [av + "AAPL", av + "OMV.VI"])
    assert par["AAPL"]["source"] == "wikipedia" and par["BRK-B"]["source"] == "wikipedia"
    assert compte == {"fr": 3, "en": 1, "sans": 2, "etf": len(pr.ETF_FR), "recherche": 2, "a_verifier": 2}


def test_requete_et_racine():
    assert pr.requete("OMV Aktiengesellschaft") == "OMV"
    assert pr.requete("Aedifica NV/SA") == "Aedifica"
    assert pr.requete("Solaria Energía y Medio Ambiente, S.A.") == "Solaria Energía y Medio Ambiente"
    assert pr.requete("Montea Comm. VA") == "Montea"
    assert pr.requete("W. R. Berkley Corporation") == "W. R. Berkley"
    assert pr.requete("Elisa (company)") == "Elisa"
    assert pr.requete("Arch Capital Group") == "Arch Capital Group"
    assert pr.racine("AED.BR") == "AED" and pr.racine("BRK-B") == "BRKB" and pr.racine("KALMAR.HE") == "KALMAR"


def _cote(*tickers, direct=None):
    c = {"P414": [{"mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
                   "qualifiers": {"P249": [{"datavalue": {"value": t}} for t in tickers]}}]}
    if direct:
        c["P249"] = [{"mainsnak": {"datavalue": {"value": direct}}}]
    return c


def test_meme_entreprise():
    assert pr.meme_entreprise(_cote("OMV"), "OMV.VI", "OMV Aktiengesellschaft", "OMV (entreprise)")
    assert pr.meme_entreprise(_cote("EBR: AED"), "AED.BR", "Aedifica NV/SA", "Aedifica")
    assert pr.meme_entreprise(_cote("BRK.B", "BRK.A"), "BRK-B", "Berkshire Hathaway", "Berkshire Hathaway")
    assert not pr.meme_entreprise(_cote("XYZ"), "OMV.VI", "OMV Aktiengesellschaft", "OMV (entreprise)")   # autre symbole
    assert not pr.meme_entreprise({}, "KALMAR.HE", "Kalmar Oyj", "Kalmar")                              # ville : non cotée
    sans_symbole = {"P414": [{"mainsnak": {"datavalue": {"value": {"id": "Q1"}}}}]}
    assert pr.meme_entreprise(sans_symbole, "MONT.BR", "Montea Comm. VA", "Montea")                    # nom identique
    assert not pr.meme_entreprise(sans_symbole, "MONT.BR", "Montea Comm. VA", "Montea Park")
    # Entreprise sans cotation dans Wikidata (assouplissement du 10/12/2026) : retenue si le titre est exactement le nom.
    banque = {"P452": [{"mainsnak": {"datavalue": {"value": {"id": "Q837171"}}}}]}
    assert pr.meme_entreprise(banque, "EBS.VI", "Erste Bank", "Erste Bank")
    assert not pr.meme_entreprise(banque, "RBI.VI", "Raiffeisen Bank International AG", "Raiffeisen Bank")
    ville = {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q515"}}}}], "P1082": [{}]}
    assert pr.raison_refus(ville, "LNZ.VI", "Lenzing AG", "Lenzing") == "pas une entreprise dans Wikidata"
    # L'erreur du 10/12/2026 : une commune avec forme juridique, effectif… et même un secteur : écartée par sa population et son titre.
    commune = {"P1454": [{}], "P1128": [{}], "P452": [{}], "P1082": [{}]}
    assert pr.raison_refus(commune, "KALMAR.HE", "Kalmar Oyj", "Kalmar (commune)") == "pas une entreprise dans Wikidata"
    assert pr.raison_refus({"P1454": [{}], "P1128": [{}]}, "KALMAR.HE", "Kalmar Oyj", "Kalmar") == "pas une entreprise dans Wikidata"
    assert pr.raison_refus(banque, "KALMAR.HE", "Kalmar Oyj", "Kalmar (commune)") == "précision du titre qui ne désigne pas une entreprise"
    assert pr.meme_entreprise(banque, "KALMAR.HE", "Kalmar Oyj", "Kalmar (entreprise)")
    assert pr.meme_entreprise(banque, "XYZ.PA", "Société X", "Société X (société)")
    # Titre qui a déjà sa page anglaise exacte (règle stricte) : même symbole ET un mot du nom en commun.
    assert pr.meme_entreprise(_cote("DELL"), "DELL", "Dell Technologies", "Dell", strict=True)
    assert pr.raison_refus(_cote("TKO"), "TKO", "TKO Group Holdings", "World Wrestling Entertainment", strict=True) == \
        "page anglaise exacte déjà là : aucun mot du nom dans le titre"
    assert pr.raison_refus(banque, "IEX", "IDEX Corporation", "Idex (entreprise)", strict=True) == \
        "page anglaise exacte déjà là : même symbole exigé"
    personne = {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}], "P452": [{}]}
    assert pr.raison_refus(personne, "BC.MI", "Brunello Cucinelli S.p.A.", "Brunello Cucinelli") == "pas une entreprise dans Wikidata"
    assert pr.meme_entreprise(_cote(direct="UPR"), "UPR.IR", "Uniphar plc", "Uniphar")
    assert pr.raison_refus({}, "KALMAR.HE", "Kalmar Oyj", "Kalmar") == "pas une entreprise dans Wikidata"
    assert pr.raison_refus(_cote("XYZ"), "OMV.VI", "OMV AG", "OMV") == "symboles Wikidata ['XYZ'] ≠ OMV"


def test_chercher_fr_garde_la_premiere_page_verifiee(monkeypatch, capsys):
    def faux_get(url, params=None, headers=None, timeout=None):
        if "wikidata" in url:
            assert set(params["ids"].split("|")) == {"Q10", "Q11", "Q12"}
            return _Rep({"entities": {"Q10": {"claims": {}}, "Q11": {"claims": _cote("KALMAR")}, "Q12": {"claims": _cote("XYZ")}}})
        assert "fr.wikipedia" in url and params["generator"] == "search"
        if params["gsrsearch"] == "Kalmar":
            return _Rep({"query": {"pages": [{"title": "Kalmar (entreprise)", "index": 2, "pageprops": {"wikibase_item": "Q11"}},
                                             {"title": "Kalmar", "index": 1, "pageprops": {"wikibase_item": "Q10"}},
                                             {"title": "Sans élément", "index": 3}]}})
        return _Rep({"query": {"pages": [{"title": "Autre", "index": 1, "pageprops": {"wikibase_item": "Q12"}}]}})

    monkeypatch.setattr(pr.requests, "get", faux_get)
    monkeypatch.setattr(pr, "PAUSE", 0)
    av = {}
    r = pr.chercher_fr({"KALMAR.HE": ("Kalmar", "Kalmar Oyj"), "OMV.VI": ("OMV", "OMV Aktiengesellschaft"), "VIDE": ("", "")},
                       a_verifier=av)
    assert r == {"KALMAR.HE": "Kalmar (entreprise)"}           # la ville (non cotée) et l'autre symbole sont écartés
    assert av == {"OMV.VI": None}                              # « Autre » n'a aucun mot du nom : pas de page candidate
    sortie = capsys.readouterr().out
    assert "[PRÉSENTATIONS][RETENU] KALMAR.HE « Kalmar » -> « Kalmar (entreprise) » (Q11, même symbole)" in sortie
    assert "[PRÉSENTATIONS][ÉCARTÉ] OMV.VI « OMV » : « Autre » (symboles Wikidata ['XYZ'] ≠ OMV)" in sortie
    assert "[PRÉSENTATIONS][ÉCARTÉ] KALMAR.HE" not in sortie


def test_completer_pages_ecrites_apres_les_listes():
    c = pr.completer({"ASML": "Lien de la liste", "AAPL": "Apple Inc."})
    assert c["ASML"] == "Lien de la liste" and c["AZN"] == "AstraZeneca" and c["AAPL"] == "Apple Inc."


def test_verdicts_de_l_utilisateur(monkeypatch):
    """UX § 35 : « juste » donne la présentation vérifiée sans recherche ; « faux » est transmis pour écarter la page."""
    monkeypatch.setattr(pr, "liens_symboles", lambda: {"AAPL": "Apple Inc."})
    monkeypatch.setattr(pr, "titres_fr", lambda t: {"Apple Inc.": "Apple"})
    monkeypatch.setattr(pr, "noms_eu", lambda: {"KAL.HE": "Kalmar Oyj", "SLR.MC": "Solaria"})
    vus = {}

    def faux_chercher(cibles, stricts=frozenset(), a_verifier=None, refuses=None):
        vus["cibles"], vus["refuses"] = set(cibles), refuses
        a_verifier.update({"SLR.MC": None})
        return {}

    monkeypatch.setattr(pr, "chercher_fr", faux_chercher)
    textes = {"Apple": "Apple est une entreprise américaine qui fabrique des iPhone.",
              "Kalmar (entreprise)": "Kalmar est une entreprise finlandaise qui fabrique des engins de manutention portuaire."}
    monkeypatch.setattr(pr, "extraits", lambda titres, lang: {t: (t, textes[t]) for t in titres if t in textes and lang == "fr"})
    verdicts = [{"symbol": "KAL.HE", "titre": "Kalmar (entreprise)", "verdict": "juste"},
                {"symbol": "SLR.MC", "titre": "Solaria (groupe)", "verdict": "faux"}]
    lignes, compte = pr.construire(verdicts)
    par = {x["symbol"]: x for x in lignes}
    assert par["KAL.HE"]["source"] == "wikipedia" and par["KAL.HE"]["titre"] == "Kalmar (entreprise)"
    assert "KAL.HE" not in vus["cibles"]                        # page validée : pas de recherche
    assert vus["refuses"] == {"SLR.MC": {"Solaria (groupe)"}}
    assert par["a_verifier:SLR.MC"]["titre"] is None            # faux et rien d'autre : lien de recherche


def test_chercher_fr_ecarte_les_pages_jugees_fausses(monkeypatch, capsys):
    def faux_get(url, params=None, headers=None, timeout=None):
        if "wikidata" in url:
            return _Rep({"entities": {"Q11": {"claims": _cote("KALMAR")}, "Q12": {"claims": _cote("KALMAR")}}})
        return _Rep({"query": {"pages": [{"title": "Kalmar (entreprise)", "index": 1, "pageprops": {"wikibase_item": "Q11"}},
                                         {"title": "Kalmar Oyj", "index": 2, "pageprops": {"wikibase_item": "Q12"}}]}})

    monkeypatch.setattr(pr.requests, "get", faux_get)
    monkeypatch.setattr(pr, "PAUSE", 0)
    r = pr.chercher_fr({"KALMAR.HE": ("Kalmar", "Kalmar Oyj")}, refuses={"KALMAR.HE": {"Kalmar (entreprise)"}})
    assert r == {"KALMAR.HE": "Kalmar Oyj"}                     # la page jugée fausse est sautée, la suivante est prise
    assert "« Kalmar (entreprise) » : faux selon toi" in capsys.readouterr().out
