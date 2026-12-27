#!/usr/bin/env python3
"""poke-watcher : surveille des fiches produits Pokémon et alerte sur Telegram.
Ne contourne aucune protection : robots.txt respecté, pause d'une heure si un site bloque."""
import concurrent.futures as cf, datetime as dt, email.utils, hashlib, html, json, os, re, sys, threading, time, zlib
import unicodedata, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

UA = "poke-watcher/1.0 (veille personnelle de stock)"
PARIS = ZoneInfo("Europe/Paris")
MAX_FICHES, PAUSE, BUDGET = 6, 1.0, 26      # par boutique et par passage
CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")))
DRAPEAU = {"BE": "🇧🇪", "LU": "🇱🇺", "CH": "🇨🇭", "NL": "🇳🇱", "DE": "🇩🇪", "IT": "🇮🇹", "ES": "🇪🇸", "PT": "🇵🇹", "IE": "🇮🇪", "FI": "🇫🇮", "UE": "🇪🇺"}
CHF = [1.07]                                # repli ; remplacé chaque jour par le taux de la BCE


class Bloque(Exception): pass
class Interdit(Exception): pass


def norm(s):
    s = unicodedata.normalize("NFKD", re.sub("[\u2019\u2018\u2013\u2014]", " ", html.unescape(s or ""))).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def a_mot(texte, mot):
    return re.search(rf"\b{re.escape(mot)}s?\b", texte) is not None


JAPONAIS = r"\b(japonais\w*|japanese|japan|japans|jap|jpn?|japanisch\w*|japones\w*|giapponese)\b"
ABIME = r"\babime|\bdefaut|\bdescell|\bdamaged?\b|\bdented\b|imperfect|beschadigt|danificad|danneggiat|\bopened box"
SANS_BLISTER = r"\bno shrink|\bsans (blister|cello|shrink|scelle)|\bpas scelle|\bunsealed|\bohne folie|\bwithout shrink"
EXCLURE_JAPON = [m for m in CFG["exclure"] if not re.search(JAPONAIS, m) and m not in ("m6a", "sv2a", "code", "codes")] + ["case", "carton", "coreenne", "deluxe", "lot de", "francais", "anglais"]


def classer_japon(titre, boutique_japon=False):
    """Displays japonais : règle de la série, avec un prix repère du marché."""
    t = norm(titre)
    if re.search(r"🇨🇳|🇰🇷", titre) or "pokemon" not in t: return None
    if not (re.search(r"\bdisplays?\b|booster ?box|\b(20|30) boosters\b", t)): return None
    if not (boutique_japon or "🇯🇵" in titre or re.search(JAPONAIS, t)): return None
    if any(a_mot(t, m) for m in EXCLURE_JAPON): return None
    for x in CFG.get("japon", []):
        if any(a_mot(t, m) for m in x["mots"]): return {"type": f"Japon {x['nom']}", "serie": "japon", "retail": x["repere"]}
    return None


UPC30 = r"noctali|mentali|umbreon|espeon|\b(day|night) out\b|\b(soiree|journee)\b"
EAN_UPC = r"1962141(55336|55398|44903|55329)"        # Mentali FR, Noctali FR, Noctali EN, Mentali EN


def est_upc30(t):
    """Certaines boutiques écrivent « UPC Noctali » ou seulement le code-barres, sans « 30 ans »."""
    return re.search(EAN_UPC, t) is not None or re.search(r"\bupc\b|ultra pre(m|n)ium", t) is not None and re.search(UPC30, t) is not None


def version(titre):
    """Noctali / Mentali d'après le titre d'une UPC 30 ans."""
    t = norm(titre)
    n, m = re.search(r"noctali|umbreon|\bnight\b|\bnuit\b|\bsoiree\b|55398|44903", t), re.search(r"mentali|espeon|\bday\b|\bjour(nee)?\b|55336|55329", t)
    return "Noctali ou Mentali" if n and m else "Noctali" if n else "Mentali" if m else ""


def classer(titre):
    """Renvoie la règle du produit, ou None s'il ne nous intéresse pas."""
    t = norm(titre)
    if re.search(r"🇨🇳|🇯🇵|🇰🇷|🇩🇪|🇮🇹|🇪🇸|\b\d{3} ?/ ?\d{3}\b|[\[(](?:DE|GER|IT|ITA|ES|ESP|SPA|NL|PT|JP|JPN|KR|KOR|CN|CHN)[\])]", titre): return None      # autres langues, cartes à l'unité
    if a_mot(t, "display") and re.search(r"\bmini (tin|boite)s?\b", t): return None      # lots de Mini Tins
    if "pokemon" not in t or any(a_mot(t, m) for m in CFG["exclure"]):
        return None
    trente = re.search(r"\b30 ?(ans|e|eme|th|o|years|anniversary|aniversario|anniversario)\b", t) is not None or est_upc30(t)
    for p in CFG["produits"]:
        if p["serie"] == "30 ans" and not trente: continue
        if p["serie"] == "recherchee" and not any(a_mot(t, s) for s in CFG["series"]): continue
        if any(a_mot(t, m) for m in p["mots"]) or p["type"] == "UPC 30 ans" and est_upc30(t):
            return p
    return None


def libelle(p, titre):
    """Nom du produit, avec sa série quand la règle vaut pour plusieurs."""
    if p["serie"] != "recherchee": return p["type"]
    return f"{p['type']} {next((n for s, n in CFG['series'].items() if a_mot(norm(titre), s)), '')}".strip()


def prix(v):
    if isinstance(v, (int, float)): return float(v)
    m = re.search(r"\d+(?:[.,]\d+)?", re.sub(r"[\s\u00a0\u202f]", "", str(v or "")))
    return float(m.group().replace(",", ".")) if m else None


def http(url, timeout=10, vide_ok=False):
    url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            brut = r.read(12_000_000)
            if brut[:2] == b"\x1f\x8b": brut = zlib.decompressobj(31).decompress(brut, 40_000_000)      # plans de site compressés
            corps = brut.decode(r.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429, 503): raise Bloque(f"HTTP {e.code}", 1200 if e.code == 429 else 3600)
        raise
    if not corps.strip() and not vide_ok: raise Bloque("page vide renvoyée au robot")
    if len(corps) < 30000 and re.search(r"captcha|datadome|incapsula|cf-challenge|just a moment|access denied", corps, re.I):
        raise Bloque("page anti-robot")
    return corps


def regles_robots(txt):
    """Règles qui nous concernent : groupe « poke-watcher » s'il existe, sinon « * »."""
    groupes, agents, dernier = {}, [], None
    for l in txt.splitlines():
        cle, _, val = l.split("#")[0].partition(":")
        cle, val = cle.strip().lower(), val.strip()
        if cle == "user-agent":
            if dernier != "user-agent": agents = []
            agents.append(val.lower())
            groupes.setdefault(val.lower(), [])
        elif cle in ("allow", "disallow") and val:
            for x in agents: groupes[x].append([cle == "allow", val])
        elif not cle: continue
        dernier = cle
    return groupes.get("poke-watcher", groupes.get("*", []))[:400]


SHOPIFY, SHOPIFY_PAR_TOUR, ECART_SHOPIFY = threading.Lock(), 10, 2


class Frein:
    """Limite Shopify commune à toutes les boutiques : après 3 refus 429 dans un même tour, on n'en contacte plus aucune, et la pause double à chaque rechute (30 min à 4 h)."""
    refus, coupe = 0, False

    @classmethod
    def noter(cls):
        cls.refus += 1
        if cls.refus >= 3: cls.coupe = True


def bilan_shopify(etat, lues):
    p = etat.setdefault("shopify", {})
    if Frein.coupe:
        p["pause"] = min(14400, max(1800, 2 * p.get("pause", 0))); p["reprise"] = time.time() + p["pause"]
    elif lues: p["pause"] = 0


PAS_UN_COMPTE = {"shopify", "explore", "accounts", "reel", "reels", "stories", "sharer", "prestashop", "instagram", "embed.js", "www", "p", "tv"}


class Client:
    """Un client par boutique : robots.txt, pause entre requêtes, budget de temps."""
    def __init__(self, mem):
        self.mem, self.debut = mem, time.time()

    def robots(self, url):
        p = urllib.parse.urlsplit(url)
        base, chemin = f"{p.scheme}://{p.netloc}", p.path + (f"?{p.query}" if p.query else "") or "/"
        c = self.mem.setdefault("robots", {}).get(base)
        if not c or "plans" not in c or time.time() - c["t"] > 86400:
            try: txt = http(base + "/robots.txt", vide_ok=True)
            except urllib.error.HTTPError as e:
                if e.code >= 500: raise
                txt = ""
            c = self.mem["robots"][base] = {"t": time.time(), "regles": regles_robots(txt), "plans": re.findall(r"(?im)^\s*sitemap:\s*(https?://\S+)", txt)[:5]}
        meilleur = (0, True)
        for ok, motif in c["regles"]:
            if re.match(re.escape(motif).replace(r"\*", ".*").replace(r"\$", "$"), chemin):
                meilleur = max(meilleur, (len(motif), ok))
        return meilleur[1]

    def reste(self): return BUDGET - (time.time() - self.debut)

    def get(self, url):
        if self.reste() < 3: raise TimeoutError("budget de temps dépassé")
        if not self.robots(url): raise Interdit("robots.txt")
        if re.search(r"/(products|collections)\.json", url):   # limite commune à toutes les boutiques Shopify
            t = time.time()
            with SHOPIFY: time.sleep(0 if Frein.coupe else ECART_SHOPIFY)
            self.debut += time.time() - t
            if Frein.coupe: raise Bloque("limite Shopify", 1200)
        time.sleep(PAUSE)
        try: page = http(url, timeout=max(3, min(10, self.reste())))
        except Bloque as e:
            if "429" in str(e.args[0]) and self.mem.get("plateforme") == "shopify": Frein.noter()
            raise
        if "insta" not in self.mem:
            nom = next((n for n in re.findall(r"instagram\.com/([A-Za-z0-9_.]{3,30})/?[\"'?]", page) if n.lower() not in PAS_UN_COMPTE), None)
            if nom: self.mem["insta"] = nom
        return page


def ld_objets(page):
    for bloc in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try: pile = [json.loads(bloc.strip(), strict=False)]
        except ValueError: continue
        while pile:
            o = pile.pop()
            if isinstance(o, list): pile.extend(o)
            elif isinstance(o, dict):
                yield o
                pile.extend(v for v in o.values() if isinstance(v, (dict, list)))


