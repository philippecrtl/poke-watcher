import os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import poke
poke.ECART_SHOPIFY = 0

LD = '<title>x</title><script type="application/ld+json">{"@type":"Product","name":"Pokémon 30ᵉ Anniversaire : Coffret Dresseur d’élite","offers":{"price":"55,99","availability":"https://schema.org/%s","seller":{"name":"%s"}}}</script>'
B = {"nom": "Test"}

class T(unittest.TestCase):
    def test_classer(self):
        c = lambda t: (poke.classer(t) or {}).get("type")
        self.assertEqual(c("Pokémon 30ᵉ Anniversaire Coffret Dresseur d'Élite"), "ETB 30 ans")
        self.assertEqual(c("Pokémon - Bundle 6 Boosters 30ème Anniversaire"), "Bundle 30 ans")
        self.assertEqual(c("Coffret Collection Ultra-Premium Pokémon 30 ans Soirée"), "UPC 30 ans")
        self.assertEqual(c("Pokémon Évolutions Prismatiques ETB"), "ETB")
        self.assertIsNone(c("Pokémon Faille Paradoxe ETB"))
        self.assertIsNone(c("Protège-cartes Pokémon 30 ans ETB"))
        self.assertIsNone(c("Magic 30th Anniversary bundle"))

    def test_fiche(self):
        o = poke.lire_fiche(LD % ("InStock", "Test"), "u")
        self.assertEqual((o["stock"], o["prix"], o["vendeur"]), (True, 55.99, "Test"))
        self.assertIs(poke.lire_fiche(LD % ("OutOfStock", "Test"), "u")["stock"], False)
        self.assertIsNone(poke.lire_fiche("<title>rien</title>", "u")["stock"])

    def passage(self, etat, o, b=B):
        with mock.patch.object(poke, "envoyer", return_value=True) as e, mock.patch.object(poke, "verifier", return_value=True):
            poke.FILE.clear(); poke.traiter(etat, b, [o], "12:00"); poke.vider_file(etat); return e.call_count

    def test_alertes(self):
        etat, oui, non = {}, poke.lire_fiche(LD % ("InStock", "Test"), "https://t/a"), poke.lire_fiche(LD % ("OutOfStock", "Test"), "https://t/a")
        self.assertEqual(self.passage(etat, non), 0)
        self.assertEqual(self.passage(etat, oui), 1)
        self.assertEqual(self.passage(etat, oui), 0)
        self.passage(etat, non); etat["offres"]["https://t/a"]["alerte"] = time.time() - 3600
        self.assertEqual(self.passage(etat, oui), 1)
        self.assertEqual(self.passage({}, dict(oui, prix=139.9)), 0)
        self.assertEqual(self.passage({}, oui, {"nom": "Fnac", "marketplace": True}), 0)

    def test_echec_envoi_reessaye(self):
        etat, o = {}, poke.lire_fiche(LD % ("InStock", "Test"), "https://t/a")
        with mock.patch.object(poke, "envoyer", return_value=False), mock.patch.object(poke, "verifier", return_value=True): poke.FILE.clear(); poke.traiter(etat, B, [o], "12:00"); poke.vider_file(etat)
        self.assertEqual(self.passage(etat, o), 1)

    def test_blocage_pause(self):
        mem = {}
        with mock.patch.object(poke, "http", side_effect=poke.Bloque("HTTP 403")) as h:
            self.assertEqual(poke.visiter({"nom": "X", "fiches": ["https://x/a"]}, mem)[0], "bloquée")
            n = h.call_count
            self.assertEqual(poke.visiter({"nom": "X", "fiches": ["https://x/a"]}, mem)[0], "bloquée")
            self.assertEqual(h.call_count, n)

    def test_robots(self):
        with mock.patch.object(poke, "http", return_value="User-agent: *\nDisallow: /") as h:
            self.assertEqual(poke.visiter({"nom": "X", "fiches": ["https://x/a"]}, {})[0], "interdite")
            self.assertEqual(h.call_count, 1)

    def test_decouverte(self):
        pages = {"https://x/robots.txt": "", "https://x/": '<a href="/pokemon">Pokémon</a>',
                 "https://x/pokemon": '<a href="/p/1-etb-30-ans.html"><b>Pokémon 30 ans ETB</b></a><a href="/p/2">Autre</a>',
                 "https://x/p/1-etb-30-ans.html": LD % ("InStock", "x")}
        with mock.patch.object(poke, "http", side_effect=lambda u, timeout=0, vide_ok=False: pages[u]), mock.patch.object(poke, "PAUSE", 0):
            s, d, o = poke.visiter({"nom": "X", "accueil": "https://x/"}, {})
        self.assertEqual((s, len(o)), ("ok", 1))

    def test_dealabs(self):
        x = ('<rss xmlns:pepper="http://p"><channel><item><pepper:merchant name="Fnac" price="35,99€"/><title>Bundle Pokémon 30e anniversaire</title><link>https://d/1</link><pubDate>%s</pubDate></item>'
             '<item><pepper:merchant name="X" price="80€"/><title>Bundle Pokémon 30e anniversaire</title><link>https://d/2</link><pubDate>%s</pubDate></item></channel></rss>') % ((poke.email.utils.formatdate(),) * 2)
        etat, src = {}, {"nom": "Dealabs", "url": "https://d/rss", "deals": True}
        with mock.patch.object(poke.Client, "get", return_value=x), mock.patch.object(poke, "envoyer", return_value=True) as e:
            self.assertEqual(poke.rumeurs(etat, src, "12:00")[0], "ok"); poke.rumeurs(etat, src, "12:05")
        self.assertEqual(e.call_count, 1); self.assertIn("35.99", e.call_args[0][0])

    def test_telegram_reessaye(self):
        rep = mock.MagicMock(); rep.__enter__.return_value.read.return_value = b'{"result": {"ok": 1}}'
        with mock.patch.dict(os.environ, TELEGRAM_TOKEN="1:a"), mock.patch.object(poke.time, "sleep"), \
             mock.patch.object(poke.urllib.request, "urlopen", side_effect=[poke.urllib.error.URLError("x"), rep]):
            self.assertEqual(poke.tg("getMe"), {"ok": 1})

    def test_gamme(self):
        c = lambda t: (poke.classer(t) or {}).get("type")
        for titre, attendu in {"Pokémon Coffret Collection Classeur - 30e Anniversaire": "Classeur 30 ans", "Pokémon Mini Tin 30ᵉ Anniversaire (FR)": "Mini Tin 30 ans",
                "Pokémon Display Héros Transcendants ME04 36 Boosters": "Display", "Pokémon Demi Display 18 boosters ME04 Héros Transcendants": "Demi-display",
                "Pokémon Tripack Héros Transcendants Reptincel": "Tripack", "Booster Pokémon ME04 Héros Transcendants": "Booster", "Pokémon 151 Bundle 6 boosters": "Bundle",
                "Pokémon Pokébox 30e Anniversaire Amphinobi-ex": "Pokébox 30 ans", "Pokémon Dracaufeu 151/165": None, "Pokémon Display 151 sv2a japonais": None,
                "Pokémon Coffret Dresseur d'Élite 30e Anniversaire + Protection Acrylique": None, "Pokémon Nuit Noire Display 36 boosters": None, "Pokémon Bundle Chaos Ascendant ME04": None, "Pokémon ETB Foudre Noire": "ETB", "Pokémon Coffret Dresseur d'Élite Flamme Blanche": "ETB", "Pokemon - Collect 151 Journey - 15 Boosters Display": None}.items():
            self.assertEqual(c(titre), attendu, titre)
        self.assertEqual(poke.libelle(poke.classer("Pokémon ETB Évolutions Prismatiques"), "Pokémon ETB Évolutions Prismatiques"), "ETB Évolutions Prismatiques")

    def test_auto_shopify_et_devise(self):
        pages = {"https://s.ch/robots.txt": "User-agent: *\nDisallow: /search", "https://s.ch/collections.json?limit=250": '{"collections":[{"title":"Pokémon 30 ans","handle":"p30"},{"title":"Lorcana","handle":"l"}]}',
                 "https://s.ch/collections/p30/products.json?limit=250": '{"products":[{"title":"ETB 30e Anniversaire","handle":"etb","variants":[{"available":true,"price":"50.00"}]}]}'}
        b, mem = {"nom": "S", "groupe": "D", "auto": "https://s.ch", "pays": "CH", "devise": "CHF"}, {}
        with mock.patch.object(poke, "http", side_effect=lambda u, timeout=0, vide_ok=False: pages[u]), mock.patch.object(poke, "PAUSE", 0):
            s, d, o = poke.visiter(b, mem); self.assertIsNone(poke.visiter(b, mem))
        self.assertEqual((s, len(o)), ("ok", 1))
        etat = {}; self.assertEqual(self.passage(etat, o[0], b), 1)
        self.assertGreater(etat["offres"]["https://s.ch/products/etb"]["prix"], 50)

    def test_robots_jokers(self):
        cl = poke.Client({})
        with mock.patch.object(poke, "http", return_value="User-agent: *\nDisallow: /*?s=\nDisallow: /a\nAllow: /a/b$"):
            self.assertEqual([cl.robots("https://x" + p) for p in ("/?s=1", "/a/c", "/a/b", "/z")], [False, False, True, True])

    def test_classement(self):
        f = lambda titre, prix, u: {"titre": titre, "prix": prix, "url": "https://t/" + u, "stock": True, "dispo": "instock", "vendeur": None}
        o = [f("Booster Pokémon Héros Transcendants", 6.99, "b"), f("Pokémon ETB 30 ans", 85, "e2"), f("Pokémon ETB 30 ans", 56, "e1"), f("Pokémon UPC 30 ans", 230, "u"), f("Pokémon ETB 30 ans", 80, "e3")]
        with mock.patch.object(poke, "envoyer", return_value=True) as e, mock.patch.object(poke, "verifier", return_value=True):
            poke.FILE.clear(); etat = {}; poke.traiter(etat, B, o, "12:00"); poke.vider_file(etat); poke.envoyer_top(etat)
        self.assertEqual(e.call_count, 5)      # 1 UPC + 3 ETB, une alerte chacune, puis /top ; le booster attend le résumé
        self.assertEqual(list(etat["resume"]), ["https://t/b"]); self.assertIn("t/u", e.call_args_list[0][0][0])
        for appel in e.call_args_list[-1:]:
            x = appel[0][0]; pos = [x.index(f"https://t/{k}\"") for k in ("u", "e1", "e3", "b")]
            self.assertEqual(pos, sorted(pos)); self.assertNotIn("https://t/e2", x); self.assertIn("+ 1 autres", x)

    def test_seuils(self):
        etat = {"marge": 60}; s = lambda t: poke.seuil(etat, poke.classer(t))
        self.assertEqual((s("Pokémon ETB 30 ans"), s("Pokémon UPC 30 ans"), s("Pokémon Bundle 30 ans")), (89.58, 367.98, 41.39))
        poke.regler_seuil(etat, ["etb", "65"]); poke.regler_seuil(etat, ["10"])
        self.assertEqual((s("Pokémon ETB 30 ans"), s("Pokémon UPC 30 ans"), s("Pokémon Bundle 30 ans")), (92.38, 367.98, 39.59))
        self.assertIn("Exemples", poke.regler_seuil(etat, ["blabla", "10"])); self.assertIn("Exemples", poke.regler_seuil(etat, []))

    def test_europe(self):
        c = lambda t: (poke.classer(t) or {}).get("type")
        self.assertEqual(c("Pokemon TCG: 30 Aniversario - Caja de Entrenador de Élite (Ingles)"), "ETB 30 ans")
        self.assertEqual(c("Pokemon - 30th Celebration - Elite Trainer Box [ENG] (Vorbestellung)"), "ETB 30 ans")
        for t in ("Pokemon 30th Celebration Top Trainer Box Deutsch", "Pokemon 30th Celebration Elite Trainer Box [ITA]", "Pokémon ETB 30 ans 🇩🇪"): self.assertIsNone(c(t), t)
        self.assertEqual(c("Booster Pokémon Flamme Blanche 🇫🇷"), "Booster")

    def test_tout(self):
        o = [{"titre": f"Pokémon ETB 30 ans {i}", "prix": 50 + i, "url": f"https://t/{i}", "stock": True, "dispo": "", "vendeur": None} for i in range(30)]
        etat = {}; poke.FILE.clear(); poke.traiter(etat, B, o, "12:00")
        with mock.patch.object(poke, "envoyer", return_value=True) as e: poke.envoyer_tout(etat)
        x = [a[0][0] for a in e.call_args_list]
        self.assertEqual(len(x), 2); self.assertIn("(30)", x[0]); self.assertLess(x[0].index("https://t/0\""), x[0].index("https://t/9\"")); self.assertIn("30. ", x[1])
        self.assertIsNone(poke.classer("Display de 8 Mini Tins Pokémon Foudre Noire"))

    def test_japon(self):
        j = lambda t, b=False: (poke.classer_japon(t, b) or {}).get("type")
        self.assertEqual(j("Display Pokémon Mega Aura Seeker (M7) japonais"), "Japon Aura Seeker (M7)")
        self.assertEqual(j("Display Box Pokémon Aura Seeker M7", True), "Japon Aura Seeker (M7)")
        self.assertEqual(j("Display Pokémon 30th Celebration M6a japonaise 20 boosters"), "Japon 30 ans (M6a)")
        self.assertEqual(j("Display Pokémon Mega Dream ex M2a japonais"), "Japon Mega Dream ex (M2a)")
        for t in ("Display Pokémon Storm Emeralda M6 Coréen", "Booster Pokémon Aura Seeker japonais", "Protection acrylique display Pokémon japonais M7", "Display One Piece OP-18 japonais", "Display Pokémon Aura Seeker"): self.assertIsNone(j(t), t)
        f = {"titre": "Display Pokémon Aura Seeker M7 japonais", "prix": 59.9, "url": "https://t/j", "stock": True, "dispo": "", "vendeur": None}
        etat = {}; self.assertEqual(self.passage(etat, f), 0); self.assertIn("https://t/j", etat["resume"]); self.assertEqual(self.passage({}, dict(f, prix=50)), 1); self.assertIn("japonais", etat["offres"]["https://t/j"]["infos"])
        self.assertEqual(self.passage({}, dict(f, prix=75)), 0)

    def test_variantes_shopify(self):
        v = lambda t, p: {"title": t, "price": p, "available": True}
        page = poke.json.dumps({"products": [{"title": "Display Pokémon Storm Emeralda M6 japonais", "handle": "d", "variants": [v("10 Booster Pack", "22.10"), v("Pas Scellé (No Shrink)", "60.00"), v("Scellé", "69.90")]}]})
        with mock.patch.object(poke.Client, "get", return_value=page): o = poke.api_shopify(poke.Client({}), "https://s/collections/a")[0]
        self.assertEqual(o["prix"], 60.0); self.assertIn("sans blister", o["titre"])

    def test_woo_options(self):
        p = lambda n: {"name": n, "permalink": "https://w/" + n[:3], "is_in_stock": True, "prices": {"price": "3990", "currency_minor_unit": 2, "currency_code": "EUR", "price_range": {"min_amount": "3990", "max_amount": "6990"}}}
        with mock.patch.object(poke.Client, "get", return_value=poke.json.dumps([p("Display Pokémon Aura Seeker m7 Japonais"), p("Pokémon Coffret ex 30 ans")])): o = poke.api_woo(poke.Client({}), "https://w")
        self.assertEqual([x["prix"] for x in o[:2]], [69.9, 39.9])

    def test_woo_autre_jeu(self):
        p = lambda n, c: {"name": n, "permalink": "https://w/p", "is_in_stock": True, "prices": {"price": "3200"}, "categories": [{"name": c}]}
        with mock.patch.object(poke.Client, "get", return_value=poke.json.dumps([p("TES Bundle 30ème Anniversaire", "Jeux"), p("Bundle 30ème Anniversaire", "Pokémon")])): self.assertEqual(len(poke.api_woo(poke.Client({}), "https://w")), 5)

    def test_faux_positifs(self):
        etat, f = {}, lambda t, p, u: {"titre": t, "prix": p, "url": "https://t/" + u, "stock": True, "dispo": "", "vendeur": None}
        poke.FILE.clear(); poke.traiter(etat, B, [f("Pokémon Display 30th Celebration M6a Indonésien japon", 82, "i"), f("Pokémon 151: Mew Coin (Ultra-Premium Collection)", 2.74, "c"), f("Pokémon UPC 151", 3, "z")], "12:00")
        self.assertEqual([u for u, s in etat["offres"].items() if s["bon"]], []); self.assertEqual(list(etat["offres"]), ["https://t/z"])

    def test_abime_et_listes(self):
        f = lambda t, p, u: {"titre": t, "prix": p, "url": "https://t/" + u, "stock": True, "dispo": "", "vendeur": None}
        o = [f("Pokémon UPC 30 ans anglais (boîte abîmée)", 325, "u"), f("Pokémon ETB 30 ans", 95, "p"), f("Pokémon Bundle 30 ans", 36, "b")]
        etat = {}; poke.FILE.clear(); poke.traiter(etat, B, o, "12:00")
        def liste(*a):
            with mock.patch.object(poke, "envoyer", return_value=True) as e: poke.envoyer_tout(etat, *a)
            return e.call_args[0][0]
        self.assertIn("abîmé", etat["offres"]["https://t/u"]["infos"])
        x = liste("", "/abimes"); self.assertIn("t/u", x); self.assertNotIn("t/b", x)
        x = liste("", "/presque"); self.assertIn("t/p", x); self.assertNotIn("t/u", x)
        x = liste("upc"); self.assertIn("t/u", x); self.assertNotIn("t/b", x)

    def test_restock_collector(self):
        li = lambda c, n, p, u: f'<li class="rc-offre {c}" data-l="1"><span class="rc-offre__boutique">{n}<small>x</small></span><span class="rc-offre__prix rc-mono">{p}\u00a0€<small>+1</small></span><a class="rc-offre__go" href="{u}" rel="nofollow">Acheter</a></li>'
        page = "<h1>Lot de 6 boosters (bundle) Foudre Noire</h1>" + li("is-stock", "Voodoo", "38,00", "https://v/1") + li("is-stock is-a-confirmer", "Vieux", "30,00", "https://w/1") + li("is-rupture", "Vide", "35,00", "https://y/1") + li("is-stock", "Speed", "36,00", "https://tcgspeed.com/p")
        cat = "- [Lot de 6 boosters (bundle) Foudre Noire](https://restock-collector.com/pokemon/bundle/x/): stock\n- [Peluche](https://restock-collector.com/pokemon/p/): x"
        pages = {"https://restock-collector.com/llms-full.txt": cat, "https://restock-collector.com/pokemon/bundle/x/": page}
        b = {"nom": "RC", "comparateur": True, "restock": "https://restock-collector.com/llms-full.txt"}
        with mock.patch.object(poke.Client, "get", side_effect=lambda u: pages[u]): s, d, o = poke.visiter(b, {})
        self.assertEqual((s, len(o)), ("ok", 2))
        etat = {}; poke.FILE.clear(); poke.traiter(etat, b, o, "12:00")
        self.assertEqual(list(etat["offres"]), ["https://v/1"]); x = etat["offres"]["https://v/1"]
        self.assertEqual((x["boutique"], x["type"], x["bon"]), ("Voodoo", "Bundle Foudre Noire", True)); self.assertIn("via RC", x["infos"])

    F = staticmethod(lambda t, p, u, stock=True: {"titre": t, "prix": p, "url": "https://t/" + u, "stock": stock, "dispo": "", "vendeur": None})

    def test_verification_ecarte(self):
        etat, u = {}, "https://t/u"
        fiche = lambda dispo, p: poke.lire_fiche(LD.replace("55,99", p) % (dispo, "T"), u)
        for page, attendu in ((LD % ("OutOfStock", "T"), 0), (LD.replace("55,99", "499") % ("InStock", "T"), 0), (LD.replace("55,99", "275") % ("InStock", "T"), 1)):
            etat = {}; poke.FILE.clear()
            with mock.patch.object(poke.Client, "get", return_value=page), mock.patch.object(poke, "envoyer", return_value=True) as e:
                poke.traiter(etat, B, [self.F("Pokémon UPC 30 ans", 275, "u")], "12:00"); poke.vider_file(etat)
            self.assertEqual(e.call_count, attendu, page)
        self.assertIn("revérifiée", e.call_args[0][0]); self.assertIn("280.90 € port compris", e.call_args[0][0])
        self.assertTrue(all(len(b.get("callback_data", "").encode()) <= 64 for l in e.call_args[1]["clavier"] for b in l))

    def test_baisse(self):
        etat = {}; self.assertEqual(self.passage(etat, self.F("Pokémon UPC 30 ans", 350, "u")), 1)
        self.assertEqual(self.passage(etat, self.F("Pokémon UPC 30 ans", 345, "u")), 0)
        with mock.patch.object(poke, "envoyer", return_value=True) as e, mock.patch.object(poke, "verifier", return_value=True):
            poke.FILE.clear(); poke.traiter(etat, B, [self.F("Pokémon UPC 30 ans", 300, "u")], "12:00"); poke.vider_file(etat)
        self.assertIn("350.00 € → ", e.call_args[0][0]); self.assertEqual(self.passage(etat, self.F("Pokémon UPC 30 ans", 300, "u")), 0)

    def test_boutons(self):
        etat = {}; self.passage(etat, self.F("Pokémon UPC 30 ans", 275, "u")); cle = next(iter(etat["boutons"]))
        q = lambda a, qui="7": {"id": "1", "from": {"id": int(qui)}, "data": f"{a}:{cle}"}
        with mock.patch.object(poke, "tg"), mock.patch.object(poke, "envoyer", return_value=True):
            poke.appui(etat, q("b", "8"), "7"); self.assertNotIn("hotes_refuses", etat)
            poke.appui(etat, q("a"), "7"); self.assertFalse(poke.prioritaire(etat, etat["offres"]["https://t/u"]))
            poke.appui(etat, q("b"), "7")
        self.assertEqual(self.passage(etat, self.F("Pokémon ETB 30 ans", 60, "e")), 0)
        self.assertIn("🚫", poke.liste_ignores(etat, False)); poke.liste_ignores(etat, True)
        self.assertEqual(self.passage(etat, self.F("Pokémon ETB 30 ans", 60, "e")), 1)

    def test_voie_rapide(self):
        import tempfile, json
        b = {"nom": "Zed", "groupe": "D", "auto": "https://t"}
        etat = {"sante": {"Zed": {"statut": "ok"}}, "mem": {"Zed": {}}}
        poke.FILE.clear(); poke.traiter(etat, b, [self.F("Pokémon UPC 30 ans", 275, "u", False), self.F("Pokémon Poster 30 ans", 28, "p", False)], "12:00")
        with mock.patch.dict(poke.CFG, boutiques=[b]), tempfile.TemporaryDirectory() as d:
            self.assertEqual([x[1] for x in poke.chaudes(etat)], ["https://t/u"])
            json.dump(etat, open(d + "/etat.json", "w"))
            with mock.patch.object(poke, "commandes"), mock.patch.object(poke, "envoyer", return_value=True) as e, mock.patch.object(poke.Client, "get", return_value=LD.replace("55,99", "275") % ("InStock", "T")): poke.rapide(d); poke.rapide(d)
            self.assertEqual(e.call_count, 1); self.assertEqual(json.load(open(d + "/etat.json"))["rapide"]["retours"], 1)
            etat["mem"]["Zed"]["bloque_le"] = time.time(); self.assertEqual(poke.chaudes(etat), [])

    def test_tirage(self):
        x = '<rss><channel><item><title>%s</title><link>https://d/%d</link><pubDate>' + poke.email.utils.formatdate() + '</pubDate></item></channel></rss>'
        for i, (titre, n) in enumerate({"Pokémon 30 ans : tirage au sort UPC à la Fnac": 1, "Pokémon : nouveau stock de peluches": 0, "Loterie nationale": 0}.items()):
            with mock.patch.object(poke.Client, "get", return_value=x % (titre, i)), mock.patch.object(poke, "envoyer", return_value=True) as e: poke.rumeurs({}, {"nom": "T", "url": "u", "tirages": True}, "12:00")
            self.assertEqual(e.call_count, n, titre)

    def test_upc_reconnues(self):
        for titre, v in {"Pokémon UPC Noctali": "Noctali", "Pokémon TCG Ultra-Premium Collection Day Out": "Mentali", "Pokémon Umbreon ex Ultra Premium Collection": "Noctali", "Pokémon coffret 0196214155336": "Mentali", "Pokémon Collection Ultra Prenium Mentali": "Mentali"}.items():
            p = poke.classer(titre); self.assertIsNotNone(p, titre); self.assertEqual((p["type"], poke.version(titre)), ("UPC 30 ans", v), titre)
        for titre in ("Pokémon UPC Noctali japonais", "Pokémon Umbreon peluche", "Pokémon Coffret Noctali ex", "Pokémon UPC Noctali 30 ans protection acrylique", "Pokémon 30th UPC Night accessories only"):
            p = poke.classer(titre); self.assertTrue(p is None or p["type"] != "UPC 30 ans", titre)

    def test_langue(self):
        etat = {}; cas = {"Pokémon 30e Anniversaire UPC Noctali en français": "français", "Pokémon 30th Celebration Ultra Premium Collection Night": "anglais", "UPC EN Nuit Noctali – Pokemon 30 ans": "anglais", "Collection Ultra-Premium 30ᵉ Anniversaire Pokémon Mentali 🇫🇷": "français"}
        for i, titre in enumerate(cas): poke.traiter(etat, B, [self.F(titre, 300, f"p{i}")], "12:00")
        self.assertEqual([s["langue"] for s in etat["offres"].values()], list(cas.values()))
        self.assertNotIn("anglais", etat["offres"]["https://t/p0"]["infos"])

    def test_bouton_fait_foi(self):
        en_stock = LD.replace("55,99", "275") % ("InStock", "T")
        rupture = en_stock + "<h1>UPC</h1><button type='button'><span>1</span></button><button disabled><span>Rupture de stock</span></button><button>Ajouter</button><button>Ajouter au panier</button>"
        self.assertTrue(poke.lire_fiche(en_stock, "u")["stock"]); self.assertFalse(poke.lire_fiche(rupture, "u")["stock"])
        self.assertTrue(poke.lire_fiche(en_stock + "<h1>UPC</h1><button>Ajouter au panier</button><h2>Autres</h2><button>Épuisé</button>", "u")["stock"])
        etat = {}; o = self.F("Pokémon UPC 30 ans", 275, "u"); poke.FILE.clear()
        with mock.patch.object(poke.Client, "get", return_value=rupture), mock.patch.object(poke, "envoyer", return_value=True) as e:
            poke.traiter(etat, B, [o], "12:00"); poke.vider_file(etat); poke.traiter(etat, B, [o], "12:05"); poke.vider_file(etat)
        self.assertEqual(e.call_count, 0); s = etat["offres"]["https://t/u"]; self.assertFalse(s["stock"]); self.assertEqual(poke.upc_en_stock(etat), [])
        poke.FILE.clear(); poke.traiter(etat, B, [{**o, "frais": True}], "12:07"); self.assertEqual(len(poke.upc_en_stock(etat)), 1)      # vrai retour lu sur la fiche

    def test_upc_classement(self):
        etat = {}; poke.FILE.clear()
        with mock.patch.object(poke, "envoyer", return_value=True) as e, mock.patch.object(poke, "verifier", return_value=True):
            poke.traiter(etat, B, [self.F("Pokémon UPC Noctali 30 ans", p, f"u{p}") for p in (310, 320, 330, 340, 350, 360)], "12:00"); poke.vider_file(etat)
            self.assertEqual(e.call_count, 4); self.assertIn("La moins chère", e.call_args_list[0][0][0]); self.assertIn("1re : ", e.call_args_list[1][0][0])
            self.assertEqual(len(etat["resume"]), 2); e.reset_mock(); poke.envoyer_upc(etat, "noctali fr")
        self.assertIn("UPC 30 ans en stock (6)", e.call_args[0][0]); self.assertLess(e.call_args[0][0].index("316 €"), e.call_args[0][0].index("366 €"))

    def test_arnaques(self):
        etat = {}
        with mock.patch.object(poke.Client, "get", return_value='<a href="https://pokescam.com/arnaques/faux-site-com/">x</a>'): poke.lire_arnaques(etat); poke.lire_arnaques(etat)
        self.assertEqual(etat["arnaques"]["sites"], ["faux-site-com"]); o = {**self.F("Pokémon UPC 30 ans", 230, "u"), "url": "https://www.faux-site.com/upc"}
        self.assertEqual(self.passage(etat, o), 0); self.assertEqual(etat.get("offres"), {})

    def test_restock_upc_chaque_tour(self):
        cat = "".join(f"- [Lot de 6 boosters (bundle) Foudre Noire](https://restock-collector.com/pokemon/bundle/x{i}/): s\n" for i in range(9)) + "- [Coffret Collection Ultra-Premium (UPC) Noctali-ex 30e Anniversaire](https://restock-collector.com/pokemon/coffret/30e-anniversaire-ultra-premium-noctali/): s\n"
        vus, mem, b = [], {}, {"nom": "RC", "comparateur": True, "restock": "https://restock-collector.com/llms-full.txt", "max_fiches": 4}
        with mock.patch.object(poke.Client, "get", side_effect=lambda u: vus.append(u) or cat): [poke.visiter(b, mem) for _ in range(3)]
        self.assertEqual(sum("noctali" in u for u in vus), 3); self.assertEqual(len({u for u in vus if "/x" in u}), 9)


