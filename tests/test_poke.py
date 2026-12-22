import os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import poke

LD = '<title>x</title><script type="application/ld+json">{"@type":"Product","name":"Pokémon 30ᵉ Anniversaire : Coffret Dresseur d’élite","offers":{"price":"55,99","availability":"https://schema.org/%s","seller":{"name":"%s"}}}</script>'
B = {"nom": "Test"}

class T(unittest.TestCase):
    def test_classer(self):
        c = lambda t: (poke.classer(t) or {}).get("type")
        self.assertEqual(c("Pokémon 30ᵉ Anniversaire Coffret Dresseur d'Élite"), "ETB 30 ans")
        self.assertEqual(c("Pokémon - Bundle 6 Boosters 30ème Anniversaire"), "Bundle 30 ans")
        self.assertEqual(c("Coffret Collection Ultra-Premium Pokémon 30 ans Soirée"), "UPC 30 ans")
        self.assertEqual(c("Pokémon Évolutions Prismatiques ETB"), "ETB série recherchée")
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
            poke.traiter(etat, b, [o], "12:00"); return e.call_count

    def test_alertes(self):
        etat, oui, non = {}, poke.lire_fiche(LD % ("InStock", "Test"), "https://t/a"), poke.lire_fiche(LD % ("OutOfStock", "Test"), "https://t/a")
        self.assertEqual(self.passage(etat, non), 0)
        self.assertEqual(self.passage(etat, oui), 1)
        self.assertEqual(self.passage(etat, oui), 0)
        self.passage(etat, non); etat["offres"]["https://t/a"]["alerte"] = time.time() - 3600
        self.assertEqual(self.passage(etat, oui), 1)
        self.assertEqual(self.passage({}, dict(oui, prix=129.9)), 0)
        self.assertEqual(self.passage({}, oui, {"nom": "Fnac", "marketplace": True}), 0)

    def test_echec_envoi_reessaye(self):
        etat, o = {}, poke.lire_fiche(LD % ("InStock", "Test"), "https://t/a")
        with mock.patch.object(poke, "envoyer", return_value=False): poke.traiter(etat, B, [o], "12:00")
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

if __name__ == "__main__": unittest.main()