def meta(page, nom):
    for tag in re.findall(r"<meta[^>]+>", page, re.I):
        if re.search(rf"""(?:property|name|itemprop)=["']{re.escape(nom)}["']""", tag, re.I):
            m = re.search(r"""content=["']([^"']*)""", tag, re.I)
            if m: return html.unescape(m.group(1))


HORS_LIGNE = r"^(produit )?(en )?(rupture( de stock)?|epuise|indisponible|sold out|out of stock|uitverkocht|niet op voorraad|ausverkauft|non disponible)$"
ACHETER = r"ajouter au (panier|chariot)|add to (cart|basket|bag)|(in|aan) (de |het |mijn )?(winkel(wagen|mand)|warenkorb)|toevoegen aan|precommander|pre ?order|acheter"


def bouton_rupture(page):
    """Vrai si le premier bouton d'achat après le titre dit « rupture » : certains catalogues se disent en stock alors que la fiche ne vend rien."""
    corps = re.sub(r"<(script|style|template)\b.*?</\1>", " ", page, flags=re.S | re.I)
    # Boutons et mentions présents dans le code mais masqués (Bootstrap « d-none ») : invisibles pour le client, donc ignorés.
    corps = re.sub(r"<(button|span)\b[^>]*class=[\"'][^\"']*\bd-none\b(?!-)[^>]*>.*?</\1>", " ", corps, flags=re.S | re.I)
    h1 = re.search(r"</h1>", corps, re.I)
    for b in re.findall(r"<button\b[^>]*>(.*?)</button>", corps[h1.end():] if h1 else corps, re.S | re.I):
        t = norm(re.sub(r"<[^>]+>", " ", b))
        if re.search(HORS_LIGNE, t): return True
        if re.search(ACHETER, t): return False
    # Pas de bouton d'achat : la phrase « temporairement indisponible » près du titre suffit.
    texte = norm(re.sub(r"<[^>]+>", " ", corps[h1.end():h1.end() + 30000])) if h1 else ""
    non, oui = re.search(r"produit temporairement indisponible|prevenez moi du prochain reassort", texte), re.search(r"ajouter au panier|add to cart", texte)
    return bool(non and (not oui or non.start() < oui.start()))


def lire_texte(page, url):
    """Réglage « texte » : fiche sans données structurées, lue comme un client la voit (premier prix et première mention de stock après le titre)."""
    corps = re.sub(r"<(script|style|template)\b.*?</\1>", " ", page, flags=re.S | re.I)
    h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", corps, re.S | re.I)
    if not h1: return None
    brut = html.unescape(re.sub(r"<[^>]+>", " ", corps[h1.end():h1.end() + 25000]))
    px = re.search(r"(\d[\d \u00a0\u202f]{0,6}(?:[.,]\d{2}))\s*(?:€|EUR)|€\s*(\d+(?:[.,]\d{2}))", brut)
    t = norm(brut)
    non = re.search(r"rupture|epuise|indisponible|out of stock|sold out|uitverkocht|not available|loppu|ei varastossa", t)
    oui = re.search(r"\bin stock|\ben stock|op voorraad|saatavuus heti|availability (now|immediate)|ajouter au panier|add to cart|lisaa (ostos)?koriin", t)
    if not px or not (oui or non): return None
    return {"titre": html.unescape(re.sub(r"<[^>]+>", " ", h1[1])).strip(), "url": url, "stock": bool(oui and (not non or oui.start() < non.start())), "dispo": "", "prix": prix(px[1] or px[2]), "vendeur": None}


def bouton_actif(page, motif, num):
    """Vrai si le bouton d'achat du produit existe et n'est pas grisé."""
    if not num: return False
    for m in re.finditer(motif.replace("ID", num.group(1)), page):
        balise = page[page.rfind("<", 0, m.start()):(page.find(">", m.end()) + 1) or None]
        return not re.search(r"\bdisabled\b", balise)
    return False


RETRAIT = r"pas de livraison pour cet article|click (and |et )?collect uniquement|retrait (en )?(magasin|boutique) uniquement|uniquement (disponible )?en (magasin|boutique)|pas de vente en ligne|alleen afhalen"


def lire_fiche(page, url):
    o = lire_donnees(page, url)
    if o["stock"] and bouton_rupture(page): o.update(stock=False, dispo="outofstock")
    h1 = page.find("</h1>")
    if h1 > 0 and re.search(RETRAIT, norm(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page[h1:h1 + 40000], flags=re.S | re.I)))): o["retrait"] = True
    return o