class Boutons(unittest.TestCase):
    def test_indisponible_sans_bouton(self):
        self.assertTrue(poke.bouton_rupture("<h1>UPC</h1><p>399,90 €</p><div>Produit temporairement indisponible <a>Prévenez-moi du prochain réassort</a></div>"))
        self.assertFalse(poke.bouton_rupture("<h1>UPC</h1><a>Ajouter au panier</a><div>Produit temporairement indisponible</div>"))

    def test_bouton_cache(self):
        rupture = '<h1>UPC</h1><button class="btn d-none in-stock">Ajouter au panier</button><span class="out-stock ">Produit temporairement indisponible <a>Prévenez-moi du prochain réassort</a></span>'
        dispo = '<h1>UPC</h1><button class="btn in-stock">Ajouter au panier</button><span class="out-stock d-none">Produit temporairement indisponible</span>'
        self.assertTrue(poke.bouton_rupture(rupture)); self.assertFalse(poke.bouton_rupture(dispo))

    def test_bouton_grise(self):
        import re
        n = re.match(r"(\d+)", "184744"); motif = 'btn-add-to-cart[^>]*data-pid="ID"'
        self.assertTrue(poke.bouton_actif('<a class="btn btn-add-to-cart" data-pid="184744">', motif, n))
        self.assertFalse(poke.bouton_actif('<a class="btn btn-add-to-cart" data-pid="184744" aria-disabled="true">', motif, n))
        self.assertFalse(poke.bouton_actif('<a class="btn disabled btn-add-to-cart" data-pid="184744">', motif, n))


