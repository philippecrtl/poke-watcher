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
        with mock.patch.object(poke, "envoyer", return_value=True) as e:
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
        with mock.patch.object(poke, "envoyer", return_value=False): poke.FILE.clear(); poke.traiter(etat, B, [o], "12:00"); poke.vider_file(etat)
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
        with mock.patch.object(poke, "envoyer", return_value=True) as e:
            poke.FILE.clear(); etat = {}; poke.traiter(etat, B, o, "12:00"); poke.vider_file(etat); poke.envoyer_top(etat)
        self.assertEqual(e.call_count, 2)
        for appel in e.call_args_list:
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
        etat = {}; self.assertEqual(self.passage(etat, f), 1); self.assertIn("japonais", etat["offres"]["https://t/j"]["infos"])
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

if __name__ == "__main__": unittest.main()