def lire_donnees(page, url):
    """Offre lue sur une fiche. stock = True/False, ou None si illisible."""
    titre = meta(page, "og:title") or html.unescape((re.findall(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or [""])[0]).strip()
    for o in ld_objets(page):
        t = o.get("@type")
        if "Product" not in (t if isinstance(t, list) else [t]): continue
        offres = o.get("offers") or []
        offres = offres if isinstance(offres, list) else [offres]
        plates = []
        for f in offres:
            if isinstance(f, dict):
                sous = f.get("offers")
                plates += (sous if isinstance(sous, list) else [sous]) if sous else [f]
        vues = []
        for f in plates:
            if not isinstance(f, dict): continue
            dispo = str(f.get("availability") or "").rsplit("/", 1)[-1].lower()
            stock = None if not dispo else dispo in ("instock", "limitedavailability", "onlineonly", "instoreonly", "preorder", "presale")
            spec = f.get("priceSpecification") or {}
            spec = spec[0] if isinstance(spec, list) and spec else spec
            vend = f.get("seller")
            vues.append({"titre": o.get("name") or titre, "url": url, "stock": stock, "dispo": dispo,
                         "prix_max": prix(f.get("highPrice")),
                         "prix": prix(f.get("price") or f.get("lowPrice") or (spec.get("price") if isinstance(spec, dict) else None)),
                         "vendeur": vend.get("name") if isinstance(vend, dict) else None,
                         "devise": f.get("priceCurrency") or (spec.get("priceCurrency") if isinstance(spec, dict) else None)})
        if vues:
            return min(vues, key=lambda v: (v["stock"] is not True, v["prix"] or 1e9))
    dispo = (meta(page, "product:availability") or meta(page, "og:availability") or "").lower().replace(" ", "")
    m = re.search(r"""itemprop=["']availability["'][^>]*(?:href|content)=["'][^"']*?(\w+)["']""", page, re.I)
    if not dispo and m: dispo = m.group(1).lower()
    p = meta(page, "product:price:amount") or meta(page, "og:price:amount") or meta(page, "price")
    stock = None if not dispo else dispo in ("instock", "available", "preorder", "limitedavailability")
    return {"titre": titre, "url": url, "stock": stock, "dispo": dispo, "prix": prix(p), "vendeur": None}


def liens(page, base):
    hote = urllib.parse.urlsplit(base).netloc
    for href, texte in re.findall(r"""<a\b[^>]*?\bhref=["']?([^"'#\s>]+)[^>]*>(.*?)</a>""", page, re.S | re.I):
        u = urllib.parse.urljoin(base, html.unescape(href)).split("#")[0]
        if urllib.parse.urlsplit(u).netloc == hote:
            yield u, re.sub(r"<[^>]+>", " ", texte)


def decouvrir(cl, b, mem):
    """Une fois par heure : cherche de nouvelles fiches dans les pages Pokémon de la boutique."""
    if time.time() - mem.get("decouverte", 0) < (600 if b.get("listes") else 3600): return
    listes = list(b.get("listes", []))
    if b.get("accueil"):
        if not mem.get("listes"):
            vus = {}
            for u, t in liens(cl.get(b["accueil"]), b["accueil"]):
                if "pokemon" in norm(t + " " + u): vus.setdefault(u.split("?")[0], 1)
            rang = lambda u: next((i for i, m in enumerate((r"\b30 ?(ans|e|eme|th)|anniversaire", r"coffret|etb|scelle", r"display|booster|bundle")) if re.search(m, norm(u))), 9)
            mem["listes"] = sorted((u for u in vus if not re.search(r"\.(jpg|png|webp|svg)$", u)), key=lambda u: (rang(u), len(u)))[:3]
        listes += mem["listes"]
    trouvees = mem.setdefault("fiches", [])
    for liste in listes[:3]:
        try: page = cl.get(liste)
        except (Interdit, urllib.error.HTTPError): continue
        mem["catalogue"] = time.time()
        for u, t in liens(page, liste):
            chemin = urllib.parse.unquote(urllib.parse.urlsplit(u).path)
            if b.get("filtre", "") in u and u not in trouvees and u not in listes and u not in b.get("fiches", []) and (classer(t) or classer("pokemon " + chemin if "pokemon" in norm(liste) else chemin)):
                trouvees.append(u)
    mem["fiches"] = trouvees[-30:]
    mem["decouverte"] = time.time()


def plan_du_site(cl, b, mem):
    """Deux fois par jour : retrouve les fiches dans le plan du site (sitemap), que beaucoup de boutiques publient pour les robots."""
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(b["auto"]))
    cl.robots(base + "/")
    pile, lus, upc, autres = list(mem["robots"][base].get("plans") or [base + "/sitemap.xml"]), 0, [], []
    mem["plan"] = time.time()
    while pile and lus < 6 and cl.reste() > 5:
        try: page = cl.get(pile.pop(0))
        except (Interdit, urllib.error.HTTPError): continue
        lus += 1
        locs = [html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", x)).strip() for x in re.findall(r"<loc>\s*(.*?)\s*</loc>", page, re.S)]
        if "<sitemapindex" in page:
            utiles = [x for x in locs if not re.search(r"image|blog|post|page|categor|collection|tag|author|manufacturer|cms|[/_-](en|de|nl|es|it)[/_.-]", x, re.I)] or locs
            pile = sorted(utiles, key=lambda x: not re.search(r"produ[ck]t|produit|pokemon|shop", x, re.I))[:6] + pile
            continue
        for u in locs:
            t = norm(urllib.parse.unquote(urllib.parse.urlsplit(u).path))
            if re.search(r"\.(jpe?g|png|webp|gif|svg|pdf)$", u, re.I): continue
            if hote(u) != hote(base) or re.search(r"/(nl|de|es|it|pl)(-\w\w)?/", u, re.I) and re.search(r"/(fr|en)(-\w\w)?/", page[:200000], re.I) or not ("pokemon" in t or est_upc30(t)): continue
            p = classer("pokemon " + t)
            if p: (upc if p["type"] == "UPC 30 ans" else autres).append(u)
    trouvees = list(dict.fromkeys(upc[:10] + autres[-14:]))
    mem["plan_n"], mem["plan_upc"] = len(trouvees), len(upc)
    if trouvees: mem["fiches"] = [u for u in dict.fromkeys(trouvees + mem.get("fiches", [])) if (u in trouvees or "/nl/" not in u) and not re.search(r"\.(jpe?g|png|webp|gif)$", u, re.I)][:30]


def api_woo(cl, base, requetes=None):
    offres = []
    if not requetes:      # l'UPC d'abord ; les autres recherches tournent, pour qu'un site lent finisse par tout donner
        autres = ["pokemon", "anniversaire", "151", "transcendants"]
        k = int(time.time() // 900) % 4
        requetes = ["ultra premium"] + autres[k:] + autres[:k]
    for i, q in enumerate(requetes):
        url = f"{base}/?rest_route=/wc/store/v1/products&per_page=60&search={urllib.parse.quote(q)}"
        try: produits = json.loads(cl.get(url))
        except (TimeoutError, urllib.error.URLError) as e:
            if i and not isinstance(e, urllib.error.HTTPError): break      # site lent : on garde ce qui est déjà lu
            raise
        for p in produits:
            px = p.get("prices") or {}
            rayon = norm(" ".join([p["name"], p.get("permalink") or ""] + [c.get("name", "") for c in (p.get("categories") or []) + (p.get("tags") or [])]))
            if "pokemon" not in rayon: continue            # « bundle 30e anniversaire » existe aussi pour d'autres jeux
            val = prix(px.get("price"))
            fourchette = px.get("price_range") or {}      # options 10, 15 ou 30 boosters : seul le prix le plus haut est sûr d'être celui du display entier
            if fourchette.get("max_amount") and re.search(r"display|\b(20|30|36) boosters", norm(p["name"])): val = prix(fourchette["max_amount"])
            offres.append({"titre": p["name"], "url": p["permalink"], "stock": bool(p.get("is_in_stock")), "dispo": "",
                           "prix": val / 10 ** int(px.get("currency_minor_unit", 2)) if val is not None else None, "vendeur": None,
                           "devise": px.get("currency_code")})
    return offres


PETIT_LOT = r"\b([1-9]|1\d) (x )?boosters?\b|\bboosters? (pack|seul|a l unite)|\bcase\b|\bcarton\b"


def api_shopify(cl, coll):
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(coll))
    offres = []
    for p in json.loads(cl.get(coll + "/products.json?limit=250"))["products"]:
        vs = [v for v in p["variants"] if not re.search(PETIT_LOT, norm(v.get("title")))] or p["variants"]
        vs = sorted(vs, key=lambda v: (not v.get("available"), prix(v["price"])))
        if vs:
            etat_boite = norm(vs[0].get("title"))
            offres.append({"titre": p["title"] + (" (boîte abîmée)" if re.search(ABIME, etat_boite) else " (sans blister)" if re.search(SANS_BLISTER, etat_boite) else ""), "url": f"{base}/products/{p['handle']}", "stock": bool(vs[0].get("available")),
                           "dispo": "", "prix": prix(vs[0]["price"]), "vendeur": None})
    return offres


def api_auto(cl, b, mem):
    """Reconnaît la plateforme de la boutique (Shopify, WooCommerce, autre) puis lit son catalogue."""
    base = b["auto"]
    if time.time() - mem.get("plateforme_t", 0) > 21600 or mem.get("series_v") != [4] + sorted(CFG["series"]):
        mem["plateforme"], mem["collections"] = "liens", []
        try:
            cols = json.loads(cl.get(base + "/collections.json?limit=250"))["collections"]
            mem["plateforme"] = "shopify"
            def rang(x):
                n = norm(x["title"] + " " + x["handle"])
                if re.search(r"coree|korea|chin|one piece|lorcana|magic|yu gi|accessoire|unite|single|gradee|psa", n): return 9
                if re.search(r"japon|japan|\bjap\b|\bjpn?\b", n): return 0 if b.get("japon") else 4
                if re.search(r"abime|destock|damaged|outlet", n): return 0
                return next((i for i, m in enumerate((r"\b30 ?(ans|e|eme|th)|anniversaire", r"\b151\b|prismati|transcendant|foudre noire|flammes? blanche", r"pokemon.*(scell|coffret|etb)|^etb|coffret", r"pokemon")) if re.search(m, n)), 9)
            mem["collections"] = [x["handle"] for x in sorted(cols, key=rang) if rang(x) < 9][:5] or ["all"]
        except (Interdit, urllib.error.HTTPError, ValueError, KeyError, TypeError):
            try:
                if api_woo(cl, base, b.get("requetes")) is not None: mem["plateforme"] = "woo"
            except (Interdit, urllib.error.HTTPError, ValueError, KeyError, TypeError): pass
        mem["plateforme_t"], mem["series_v"] = time.time(), [4] + sorted(CFG["series"])
    if mem["plateforme"] == "woo": return api_woo(cl, base, b.get("requetes"))
    if mem["plateforme"] == "shopify":
        vues, utiles, complet = {}, [], True
        for h in mem["collections"]:
            try:
                neuves = {o["url"]: o for o in api_shopify(cl, f"{base}/collections/{h}") if o["url"] not in vues}
                vues.update(neuves)
                if any(suivi("Pokémon " + o["titre"], b) for o in neuves.values()): utiles.append(h)
            except (Interdit, urllib.error.HTTPError, ValueError, KeyError): continue
            except TimeoutError: complet = False; break
        if complet and utiles: mem["collections"] = utiles      # les autres seront réessayées au prochain inventaire
        return list(vues.values())
    return []


def suivi(titre, b):
    return classer_japon(titre, b.get("japon")) or classer(titre)


def lire_restock(page):
    """Restock Collector : une offre par boutique en stock, avec son prix et son lien direct."""
    h1 = re.sub(r"<[^>]+>", "", (re.findall(r"<h1[^>]*>(.*?)</h1>", page, re.S) or [""])[0])
    offres = []
    for classes, x in re.findall(r'<li class="rc-offre ([^"]*)"(.*?)</li>', page, re.S):
        if "is-stock" not in classes or "is-a-confirmer" in classes: continue
        nom, px = re.search(r'rc-offre__boutique">([^<]*)', x), re.search(r'rc-offre__prix[^>]*>([^<]*)', x)
        lien = re.search(r'class="rc-offre__go" href="([^"]*)"', x)
        if nom and px and lien:
            offres.append({"titre": "Pokémon " + html.unescape(h1).strip(), "url": html.unescape(lien[1]), "stock": True, "dispo": "",
                           "prix": prix(html.unescape(px[1])), "vendeur": None, "boutique": html.unescape(nom[1]).strip()})
    return offres


def visiter_restock(cl, b, mem):
    if time.time() - mem.get("catalogue_t", 0) > 21600 or not mem.get("pages"):
        pages = [u for n, u in re.findall(r"^- \[(.+?)\]\((https://restock-collector\.com/pokemon/[^)\s]+)\)", cl.get(b["restock"]), re.M) if classer("Pokémon " + n)]
        if pages: mem["pages"], mem["catalogue_t"] = list(dict.fromkeys(pages)), time.time()
    pages = mem.get("pages") or []
    fixes = [u for u in pages if re.search(r"30e?-?an.*ultra-premium|ultra-premium.*30", u)]
    pages = [u for u in pages if u not in fixes]
    offres, lues, debut = [], -len(fixes), mem.get("tour", 0) % max(1, len(pages))
    for u in fixes + (pages[debut:] + pages[:debut])[:max(1, b.get("max_fiches", 14) - len(fixes))]:
        try:
            page = cl.get(u)
            offres += lire_restock(page)
            if u in fixes:      # boutiques citées pour l'UPC, même en rupture : celles que je ne lis pas encore vont dans le rapport
                for x in re.findall(r'<li class="rc-offre (.*?)</li>', page, re.S):
                    n, l = re.search(r'rc-offre__boutique">([^<]*)', x), re.search(r'href="(https?://[^"]*)"', x)
                    if n: mem.setdefault("citees", {})[html.unescape(n[1]).strip()] = hote(html.unescape(l[1])) if l else ""
        except TimeoutError: break
        except (Interdit, urllib.error.HTTPError): pass
        lues += 1
    mem["tour"] = debut + max(0, lues)
    lues += len(fixes)
    return ("ok" if lues else "vide"), f"{len(pages) + len(fixes)} produits suivis (dont {len(fixes)} UPC lues à chaque tour), {lues} pages lues ce tour, {len(offres)} offres en stock", offres


def bloquer(mem, e):
    mem["refus"] = mem.get("refus", 0) + 1 if time.time() - mem.get("bloque_le", 0) < 43200 else 1
    pause = (e.args[1] if len(e.args) > 1 else 3600) * (1 if mem["refus"] <= 3 else 3)      # un site qui refuse plusieurs fois de suite est laissé plus longtemps tranquille
    mem["reprise"], mem["detail"], mem["bloque_le"] = time.time() + pause, str(e.args[0]), time.time()


def a_lire(b, mem):
    """Petites boutiques : toutes les 14 min si elles vendent ce qu'on cherche, sinon toutes les 50 min."""
    return b.get("groupe") != "D" or time.time() - mem.get("visite", 0) >= b.get("rythme", 3000 if mem.get("interesse") == 0 else 840)


def visiter(b, mem):
    """Renvoie (statut, détail, offres)."""
    if mem.get("reprise", 0) > time.time():
        return "bloquée", mem.get("detail", "") + " (en pause)", []
    if not a_lire(b, mem): return None
    mem["visite"] = time.time()
    cl, offres, notes = Client(mem), [], []
    try:
        if b.get("restock"): return visiter_restock(cl, b, mem)
        if b.get("auto"):
            offres = api_auto(cl, b, mem)
            if offres: mem["catalogue"] = time.time()
            if mem["plateforme"] == "liens": b = {**b, "accueil": b["auto"] + "/"}
            else: b = {**b, "fiches": []}
        for cle, api in (("woo", api_woo), ("shopify", api_shopify)):
            if b.get(cle):
                try: offres += api(cl, b[cle])
                except (Interdit, urllib.error.HTTPError, ValueError, KeyError) as e: notes.append(f"{cle}: {e}")
        for u in b.get("toujours", []):      # fiche absente du catalogue public de la boutique
            if any(o["url"] == u for o in offres): continue
            try: offres.append(lire_fiche(cl.get(u), u))
            except (Interdit, TimeoutError, urllib.error.HTTPError): pass
        if not offres:
            try:
                if b.get("auto") and time.time() - mem.get("plan", 0) > 43200: plan_du_site(cl, b, mem)
                else: decouvrir(cl, b, mem)
            except Interdit as e: notes.append(f"découverte: {e}")
            fiches = b.get("fiches", []) + [u for u in mem.get("fiches", []) if u not in b.get("fiches", [])]
            debut = mem.get("tour", 0) % max(1, len(fiches))
            fiches = (fiches[debut:] + fiches[:debut])[:b.get("max_fiches", MAX_FICHES)]
            mem["tour"] = debut + len(fiches)
            for u in fiches:
                try:
                    page = cl.get(u)
                    o = lire_fiche(page, u)
                    if o["stock"] is None and o["prix"] and b.get("bouton"):
                        num = re.search(r"/(\d+)-", u)
                        o["stock"] = bouton_actif(page, b["bouton"], num)
                    if b.get("texte") and (o["stock"] is None or not o["prix"]): o = lire_texte(page, u) or o
                    offres.append(o)
                except Interdit: notes.append("fiche interdite par robots.txt")
                except urllib.error.HTTPError as e:
                    notes.append(f"fiche HTTP {e.code}")
                    if e.code in (404, 410) and u in mem.get("fiches", []): mem["fiches"].remove(u)
                except TimeoutError as e:
                    notes.append(str(e) or "délai dépassé"); break
    except Bloque as e:
        bloquer(mem, e)
        return "bloquée", str(e.args[0]), offres
    except Exception as e:
        return "erreur", f"{type(e).__name__}: {e}"[:120], offres
    note = " ; ".join(dict.fromkeys(notes))
    if b.get("auto") and offres and "plateforme" in mem and mem["plateforme"] != "liens":
        return "ok", f"{mem['plateforme']}, {len(offres)} produits lus", offres
    lues = [o for o in offres if o["stock"] is not None and o["prix"] is not None]
    if lues: return "ok", note, offres
    if not offres and not notes and time.time() - mem.get("catalogue", 0) < 7200:
        return "ok", "catalogue lu, aucun produit recherché en ce moment", offres
    if offres: return "illisible", note or "stock ou prix absent de la page", offres
    return ("interdite" if "robots" in note else "vide"), note or "aucune fiche trouvée", offres


# ---------- Telegram ----------
DIAG = []


def tg(methode, **p):
    jeton = os.environ.get("TELEGRAM_TOKEN", "").strip()
    if not jeton: return None
    req = urllib.request.Request(f"https://api.telegram.org/bot{jeton}/{methode}", json.dumps(p).encode(),
                                 {"Content-Type": "application/json"})
    try:
        for essai in range(4):
            try:
                with urllib.request.urlopen(req, timeout=15) as r: res = json.load(r).get("result")
                break
            except urllib.error.HTTPError: raise
            except urllib.error.URLError:          # connexion ratée : rien n'est parti, on réessaie
                if essai == 3: raise
                time.sleep(2)
        DIAG.append(f"{methode} : ok" + (f", {len(res)} message(s) reçu(s)" if isinstance(res, list) else ""))
        return res
    except Exception as e:                     # ne jamais afficher l'URL : elle contient le jeton
        raison = {401: "jeton refusé par Telegram", 404: "jeton mal formé ou incomplet", 409: "bot déjà utilisé par un autre programme"}.get(getattr(e, "code", 0), "")
        try: raison = raison or json.loads(e.read()).get("description", "")
        except Exception: pass
        DIAG.append(f"{methode} : échec {getattr(e, 'code', type(e).__name__)} {raison}")
        print(f"Telegram {methode} : échec ({type(e).__name__} {getattr(e, 'code', '')})")
        return None


def envoyer(texte, bouton=None, chat=None, clavier=None, silence=False):
    chat = chat or os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not chat: return False
    p = {"chat_id": chat, "text": texte, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}, "disable_notification": silence}
    if bouton: clavier = [[{"text": "Ouvrir la fiche", "url": bouton}]]
    if clavier: p["reply_markup"] = {"inline_keyboard": clavier}
    return tg("sendMessage", **p) is not None