class Shopify(unittest.TestCase):
    def tearDown(self): poke.Frein.refus, poke.Frein.coupe = 0, False

    def test_coupe_circuit(self):
        cl, n = poke.Client({"plateforme": "shopify", "robots": {"https://s": {"t": poke.time.time(), "regles": [], "plans": []}}}), []
        def http(*a, **k): n.append(1); raise poke.Bloque("HTTP 429", 1200)
        with mock.patch.object(poke, "http", http), mock.patch.object(poke, "PAUSE", 0):
            for _ in range(6):
                with self.assertRaises(poke.Bloque): cl.get("https://s/products.json")
        self.assertEqual(len(n), 3)      # les suivantes ne sont pas contactées
        e = {}; poke.bilan_shopify(e, True); self.assertEqual(e["shopify"]["pause"], 1800)
        poke.bilan_shopify(e, True); self.assertEqual(e["shopify"]["pause"], 3600)
        poke.Frein.coupe = False; poke.bilan_shopify(e, True); self.assertEqual(e["shopify"]["pause"], 0)

    def test_rien_de_nouveau(self):
        e = {"sante": {"a": {"statut": "ok"}, "b": {"statut": "bloquée"}}}
        class D(poke.dt.datetime):
            @classmethod
            def now(cls, tz=None): return cls(2026, 12, 27, 19, 5, tzinfo=tz)
        with mock.patch.object(poke.dt, "datetime", D), mock.patch.object(poke, "envoyer", return_value=True) as v:
            poke.resume_du_jour(e); poke.resume_du_jour(e)
        self.assertEqual(v.call_count, 1); self.assertIn("1 sur 2", v.call_args[0][0])