ICONES = {"ok": "🟢", "bloquée": "🔴", "interdite": "🔴", "illisible": "🟠", "vide": "🟠", "erreur": "🟠"}


def appui(etat, q, moi):
    """Boutons sous les alertes : i = ignorer le produit, b = écarter la boutique, a = acheté."""
    if not moi or str((q.get("from") or {}).get("id", "")) != moi: return
    action, _, cle = str(q.get("data") or "").partition(":")
    u = etat.get("boutons", {}).get(cle)
    s = etat.get("offres", {}).get(u or "", {})
    if not u: rep = "Cette alerte est trop ancienne."
    elif action == "i": etat.setdefault("ignores", {})[u] = s.get("titre", u)[:80]; rep = "🙈 Produit ignoré chez cette boutique."
    elif action == "b": etat.setdefault("hotes_refuses", {})[hote(u)] = s.get("boutique", hote(u)); rep = f"🚫 {s.get('boutique', hote(u))} : plus aucune alerte."
    elif action == "a": etat.setdefault("achetes", {})[s.get("type", "")] = time.time(); rep = f"✅ Bravo ! Les autres offres « {s.get('type', '')} » iront dans le résumé du jour, sans sonner."
    else: return
    tg("answerCallbackQuery", callback_query_id=q["id"], text=rep[:190])
    envoyer(html.escape(rep) + ("\nPour revenir en arrière : /ignores effacer" if u else ""), silence=True)


def liste_ignores(etat, effacer):
    if effacer:
        for k in ("ignores", "hotes_refuses", "achetes"): etat.pop(k, None)
        return "♻️ Tout est réactivé : produits, boutiques et achats."
    l = ([f"🙈 {t}" for t in etat.get("ignores", {}).values()] + [f"🚫 {b}" for b in etat.get("hotes_refuses", {}).values()] + [f"✅ {t}" for t in etat.get("achetes", {})])
    return html.escape("\n".join(l) or "Rien d'ignoré.") + ("\n\n/ignores effacer pour tout réactiver" if l else "")


def commandes(etat):
    moi, dernier = os.environ.get("TELEGRAM_CHAT_ID", "").strip(), None
    for u in tg("getUpdates", timeout=0) or []:
        dernier = u["update_id"]
        if u.get("callback_query"): appui(etat, u["callback_query"], moi); continue
        m = u.get("message") or {}
        chat, mots = str((m.get("chat") or {}).get("id", "")), (m.get("text") or "").split()
        if not chat or not mots: continue
        c = mots[0].split("@")[0].lower()
        if not moi:
            if not envoyer(f"Ton identifiant : <code>{chat}</code>\nAjoute-le dans les secrets GitHub sous le nom TELEGRAM_CHAT_ID.", chat=chat): return
        elif chat != moi: continue
        elif c in ("/start", "/test"): envoyer("✅ Le bot fonctionne. Commandes : /upc /contact /top /tout (ou /tout upc) /presque /abimes /ignores /status /produits /seuil /pause /reprendre /test")
        elif c == "/top": etat["top_demande"] = True
        elif c in ("/upc", "/contact", "/contacts"): etat.setdefault("listes_demandees", []).append([c, norm(" ".join(mots[1:]))])
        elif c in ("/tout", "/trouvailles", "/presque", "/abimes"): etat.setdefault("listes_demandees", []).append([c, norm(" ".join(mots[1:]))])
        elif c == "/ignores": envoyer(liste_ignores(etat, "effacer" in norm(" ".join(mots[1:]))))
        elif c == "/pause": etat["pause"] = True; envoyer("⏸ Alertes en pause. /reprendre pour relancer.")
        elif c == "/reprendre": etat["pause"] = False; envoyer("▶️ Alertes relancées.")
        elif c == "/status":
            par = {}
            for n, x in etat.get("sante", {}).items(): par.setdefault(x["statut"], []).append(n)
            envoyer(f"Dernier passage : {etat.get('passage', 'aucun')}\n\n" + "\n\n".join(
                f"{ICONES.get(k, '⚪')} <b>{k} ({len(v)})</b>\n{html.escape(', '.join(v))}" for k, v in sorted(par.items(), key=lambda x: x[0] != "ok")))
        elif c == "/produits":
            envoyer("\n".join(f"• {p['type']}{' (151, Prismatiques, Héros Transcendants…)' if p['serie'] == 'recherchee' else ''} : max {seuil(etat, p):.2f} €" for p in CFG["produits"]))
        elif c == "/seuil":
            envoyer(regler_seuil(etat, mots[1:]))
        else: envoyer("Commande inconnue. Essaie /status ou /test.")
    if dernier is not None: tg("getUpdates", offset=dernier + 1, timeout=0)


MENU = {"upc": "UPC 30 ans en stock, la moins chère en haut", "contact": "UPC en rupture au bon prix : boutiques à contacter", "top": "Les meilleures offres du moment", "tout": "Toutes les offres sous tes seuils", "presque": "Juste au-dessus des seuils", "abimes": "Boîtes ou scellages abîmés",
        "seuil": "Voir ou régler les seuils", "ignores": "Ce que tu as ignoré", "status": "État des boutiques", "pause": "Couper les alertes", "reprendre": "Relancer les alertes"}


def installer_menu(etat):
    if etat.get("menu") != list(MENU) and tg("setMyCommands", commands=[{"command": k, "description": v} for k, v in MENU.items()]) is not None: etat["menu"] = list(MENU)


def marges(etat):
    if "marges" not in etat: etat["marges"] = dict(CFG["marges"]); etat.pop("marge", None)
    for k, v in CFG["marges"].items(): etat["marges"].setdefault(k, v)
    return etat["marges"]


def famille(p):
    """Mot utilisable dans /seuil : upc, etb, bundle, display…"""
    return norm(p["type"]).split()[0]


def seuil(etat, p):
    m = marges(etat)
    if p["retail"] is None: return p["max"]
    return round(p["retail"] * (1 + m.get(famille(p), m["tout"]) / 100), 2)


def regler_seuil(etat, mots):
    """/seuil 15 (tout le reste), /seuil upc 60, /seuil etb upc 60."""
    m, noms = marges(etat), {famille(p) for p in CFG["produits"]} | {"japon"}
    voulus, nombre = [norm(x) for x in mots[:-1]], (mots or [""])[-1].rstrip("%")
    if nombre.isdigit() and int(nombre) <= 200 and all(v in noms for v in voulus):
        for v in voulus or ["tout"]: m[v] = int(nombre)
        debut = "✅ Réglé."
    else:
        debut = "Exemples : /seuil 15 pour l'ensemble, /seuil upc 60 ou /seuil etb 60 pour un seul type.\nTypes : " + ", ".join(sorted(noms)) + "."
    return debut + "\n\nSeuils actuels au-dessus du retail :\n" + "\n".join(f"• {'Tout le reste' if k == 'tout' else k.upper()} : +{v} %" for k, v in sorted(m.items(), key=lambda x: x[0] == "tout"))


# ---------- Alertes ----------
FILE = []
DEMENTI = 3600                              # une fiche qui contredit le catalogue de sa boutique fait foi pendant 1 h
FRAICHEUR = 5400                            # une offre non relue depuis 1 h 30 n'est plus montrée


def lire_taux():
    try:
        m = re.search(r"currency='CHF' rate='([\d.]+)'", http("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"))
        CHF[0] = 1 / float(m.group(1))
    except Exception as e: print("taux CHF : repli", type(e).__name__)


BONUS = {"upc": 40, "etb": 30, "bundle": 25, "figurine": 15, "metamorph": 15, "eaux": 25, "display": 15, "classeur": 10, "booster": -25, "duopack": -10}


def port(b, px):
    """(frais de port, sûr ?) : connus dans config.json, sinon estimation prudente par pays."""
    if b.get("port"):
        frais, gratuit = b["port"]
        return (0 if gratuit and px >= gratuit else frais), True
    return CFG["port_estime"].get(b.get("pays") or "FR", CFG["port_estime"]["UE"]), False


def interet(o, p, b, nom):
    """Plus c'est haut, mieux c'est : écart au retail, puis type, série, langue et fiabilité."""
    n = BONUS.get(famille(p), 0) - (((o["prix"] + port(b, o["prix"])[0]) / p["retail"] - 1) * 100 if p["retail"] else 20)
    if re.search(r"30 ans|151|Prismatiques|Transcendants|Foudre|Flamme", nom): n += 15
    if b.get("pays") and not b.get("livre_fr"): n -= 10
    if b.get("comparateur"): n -= 8
    if b.get("verif"): n -= 5
    if p["serie"] == "japon": n -= 5
    return round(n, 1)


def ligne_top(i, u, s):
    return (f"<b>{i}. {html.escape(s['type'])} · {s['prix']:.2f} €</b> ({s['ecart']})\n"
            f"<a href=\"{html.escape(u)}\">{html.escape(html.unescape(s['titre'])[:80])}</a>\n{html.escape(s['boutique'])}{s['infos']}{ligne_port(s)}")


def ligne_port(s):
    if s.get("total") is None: return ""
    return f"\n{'' if s.get('port_sur') else '≈ '}{s['total']:.2f} € port compris" + ("" if s.get("port_sur") else " (estimation)")


def classement(offres, titre, maxi=15, silence=False):
    """Envoie les offres de la plus à la moins intéressante (2 au plus par type de produit)."""
    vus, choix = {}, []
    for u, s in sorted(offres, key=lambda x: -x[1]["score"]):
        if vus.get(s["type"], 0) < 2 and len(choix) < maxi:
            vus[s["type"]] = vus.get(s["type"], 0) + 1; choix.append((u, s))
    if not choix: return envoyer(titre + "\n\nRien sous tes seuils en ce moment.")
    reste = len(offres) - len(choix)
    return envoyer(titre + "\n\n" + "\n\n".join(ligne_top(i, u, s) for i, (u, s) in enumerate(choix, 1))
                   + (f"\n\n+ {reste} autres offres moins intéressantes." if reste else "") + "\n\n⚠️ Vérifie stock, délai et avis avant de payer.", silence=silence)


MOIS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()


def date_annoncee(titre):
    """« restock le 26 juillet 2027 » -> « 26 juillet 2027 »."""
    m = re.search(rf"\b(\d{{1,2}}) ({'|'.join(MOIS)})( 20\d\d)?\b", norm(titre))
    return m.group().replace("fevrier", "février").replace("aout", "août").replace("decembre", "décembre") if m else ""


def prioritaire(etat, s):
    """Vrai si l'offre doit sonner tout de suite ; sinon elle attend le résumé du jour."""
    if s["type"] in etat.get("achetes", {}): return False
    fam = norm(s["type"]).split()[0]
    return fam in CFG["prioritaires"] or "Foudre" in s["type"] and fam not in ("coffret", "booster") or bool(s.get("ref") and s["prix"] <= s["ref"] * 0.85)


def upc_en_stock(etat):
    """UPC 30 ans achetables maintenant, de la moins chère à la plus chère, port compris."""
    l = [(u, s) for u, s in etat.get("offres", {}).items() if s.get("type") == "UPC 30 ans" and s.get("stock") and s.get("total") and not s.get("ecarte")
         and time.time() - s.get("t", 0) < FRAICHEUR and time.time() - s.get("dementi", 0) > DEMENTI and hote(u) not in etat.get("hotes_refuses", {}) and u not in etat.get("ignores", {})]
    l = [(u, s) for u, s in l if not next((x.get("retrait") for x in CFG["boutiques"] if x["nom"] == s.get("via")), None)]
    for u, s in l:      # fiches lues avant un changement de réglage : port, version et langue recalculés
        b = next((x for x in CFG["boutiques"] if x["nom"] == s.get("via")), None)
        if b and b.get("port"):
            frais, s["port_sur"] = port(b, s["prix"]); s["total"] = round(s["prix"] + frais, 2)
        s["version"] = s.get("version") or version(s["titre"] + " " + norm(u))
        s["langue"] = s.get("langue") or ("anglais" if "anglais" in s.get("infos", "") else "")
        if b and b.get("livre_fr"): s["infos"] = s.get("infos", "").replace("livraison France à confirmer", "livre en France")
    return sorted(l, key=lambda x: x[1]["total"])


def sonne(etat, u, s):
    """Une UPC ne sonne que si elle est dans les 4 moins chères ou sous 300 € ; les autres restent dans /upc et le résumé."""
    if not prioritaire(etat, s): return False
    return s["type"] != "UPC 30 ans" or s["prix"] <= 300 or sum(x["total"] < s["total"] for v, x in upc_en_stock(etat) if v != u) < 4


def contexte_upc(etat, u, s):
    if s["type"] != "UPC 30 ans": return ""
    autres = [(v, x) for v, x in upc_en_stock(etat) if v != u]
    if not autres: return "\n🥇 Seule UPC en stock que je vois en ce moment"
    v, x = autres[0]
    if s["total"] <= x["total"]: return f"\n🥇 La moins chère en ce moment (la suivante : {x['total']:.2f} € port compris chez {html.escape(x['boutique'])})"
    return f"\n{sum(y['total'] < s['total'] for _, y in autres) + 1}e moins chère · la 1re : <a href=\"{html.escape(v)}\">{x['total']:.2f} € chez {html.escape(x['boutique'])}</a>"


def envoyer_upc(etat, filtre=""):
    """/upc, /upc noctali, /upc francais, /upc noctali anglais."""
    mots = ["anglais" if m in ("en", "anglaise") else "francais" if m in ("fr", "vf", "francaise") else m for m in filtre.split()]
    l = [(u, s) for u, s in upc_en_stock(etat) if all(m in norm(f"{s.get('version', '')} {s.get('langue', '')} {s['titre']} {s['boutique']}") for m in mots)]
    # Boutiques clés que le bot ne peut plus relire (site qui le refuse) : à regarder soi-même.
    cles = {b["nom"] for b in CFG["boutiques"] if b.get("cle")}
    aveugles = [(u, s) for u, s in etat.get("offres", {}).items() if s.get("type") == "UPC 30 ans" and s.get("stock") and not s.get("ecarte") and s.get("via") in cles and time.time() - s.get("t", 0) >= FRAICHEUR]
    main = "".join(f"\n👀 À vérifier toi-même : <a href=\"{html.escape(u)}\">{html.escape(s['boutique'])}, {s['prix']:.2f} €</a>, en stock le {s['vu'][:-3]}, site illisible par le bot depuis" for u, s in aveugles[:3])
    suivies = sum(s.get("type") == "UPC 30 ans" and time.time() - s.get("t", 0) < FRAICHEUR for s in etat.get("offres", {}).values())
    if not l: return envoyer(f"Aucune UPC 30 ans en stock{' pour « ' + html.escape(filtre) + ' »' if filtre else ''}. Je surveille {suivies} fiches." + ("\n" + main if main else ""))
    lignes = [f"{i}. {'🟢' if s['bon'] else '⚪'} <b>{'' if s.get('port_sur') else '≈ '}{s['total']:.0f} €</b> · <a href=\"{html.escape(u)}\">{s.get('version') or 'UPC'} {s.get('langue', '')}</a> · {html.escape(s['boutique'])}"
              + (" · 📦 abîmée" if s.get("abime") else "") + (" · avis à vérifier" if "vérifier" in s["infos"] else "") + (" · livraison France ?" if "à confirmer" in s["infos"] else "") + (" · livrée début janvier" if "début janvier" in s["infos"] else f" · ⏳ {date_annoncee(s['titre'])}" if date_annoncee(s["titre"]) else " · précommande" if "précommande" in s["infos"] else "") for i, (u, s) in enumerate(l[:25], 1)]
    return envoyer(f"👑 <b>UPC 30 ans en stock ({len(l)})</b>\nPort compris, la moins chère en haut. Prix magasin : 229,99 €\n🟢 sous ton seuil · ⚪ au-dessus\n\n" + "\n".join(lignes) + ("\n" + main if main else "")
                   + f"\n\n✉️ /contact : boutiques en rupture à qui écrire\nJe surveille {suivies} fiches UPC. Exemples : /upc noctali, /upc français")


MESSAGE = ("Bonjour ! J'ai vu que l'UPC Pokémon 30 ans était en rupture sur votre site. Est-ce qu'il vous en reste une en boutique ou de côté, ou est-ce que vous attendez une nouvelle livraison ? "
           "C'est pour l'ouvrir, donc une boîte descellée ou un peu abîmée me va très bien, en Noctali ou en Mentali. Merci beaucoup !")


def a_contacter(etat, filtre="", plafond=360):
    """Boutiques dont l'UPC 30 ans est affichée à un prix correct mais ne s'achète pas en ligne : {boutique: (prix, versions, adresse, réglages, motif)}."""
    noms, par = {b["nom"]: b for b in CFG["boutiques"] if not b.get("comparateur")}, {}
    for u, s in sorted(etat.get("offres", {}).items(), key=lambda x: x[1].get("prix") or 1e9):
        b = noms.get(s.get("via"))
        if not b or b.get("contacte") or s.get("type") != "UPC 30 ans" or not s.get("prix") or not 115 <= s["prix"] <= plafond or arnaque(etat, u) or hote(u) in ECARTES or hote(u) in etat.get("hotes_refuses", {}): continue
        if s.get("stock") and not (s.get("retrait") or b.get("magasin_30ans")): continue
        v = s.get("version") or version(s["titre"] + " " + norm(u))
        if any(m not in norm(f"{v} {b['nom']} {s['titre']}") for m in filtre.split()): continue
        x = par.setdefault(b["nom"], [s["prix"], [], u, b, "en magasin" if s.get("retrait") or b.get("magasin_30ans") else "rupture"])
        if v and v not in x[1]: x[1].append(v)
    return par