class Recherche(unittest.TestCase):
    def test_plan_du_site(self):
        pages = {"https://x/sm.xml": "<sitemapindex><loc>https://x/blog.xml</loc><loc>https://x/product.xml</loc></sitemapindex>",
                 "https://x/product.xml": "<urlset><loc>https://x/p/pokemon-30-ans-upc-noctali</loc><loc>https://x/p/magic-booster</loc><loc><![CDATA[https://x/p/coffret-ultra-premium-mentali-30-ans]]></loc></urlset>"}
        lus = []
        def http(u, **k):
            lus.append(u)
            return "User-agent: *\nSitemap: https://x/sm.xml" if u.endswith("robots.txt") else pages[u]
        mem = {}
        with mock.patch.object(poke, "http", side_effect=http), mock.patch.object(poke, "PAUSE", 0): poke.plan_du_site(poke.Client(mem), {"auto": "https://x"}, mem)
        self.assertEqual(mem["fiches"], ["https://x/p/pokemon-30-ans-upc-noctali", "https://x/p/coffret-ultra-premium-mentali-30-ans"])
        self.assertEqual(mem["plan_upc"], 2); self.assertNotIn("https://x/blog.xml", lus)

    def test_woo_lent(self):
        un = '[{"name": "Pokémon UPC Noctali 30 ans", "permalink": "https://w/a", "is_in_stock": false, "prices": {"price": "25990"}}]'
        with mock.patch.object(poke.Client, "get", side_effect=[un, TimeoutError("x")]): self.assertEqual(poke.api_woo(poke.Client({}), "https://w")[0]["prix"], 259.9)
        with mock.patch.object(poke.Client, "get", side_effect=TimeoutError("x")), self.assertRaises(TimeoutError): poke.api_woo(poke.Client({}), "https://w")

    def test_retrait(self):
        page = (LD % ("InStock", "T")) + "<h1>UPC</h1><h3>Pas de livraison pour cet article. Click & collect uniquement.</h3>"
        self.assertTrue(poke.lire_fiche(page, "u")["retrait"])
        etat = {}
        with mock.patch.object(poke, "envoyer") as e: poke.FILE.clear(); poke.traiter(etat, B, [poke.lire_fiche(page, "https://t/a")], "x"); poke.vider_file(etat); e.assert_not_called()
        self.assertTrue(etat["offres"]["https://t/a"]["ecarte"])
        self.assertNotIn("retrait", poke.lire_fiche((LD % ("InStock", "T")) + "<h1>UPC</h1>Livraison offerte ou retrait en boutique", "u"))

    def test_texte(self):
        o = poke.lire_texte("<h1>Pokémon UPC Umbreon</h1><b>379.00 €</b><strong>In stock</strong> ... sold out", "u")
        self.assertEqual((o["prix"], o["stock"]), (379.0, True))
        self.assertIs(poke.lire_texte("<h1>x</h1>349,00 € Rupture de stock <a>Ajouter au panier</a>", "u")["stock"], False)
        self.assertIsNone(poke.lire_texte("<h1>x</h1>bonjour", "u"))

    def test_contact(self):
        o = lambda px, stock, **k: {"type": "UPC 30 ans", "titre": "UPC Noctali 30 ans", "via": k.pop("via", "VCollect"), "prix": px, "stock": stock, "t": time.time(), **k}
        etat = {"offres": {"https://vcollect.fr/a": o(259.9, False), "https://tcgo.fr/b": o(229.9, False, via="TCGO"), "https://c.fr/c": o(500, False, via="Hikaru"), "https://chococards.be/d": o(299.99, True, via="Chococards", ecarte=True), "https://nexthobby.fr/e": o(324.9, True, via="Next Hobby")}}
        self.assertEqual(list(poke.a_contacter(etat)), ["TCGO", "VCollect", "Chococards"])
        self.assertEqual(poke.a_contacter(etat, "mentali"), {})
        with mock.patch.object(poke, "envoyer") as e: poke.envoyer_contacts(etat)
        self.assertIn("instagram.com/tcgo.fr/", e.call_args[0][0]); self.assertLess(len(e.call_args[0][0]), 4096)

    def test_boutique_cle_illisible(self):
        etat = {"offres": {"https://nexthobby.fr/e": {"type": "UPC 30 ans", "titre": "UPC", "boutique": "Next Hobby", "via": "Next Hobby", "prix": 324.9, "stock": True, "vu": "23/12 09:39:35", "t": time.time() - 9000}}}
        with mock.patch.object(poke, "envoyer") as e: poke.envoyer_upc(etat)
        self.assertIn("À vérifier toi-même", e.call_args[0][0])

    def test_precommande_lointaine(self):
        etat, o = {}, {"titre": "PRÉCOMMANDE – RESTOCK LE 26 JUILLET 2027 – Pokémon – UPC Noctali-ex 30ᵉ Anniversaire", "url": "https://t/x", "stock": True, "dispo": "", "prix": 199.99, "vendeur": None}
        poke.FILE.clear(); poke.traiter(etat, B, [o], "x"); poke.FILE.clear()
        self.assertIn("livrée vers le 26 juillet 2027", etat["offres"]["https://t/x"]["infos"])
        with mock.patch.object(poke, "envoyer") as e: poke.envoyer_upc(etat)
        self.assertIn("⏳ 26 juillet 2027", e.call_args[0][0])

    def test_parametre_adresse(self):
        etat = {}
        poke.traiter(etat, B, [{"titre": "Pokemon 30th Celebration Ultra-Premium Collection Night", "url": "https://t/index.php?kat=single&a=1", "stock": True, "dispo": "", "prix": 349.0, "vendeur": None}], "x"); poke.FILE.clear()
        self.assertEqual(len(etat["offres"]), 1)

    def test_insta(self):
        mem = {"robots": {"https://x": {"t": time.time(), "regles": [], "plans": []}}}
        with mock.patch.object(poke, "http", return_value='<a href="https://www.instagram.com/shopify/"><a href="https://www.instagram.com/ma.boutique/?hl=fr">'), mock.patch.object(poke, "PAUSE", 0): poke.Client(mem).get("https://x/a")
        self.assertEqual(mem["insta"], "ma.boutique")

if __name__ == "__main__": unittest.main()