def envoyer_contacts(etat, filtre=""):
    """/contact : à qui écrire, avec un message prêt à copier. Le bot n'écrit jamais aux boutiques lui-même."""
    lignes = []
    for i, (n, (px, versions, u, b, motif)) in enumerate(list(a_contacter(etat, filtre).items())[:20], 1):
        insta = b.get("insta") or etat.get("mem", {}).get(n, {}).get("insta")
        lignes.append(f"{i}. <b>{px:.0f} €</b> · <a href=\"{html.escape(u)}\">{html.escape(n)}</a> {DRAPEAU.get(b.get('pays'), '')} · {' et '.join(versions) or 'UPC'} · {motif}"
                      + (f"\n    ✉️ <a href=\"https://www.instagram.com/{html.escape(insta)}/\">@{html.escape(insta)}</a>" if insta else "") + (f" · {html.escape(b['tel'])}" if b.get("tel") else ""))
    if not lignes: return envoyer("Aucune boutique à contacter pour cette recherche.")
    return envoyer("✉️ <b>UPC 30 ans : boutiques à contacter</b>\nPrix corrects, mais pas achetables en ligne aujourd'hui.\n\n" + "\n".join(lignes) + f"\n\nMessage à copier (touche-le) :\n<code>{html.escape(MESSAGE)}</code>")


def verifier(u, s):
    """Relit la fiche juste avant de sonner. True = confirmée, False = fausse, None = illisible."""
    if s.pop("frais", None): return True
    try: o = lire_fiche(Client({}).get(u), u)
    except Exception: return None
    if o["stock"] is False or o.get("retrait"): return False
    if o["prix"] and o["prix"] > max(s["seuil"], s["prix"] * 1.05): return False
    if o.get("prix_max") and o["prix"] and o["prix_max"] > o["prix"] * 1.3: s["options"] = o["prix_max"]
    return True if o["stock"] and o["prix"] else None


def nom_long(s): return " ".join(x for x in ("UPC", s.get("version"), "30 ans", s.get("langue")) if x) if s["type"] == "UPC 30 ans" else s["type"]


def alerter(etat, u, s, sur):
    cle = hashlib.md5(u.encode()).hexdigest()[:12]
    b = etat.setdefault("boutons", {}); b[cle] = u
    for k in list(b)[:-300]: del b[k]
    baisse = s.pop("baisse", None)
    texte = (f"{'📉 <b>Baisse de prix</b> : ' + format(baisse, '.2f') + ' € → ' if baisse else '🚨 '}<b>{html.escape(nom_long(s))} · {s['prix']:.2f} €</b> ({s['ecart']})"
             f"{ligne_port(s)}\n<a href=\"{html.escape(u)}\">{html.escape(html.unescape(s['titre'])[:90])}</a>\n{html.escape(s['boutique'])}{s['infos']}{contexte_upc(etat, u, s)}\n"
             + (f"✅ Fiche revérifiée à {dt.datetime.now(PARIS):%H:%M}" if sur else "⚠️ Fiche impossible à revérifier : regarde bien stock et prix")
             + (f"\n⚠️ Plusieurs options, jusqu'à {s.pop('options'):.2f} € : vérifie laquelle est à ce prix" if s.get("options") else ""))
    return envoyer(texte, clavier=[[{"text": "🛒 Ouvrir la fiche", "url": u}], [{"text": "🙈 Ignorer", "callback_data": "i:" + cle}, {"text": "🚫 Boutique", "callback_data": "b:" + cle}, {"text": "✅ Acheté", "callback_data": "a:" + cle}]])


def vider_file(etat):
    """Produits prioritaires : une alerte chacun, revérifiée. Le reste : résumé du soir."""
    prio, attente = [x for x in FILE if sonne(etat, *x)], etat.setdefault("resume", {})
    for u, s in FILE:
        if (u, s) not in prio: attente[u] = time.time(); s.update(dispo=True, prix_alerte=s["prix"]); s.pop("baisse", None); s.pop("frais", None)
    FILE.clear()
    if not prio: return
    prio.sort(key=lambda x: -x[1]["score"])
    with cf.ThreadPoolExecutor(8) as ex: verdicts = list(ex.map(lambda x: verifier(*x), prio[:16])) + [None] * len(prio[16:])
    bonnes = []
    for (u, s), v in zip(prio, verdicts):
        if v is False: s.update(bon=False, dispo=False, alerte=time.time(), dementi=time.time()); s.pop("baisse", None); DIAG.append(f"écartée à la revérification : {s['type']} {s['prix']} {s['boutique']}")
        else: bonnes.append((u, s, v))
    for u, s, v in bonnes[:6]:
        if alerter(etat, u, s, v): s.update(dispo=True, alerte=time.time(), prix_alerte=s["prix"])
    reste = [(u, s) for u, s, _ in bonnes[6:]]
    if reste and classement(reste, f"🚨 <b>{len(reste)} autres offres prioritaires</b>"):
        for _, s in reste: s.update(dispo=True, alerte=time.time(), prix_alerte=s["prix"])


def resume_du_jour(etat):
    """Vers 19 h, un seul message silencieux avec le reste des nouveautés."""
    m = dt.datetime.now(PARIS)
    if m.hour < 19 or etat.get("resume_jour") == m.strftime("%Y%m%d") or etat.get("pause"): return
    choix = [(u, etat["offres"][u]) for u in etat.get("resume", {}) if etat["offres"].get(u, {}).get("bon") and etat["offres"][u].get("stock")]
    if not choix:      # rien de neuf : le dire, pour que le silence ne ressemble pas à une panne
        ok, l = sum(x.get("statut") == "ok" for x in etat.get("sante", {}).values()), upc_en_stock(etat)[:3]
        if envoyer(f"📭 <b>Rien de nouveau aujourd'hui</b>\nBoutiques lues : {ok} sur {len(etat.get('sante', {}))}" + ("\n\nUPC les moins chères :\n" + "\n".join(f"• <b>{x['prix']:.2f} €</b> {x.get('version') or ''} · <a href=\"{html.escape(u)}\">{html.escape(x['boutique'])}</a>" for u, x in l) if l else ""), silence=True): etat["resume_jour"], etat["resume"] = m.strftime("%Y%m%d"), {}
        return
    if classement(choix, "📬 <b>Résumé du jour</b> : les autres bonnes offres", silence=True): etat["resume_jour"], etat["resume"] = m.strftime("%Y%m%d"), {}


def en_cours(etat):
    return [(u, s) for u, s in etat.get("offres", {}).items() if s.get("bon") and time.time() - s.get("t", 0) < FRAICHEUR]


def envoyer_tout(etat, filtre="", commande="/tout"):
    """/tout : offres sous les seuils. /presque : jusqu'à 25 % au-dessus. /abimes : boîtes ou scellages abîmés."""
    frais = [(u, s) for u, s in etat.get("offres", {}).items() if s.get("stock") and s.get("score") is not None and time.time() - s.get("t", 0) < FRAICHEUR]
    if commande == "/presque": choix, nom = [x for x in frais if not x[1]["bon"] and not x[1].get("ecarte") and s_max(x[1]) < x[1]["prix"] <= s_max(x[1]) * 1.25], "Offres juste au-dessus de tes seuils"
    elif commande == "/abimes": choix, nom = [x for x in frais if x[1].get("abime") and not x[1].get("ecarte") and x[1]["prix"] <= s_max(x[1]) * 1.5], "Boîtes ou scellages abîmés"
    else: choix, nom = [x for x in frais if x[1]["bon"]], "Toutes les offres sous tes seuils"
    if filtre: choix = [x for x in choix if all(m in norm(f"{x[1]['type']} {x[1]['titre']} {x[1]['boutique']}") for m in filtre.split())]
    l = [f"{i}. <a href=\"{html.escape(u)}\">{html.escape(s['type'])}</a> · <b>{s['prix']:.2f} €</b> ({s['ecart'].replace(' / retail', '')}) · {html.escape(s['boutique'])}{s['infos']}"
         for i, (u, s) in enumerate(sorted(choix, key=lambda x: -x[1]["score"])[:75], 1)]
    if not l: envoyer(f"{nom} : rien en ce moment" + (f" pour « {html.escape(filtre)} »." if filtre else "."))
    for i in range(0, len(l), 25):
        envoyer((f"📋 <b>{nom} ({len(choix)})</b>\nÉcart par rapport au prix de référence, meilleures en haut\n\n" if i == 0 else "") + "\n".join(l[i:i + 25]))


def s_max(s): return s.get("seuil") or 0


def envoyer_top(etat):
    actuelles = en_cours(etat)
    if classement(actuelles, "🏆 <b>Les meilleures offres du moment</b>"):
        for _, s in actuelles: s.update(dispo=True, alerte=time.time(), prix_alerte=s["prix"])


def hote(u): return urllib.parse.urlsplit(u).netloc.lower().removeprefix("www.")


ECARTES = CFG.get("hotes_ecartes", [])
DIRECTES = {hote(next(iter([b.get("auto") or b.get("shopify") or b.get("woo") or b.get("accueil") or ""] if any(b.get(k) for k in ("auto", "shopify", "woo", "accueil")) else b.get("listes") or b.get("fiches") or [""]))): b["nom"]
            for b in CFG["boutiques"] if not b.get("comparateur")}


def lire_arnaques(etat):
    """Deux fois par jour : boutiques signalées comme fausses par la communauté (Pokescam). Plus aucune alerte dessus."""
    a = etat.setdefault("arnaques", {"t": 0, "sites": []})
    if time.time() - a["t"] < 43200: return
    try:
        lus = set(re.findall(r'pokescam\.com/arnaques/([a-z0-9-]+-[a-z]{2,})/', Client(etat.setdefault("mem", {}).setdefault("pokescam", {})).get("https://pokescam.com/arnaques/")))
        if lus: a.update(t=time.time(), sites=sorted(set(a["sites"]) | lus))
    except Exception as e: a["t"] = time.time() - 39600; DIAG.append(f"liste des arnaques : {type(e).__name__} {str(e)[:60]}")


def arnaque(etat, u): return hote(u).replace(".", "-") in etat.get("arnaques", {}).get("sites", [])


def traiter(etat, b, offres, maintenant):
    suivis = etat.setdefault("offres", {})
    for o in offres:
        if hote(o["url"]) in ECARTES or hote(o["url"]) in etat.get("hotes_refuses", {}) or o["url"] in etat.get("ignores", {}) or arnaque(etat, o["url"]): continue
        connue = DIRECTES.get(hote(o["url"])) if b.get("comparateur") else None
        # Boutique déjà lue en direct avec succès : sa propre page fait foi, pas le comparateur.
        if connue and etat.get("sante", {}).get(connue, {}).get("statut") == "ok": continue
        titre = o["titre"] if "pokemon" in norm(o["titre"]) or not b.get("auto") else "Pokémon " + o["titre"]
        chemin = norm(urllib.parse.unquote(o["url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]))
        jap = classer_japon(titre, b.get("japon") or re.search(JAPONAIS, chemin))
        p = classer(titre) or not b.get("auto") and not b.get("comparateur") and classer("pokemon " + urllib.parse.unquote(urllib.parse.urlsplit(o["url"]).path))
        # La langue n'est parfois que dans l'adresse.
        if p and any(a_mot(chemin, m) for m in CFG["exclure"]): p = None
        p = jap or p
        if not p or o["stock"] is None: continue
        nom = libelle(p, titre + " " + o["url"].replace("-", " "))
        if o["prix"] and (o.get("devise") or b.get("devise")) == "CHF": o = {**o, "prix": round(o["prix"] * CHF[0], 2)}
        if (o.get("devise") or "EUR") not in ("EUR", "CHF"): continue
        s = suivis.setdefault(o["url"], {"alerte": 0, "dispo": False})
        if o.get("frais"): s["dementi"] = 0 if o["stock"] else time.time()
        elif o["stock"] and time.time() - s.get("dementi", 0) < DEMENTI: o = {**o, "stock": False}
        # Un prix sous la moitié du retail est presque toujours une erreur de lecture ou une arnaque.
        maxi, vend = seuil(etat, p), o.get("vendeur")
        plancher = p["retail"] * 0.5 if p["retail"] else maxi * 0.4
        retrait = bool(b.get("retrait") or o.get("retrait") or o["dispo"] == "instoreonly")
        ecarte = bool(retrait or b.get("magasin_30ans") and "30 ans" in nom or not o["prix"] or o["prix"] < plancher
                      or b.get("marketplace") and vend and norm(b["nom"]).split()[-1] not in norm(vend))
        bon = bool(o["stock"] and not ecarte and o["prix"] <= maxi)
        abime = re.search(ABIME, norm(titre) + " " + chemin) is not None
        s.update(boutique=o.get("boutique") or b["nom"], via=b["nom"], titre=o["titre"][:120], type=nom, prix=o["prix"], stock=o["stock"], vu=maintenant,
                 bon=bon, t=time.time(), seuil=maxi, ecarte=ecarte, abime=abime, ref=p["retail"], retrait=retrait)
        if nom == "UPC 30 ans": s["version"] = version(o["titre"] + " " + chemin)
        if not bon: s["dispo"] = False
        if not o["stock"] or not o["prix"]: continue
        frais, s["port_sur"] = port(b, o["prix"])
        s["total"] = round(o["prix"] + frais, 2)
        japon = p["serie"] == "japon"
        sans_fr = re.sub(r"\ben (francais|stock|boutique|magasin|precommande)\b", " ", norm(o["titre"]))
        francais = re.search(r"\b(francais|francaise|fr|vf)\b|🇫🇷", sans_fr + (" francais" if re.search(r"\ben francais\b|\bfrancaise?s?\b", norm(o["titre"])) or "🇫🇷" in o["titre"] else "")) is not None
        anglais = not japon and not francais and re.search(r"\b(anglais|anglaise|english|en|vo|30th celebration|ingles|inglese|englisch|engels|eng|30th anniversary|ascended heroes|black bolt|white flare|prismatic)\b", sans_fr) is not None
        if nom == "UPC 30 ans":
            s["version"] = version(o["titre"] + " " + chemin)
            s["langue"] = "anglais" if anglais or not francais and re.search(r"\b(english|umbreon|espeon|day|night|celebration|en|eng)\b|44903|55329", re.sub(r"\ben (francais|stock)\b", "", norm(o["titre"]) + " " + chemin)) else "français" if francais or re.search(r"noctali|mentali|soiree|journee|anniversaire", norm(o["titre"])) else ""
        quand = date_annoncee(o["titre"])
        infos = [DRAPEAU.get(b.get("pays"), ""), "📦 boîte ou scellage abîmé" if abime else "", "sans blister" if re.search(SANS_BLISTER, norm(titre) + " " + chemin) else "", "japonais" if japon else "", "anglais ?" if anglais else "", b.get("note", ""), f"avis {b['avis']}" if b.get("avis") else "",
                 "" if not b.get("pays") else "livre en France" if b.get("livre_fr") else "livraison France à confirmer",
                 f"⏳ précommande, livrée vers le {quand}" if quand else "précommande" if re.search(r"pre ?order|vorbestell|reserva|preventa|precommande", norm(o["titre"] + " " + o["url"])) and o["dispo"] not in ("preorder", "presale") else "",
                 {"preorder": "précommande", "presale": "précommande", "instoreonly": "en magasin seulement"}.get(o["dispo"], ""),
                 f"via {b['nom']}" if b.get("comparateur") else "", "avis de la boutique à vérifier" if b.get("verif") or b.get("comparateur") and not connue else "",
                 "marketplace : vérifie le vendeur" if b.get("marketplace") and not vend else ""]
        s["infos"] = "".join(f" · {x}" for x in infos if x)
        s["ecart"] = f"{(o['prix'] / p['retail'] - 1) * 100:+.0f} % / {'repère marché' if japon else 'retail'}" if p["retail"] else "prix conseillé inconnu"
        s["score"] = interet(o, p, b, nom)
        if not bon or etat.get("pause"): continue
        s.pop("frais", None)
        if o.get("frais"): s["frais"] = True
        if s["dispo"]:
            if o["prix"] > s.setdefault("prix_alerte", o["prix"]) * (0.97 if nom == "UPC 30 ans" else 0.93): continue
            s["baisse"] = s["prix_alerte"]
        elif time.time() - s["alerte"] < 1800: continue
        FILE.append((o["url"], s))


SUIVIES = {b["nom"] for b in CFG["boutiques"] if b.get("groupe") != "D" or b.get("cle")}


def sante(etat, nom, statut, detail, maintenant):
    s = etat.setdefault("sante", {}).setdefault(nom, {"echecs": 0, "a_marche": False, "prevenu": False})
    if statut == "ok":
        if s["prevenu"]: envoyer(f"🟢 {html.escape(nom)} répond à nouveau.", silence=True)
        s.update(echecs=0, a_marche=True, prevenu=False, dernier_ok=maintenant)
    else:
        s["echecs"] += 1
        if s["a_marche"] and s["echecs"] >= 3 and not s["prevenu"] and nom in SUIVIES:
            s["prevenu"] = envoyer(f"⚠️ {html.escape(nom)} ne répond plus ({html.escape(detail)}). Son silence ne veut pas dire « pas de stock ».", silence=True)
    s.update(statut=statut, detail=detail)


MOTS = r"restock|reassort|stock|invitation|precommande|arrivage|tirage|vente|disponible"


def rumeurs(etat, src, maintenant):
    mem = etat.setdefault("flux", {}).setdefault(src["nom"], {})
    try:
        if mem.get("reprise", 0) > time.time(): return "bloquée", mem.get("detail", "")
        racine = ET.fromstring(Client(mem).get(src["url"]).strip().encode())
    except Exception as e:
        if isinstance(e, Bloque): mem.update(reprise=time.time() + 1200, detail=str(e.args[0]))
        return ("bloquée" if isinstance(e, Bloque) else "interdite" if isinstance(e, Interdit) else "erreur"), str(e.args[0] if e.args else e)[:100]
    vus, premier = mem.setdefault("vus", []), "vus" not in mem or not mem["vus"]
    for it in racine.iter("item"):
        lien, titre = (it.findtext("link") or "").strip(), it.findtext("title") or ""
        if not lien or lien in vus: continue
        vus.append(lien)
        t = norm(titre)
        try: age = time.time() - email.utils.parsedate_to_datetime(it.findtext("pubDate")).timestamp()
        except (TypeError, ValueError): age = 1e9
        march = next((e for e in it if e.tag.endswith("}merchant")), None)
        px, chez = (prix(march.get("price")), march.get("name")) if march is not None else (None, None)
        if px is None and src.get("deals"):
            m = re.search(r"(\d+(?:[.,]\d{1,2})?)\s*€", html.unescape(titre + " " + (it.findtext("description") or "")))
            px = prix(m.group(1)) if m else None
        p = classer(titre if "pokemon" in t else "Pokémon " + titre)
        tirage = "pokemon" in t and re.search(r"\btirages?\b|\bloterie|\braffle|\binvitations?\b", t) is not None
        utile = tirage or src.get("tirages") is None and (p and (px is None or px <= seuil(etat, p))) if src.get("deals") else ("pokemon" in t and re.search(MOTS, t))
        if premier and not src.get("deals") and not (tirage and age < 86400) or etat.get("pause") or age > 86400 or not utile: continue
        fort = tirage or "pokemon" in t and re.search(r"\bupc\b|ultra premium", t) and re.search(r"restock|reassort|arrivage|en stock|vague|disponible", t) is not None or bool(p and src.get("deals") and prioritaire(etat, {"type": libelle(p, titre), "prix": px or 1e9}))
        envoyer(f"{'🎟 <b>TIRAGE AU SORT' if tirage else '🟡 <b>BON PLAN SIGNALÉ' if src.get('deals') else '🟡 <b>RUMEUR'}, non vérifié</b>\n{html.escape(titre)}\n"
                + (f"{px:.2f} €{' chez ' + html.escape(chez) if chez else ''}\n" if px else "") + f"Source : {html.escape(src['nom'])} · vu à {maintenant}", lien, silence=not fort)
    mem["vus"] = vus[-200:]
    return "ok", ""


def rapport(etat, flux):
    l = [f"# Rapport\n\nDernier passage : {etat['passage']} (heure de Paris), {etat['duree']} s",
         f"\nTelegram : jeton {'présent' if os.environ.get('TELEGRAM_TOKEN') else 'ABSENT'}, identifiant {'présent' if os.environ.get('TELEGRAM_CHAT_ID') else 'ABSENT'}",
         "\n" + "\n".join(f"- {d}" for d in DIAG) + ("" if re.fullmatch(r"\d{6,12}:[\w-]{30,}", os.environ.get("TELEGRAM_TOKEN", "").strip()) else "\n- le jeton n'a pas la forme attendue (chiffres:lettres)"),
         f"\nVoie rapide : {json.dumps(etat.get('rapide', {}), ensure_ascii=False)}",
         "\n| Boutique | État | Détail | Dernier succès |\n|---|---|---|---|"]
    l += [f"| {n} | {ICONES.get(s['statut'], '')} {s['statut']} | {s['detail'].replace('|', '/')} | {s.get('dernier_ok', '-')} |" for n, s in etat["sante"].items()]
    ar = etat.get("arnaques", {}).get("sites", [])
    l += [f"\n## Arnaques\n\n{len(ar)} sites signalés écartés. Boutiques suivies concernées : {', '.join(b['nom'] for b in CFG['boutiques'] if arnaque(etat, next(iter([b.get('auto')] if b.get('auto') else b.get('fiches') or b.get('listes') or ['']), '') or '')) or 'aucune'}"]
    connus = {norm(b["nom"]) for b in CFG["boutiques"]}
    citees = {n: h for m in etat.get("mem", {}).values() for n, h in (m.get("citees") or {}).items() if norm(n) not in connus and h not in DIRECTES and h not in ECARTES}
    l += ["\n## Boutiques citées par Restock Collector et pas encore lues\n\n" + (", ".join(f"{n} ({h or '?'})" for n, h in citees.items()) or "aucune")]
    plans = {n: m for n, m in etat.get("mem", {}).items() if m.get("plan_n")}
    l += ["\n## Fiches trouvées par le plan du site\n\n" + (", ".join(f"{n} : {m['plan_n']} (UPC : {m['plan_upc']})" for n, m in plans.items()) or "aucune")]
    l += ["\n## Boutiques à contacter (UPC)\n"] + [f"- {n} : {x[0]} €, {x[4]}, @{x[3].get('insta') or etat.get('mem', {}).get(n, {}).get('insta', '?')}" for n, x in a_contacter(etat).items()]
    l += ["\n## Rumeurs\n"] + [f"- {n} : {ICONES.get(s, '')} {s} {d}" for n, (s, d) in flux.items()]
    l += ["\n## Produits suivis\n\n| Boutique | Type | Prix | Stock | Vu |\n|---|---|---|---|---|"]
    l += [f"| {o['boutique']} | [{o['type']}]({u}) | {o['prix']} | {'oui' if o['stock'] else 'non'} | {o['vu']} |"
          for u, o in sorted(etat.get("offres", {}).items(), key=lambda x: (not x[1].get("stock"), x[1].get("boutique", ""))) if "boutique" in o]
    return "\n".join(l) + "\n"


def enregistrer(etat, fichier):
    """Écriture d'un bloc : une coupure ne peut pas abîmer la mémoire du bot."""
    with open(fichier + ".tmp", "w") as f: json.dump(etat, f, ensure_ascii=False, indent=1)
    os.replace(fichier + ".tmp", fichier)


def repondre(etat):
    for c, filtre in etat.pop("listes_demandees", []): envoyer_upc(etat, filtre) if c == "/upc" else envoyer_contacts(etat, filtre) if c.startswith("/contact") else envoyer_tout(etat, filtre, c)
    if etat.pop("top_demande", None): envoyer_top(etat)


def relire(b, mem, u, s):
    """Voie rapide : une seule fiche, déjà connue."""
    try:
        page = Client(mem).get(u)
        o = lire_fiche(page, u)
        if b.get("texte") and (o["stock"] is None or not o["prix"]): o = lire_texte(page, u) or o
    except Bloque as e: bloquer(mem, e); return None
    except Exception: return None
    return {**o, "titre": s["titre"], "prix": o["prix"] or s["prix"], "retrait": o.get("retrait") or s.get("retrait"), "frais": True} if o["stock"] is not None else None


def chaudes(etat, maxi=20, upc=16):
    """Fiches à surveiller de près. D'abord toutes les UPC 30 ans (deux par boutique), et les moins chères déjà en stock pour repérer ventes et baisses ;
    puis les autres produits prioritaires, au bon prix et en rupture, une par boutique. Les moins récemment relues d'abord."""
    noms, choix, reines, vus = {b["nom"]: b for b in CFG["boutiques"] if not b.get("comparateur") and not b.get("magasin_30ans")}, [], [], {}
    tete = {u for u, _ in upc_en_stock(etat)[:4]}
    for u, s in sorted(etat.get("offres", {}).items(), key=lambda x: x[1].get("relu", 0)):
        b, reine = noms.get(s.get("via") or s.get("boutique")), s.get("type") == "UPC 30 ans"
        if not b or vus.get(b["nom"], 0) >= (2 if reine else 1) or s.get("stock") is not False and u not in tete or not s.get("prix") or not s.get("seuil") or s.get("ecarte"): continue
        if not (s["prix"] <= s["seuil"] or u in tete) or not prioritaire(etat, s) or u in etat.get("ignores", {}) or arnaque(etat, u): continue
        m = etat.get("mem", {}).get(b["nom"], {})
        if time.time() - m.get("bloque_le", 0) < 86400 or etat.get("sante", {}).get(b["nom"], {}).get("statut") != "ok": continue
        if reine and len(reines) >= upc: continue
        vus[b["nom"]] = vus.get(b["nom"], 0) + 1; (reines if reine else choix).append((b, u, s))
    return reines + choix[:max(6, maxi - len(reines))]


def rapide(dossier):
    """Entre deux passages complets : répond aux commandes et relit les fiches les plus attendues."""
    fichier = os.path.join(dossier, "etat.json")
    etat = json.load(open(fichier))
    commandes(etat); repondre(etat)
    liste, mems, retours = chaudes(etat), etat.setdefault("mem", {}), 0
    with cf.ThreadPoolExecutor(8) as ex:
        for (b, u, s), o in zip(liste, ex.map(lambda x: relire(x[0], mems.setdefault(x[0]["nom"], {}), x[1], x[2]), liste)):
            s["relu"] = time.time()
            if o: retours += bool(o["stock"] and not s.get("stock")); traiter(etat, b, [o], dt.datetime.now(PARIS).strftime("%d/%m %H:%M:%S"))
    vider_file(etat)
    r = etat.setdefault("rapide", {"tours": 0, "retours": 0})
    r.update(tours=r["tours"] + 1, retours=r["retours"] + retours, fiches=len(liste), upc=sum(x[2].get("type") == "UPC 30 ans" for x in liste), heure=dt.datetime.now(PARIS).strftime("%d/%m %H:%M"))
    enregistrer(etat, fichier)
    print(f"voie rapide : {len(liste)} fiches, {retours} en stock")


def main(dossier):
    t0 = time.time()
    fichier = os.path.join(dossier, "etat.json")
    try: etat = json.load(open(fichier))
    except (OSError, ValueError): etat = {}
    bot = tg("getMe")
    if bot: DIAG.append(f"bot relié : @{bot.get('username')}")
    commandes(etat); installer_menu(etat)
    lire_taux(); lire_arnaques(etat)
    noms = {b["nom"] for b in CFG["boutiques"]}
    etat["offres"] = {u: o for u, o in etat.get("offres", {}).items() if o.get("via", o.get("boutique")) in noms and not re.search(r"display.*mini.?tin", norm(o.get("titre", ""))) and (o.get("type", "").startswith("Japon") or not any(a_mot(norm(u.split("?")[0].rstrip("/").rsplit("/", 1)[-1] + " " + o.get("titre", "")), m) for m in CFG["exclure"]))}
    etat["sante"] = {n: s for n, s in etat.get("sante", {}).items() if n in noms}
    # Les rumeurs d'abord : c'est la source la plus rapide.
    flux = {s["nom"]: rumeurs(etat, s, dt.datetime.now(PARIS).strftime("%H:%M")) for s in CFG["rumeurs"]}
    mems = etat.setdefault("mem", {})
    if etat.get("top_v") != CFG.get("top_v"): etat["top_v"], etat["top_demande"], etat["offres"] = CFG.get("top_v"), True, {}
    # Shopify bloque les lectures en rafale : quelques boutiques par tour, les plus anciennes d'abord.
    shop = [b for b in CFG["boutiques"] if b.get("auto") and mems.get(b["nom"], {}).get("plateforme") == "shopify" and mems[b["nom"]].get("reprise", 0) < time.time() and a_lire(b, mems[b["nom"]])]
    shop.sort(key=lambda b: mems[b["nom"]].get("visite", 0))
    en_pause = etat.get("shopify", {}).get("reprise", 0) > time.time()
    plus_tard = {b["nom"] for b in shop[0 if en_pause else SHOPIFY_PAR_TOUR:]}
    with cf.ThreadPoolExecutor(30) as ex:
        taches = {ex.submit(visiter, b, mems.setdefault(b["nom"], {})): b for b in CFG["boutiques"] if b["nom"] not in plus_tard}
        for t in cf.as_completed(taches):
            b = taches[t]
            maintenant = dt.datetime.now(PARIS).strftime("%d/%m %H:%M:%S")
            try:
                res = t.result()
                if res is None: continue
                statut, detail, offres = res
            except Exception as e: statut, detail, offres = "erreur", type(e).__name__, []
            if statut == "ok" and not b.get("comparateur"): mems[b["nom"]]["interesse"] = sum(1 for o in offres if suivi("Pokémon " + o["titre"], b))
            traiter(etat, b, offres, maintenant)
            sante(etat, b["nom"], statut, detail, maintenant)
            print(f"{b['nom']:16} {statut:10} {len(offres)} offre(s) {detail}")
    etat["passage"] = dt.datetime.now(PARIS).strftime("%d/%m/%Y %H:%M")
    bilan_shopify(etat, bool(shop) and not en_pause)
    repondre(etat)
    vider_file(etat)
    resume_du_jour(etat)
    limite = (dt.datetime.now(PARIS) - dt.timedelta(days=3)).strftime("%m%d")
    etat["offres"] = {u: o for u, o in etat.get("offres", {}).items() if o.get("via", o.get("boutique")) in noms and o["vu"][3:5] + o["vu"][:2] >= limite}
    os.makedirs(dossier, exist_ok=True)
    etat["duree"] = round(time.time() - t0)
    enregistrer(etat, fichier)
    open(os.path.join(dossier, "RAPPORT.md"), "w").write(rapport(etat, flux))


if __name__ == "__main__":
    (rapide if sys.argv[2:3] == ["rapide"] else main)(sys.argv[1] if len(sys.argv) > 1 else "etat")
