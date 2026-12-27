# Suivi
## Fait
- Bot, alertes, commandes Telegram, flux de rumeurs, rapport par boutique, tests hors ligne
- Testé depuis GitHub Actions le 22/12 : voir RAPPORT.md sur la branche `etat` pour l'état à jour
## En cours
- Telegram relié le 22/12. Vérifier que les passages programmés se déclenchent seuls
## Constats
- Bloquent les serveurs GitHub : Fnac, Cultura, King Jouet, Carrefour, Play-In (403), Smyths et Micromania (page anti-robot), JouéClub et La Grande Récré (page vide). On ne contourne pas ; relais : Dealabs, TouteslesBox, Restock Collector.
- Auchan : seules les fiches `/pr-C…` sont suivies (constaté sur une fiche vendue par Auchan ; les autres semblent venir de vendeurs tiers)
- Google News interdit par robots.txt, flux du Crocodeal en panne, cardz.gg en 403
- Groupe D de config.json : indépendants FR/BE/LU/CH, relus au plus toutes les 9 min, plateforme détectée seule (Shopify, WooCommerce, liens)
- Écartées exprès : boutiques inconnues qui affichent « en stock » au prix retail quand tout le monde est en rupture (risque d’arnaque)
## À faire
- Boutiques à adresse non confirmée : Ludifolie, Magic Franco, Comptoir des Écoliers ; Amazon (invitations) ; E.Leclerc (fiches en 404)
## À savoir
- Passages programmés de GitHub : aucun déclenché en 1 h 30 le 22/12. `boucle.sh` tourne environ 5 h 20 puis se relance seul, jusqu'au 31/01/2027, seulement si le dépôt est public
- Rythme : toutes les 5 min (15 min la nuit) ; petites boutiques toutes les 14 min au plus, pause de 20 min après un HTTP 429
- Livraison en France exigée : boutiques suisses retirées ; livraison confirmée chez Outpost, Lux TCG, Chococards, Susume, Playix, LuxCards, Keytwo ; à confirmer chez Za Warudo, Strategy Games, Le Réservoir
- Français et anglais ont le même rang
- Europe : 13 boutiques vendant de l'anglais (NL, DE, IT, ES, PT, BE) ajoutées le 22/12 ; livraison en France à confirmer pour TBH Store, Fantasia Cards, Senpai, Psydeck, Card Horizon, TCGshop.eu
- TCG Speed retiré le 22/12 : signalé à risque par plusieurs sites de vérification
## 23/12 : élargissement
- Restock Collector : lecture du catalogue (llms-full.txt, autorisé) puis de chaque fiche, une offre par boutique avec lien direct. « À confirmer » ignoré ; boutique lue en direct avec succès = sa page fait foi
- 47 boutiques ajoutées (`verif` : avis non contrôlés, signalé dans l'alerte), dont 15 spécialisées dans le japonais (`japon`)
- Displays japonais : bloc `japon` de config.json, repères de marché relevés le 23/12, `/seuil japon 10`
- « abîmé » n'est plus exclu : ces offres sont signalées. Commandes /abimes, /presque, /tout <mot>
- `hotes_ecartes` : boutiques à risque, jamais alertées. DexCompare et Cardmarket non lus
## 23/12 : tri, vitesse et 90 boutiques de plus (230 au total)
- Alertes sonnantes : `prioritaires` de config.json (UPC, ETB, bundle, Métamorph), Foudre Noire (hors coffret/booster), ou prix sous 85 % de la référence. Une alerte par offre, fiche revérifiée juste avant. Le reste : résumé silencieux vers 19 h
- Voie rapide (`poke.py <dossier> rapide`, lancée par boucle.sh) : toutes les 2 min (4 min de 1 h à 7 h), relit au plus 20 fiches prioritaires en rupture dont le dernier prix est sous le seuil, une par boutique ; boutique bloquée depuis moins de 24 h = laissée tranquille. Répond aussi aux commandes
- Port : `port` [frais, seuil de gratuité] si connu, sinon `port_estime` par pays. Le classement utilise le total, le seuil reste sur le prix du produit
- Boutons Ignorer / Boutique / Acheté ; /ignores (effacer)
- Baisse d'au moins 7 % : nouvelle alerte. Tirages au sort : flux RSS
- Petites boutiques sans produit recherché : relues toutes les 50 min au lieu de 14
- `avis` : note relevée le 23/12 sur packprijzen.com ; `verif` : avis non contrôlés
- Smyths Irlande : UPC à 199,99 € mais pas de livraison en France connue

## 23/12 matin : priorité UPC 30 ans (FR / EN)
- `/upc` (filtres : noctali, mentali, français, anglais) : UPC en stock classées port compris.
- Une UPC sonne si elle est parmi les 4 moins chères ou sous 300 € ; sinon résumé et `/upc`. Baisse signalée dès 3 %.
- Voie rapide : UPC d'abord (2 par boutique, 16 au plus) et les 4 moins chères en stock.
- Le bouton de la fiche fait foi contre le catalogue (`bouton_rupture`, `dementi` 1 h).
- Sites signalés sur Pokescam écartés, liste relue deux fois par jour. joelacarte.com = fausse boutique.
- Restock Collector : pages UPC relues à chaque passage.

## 23/12, midi : Mint2Play et faux stocks
- Mint2Play (Dijon, vente à distance, entreprise de 2026) : 2 UPC à 259,90 € en rupture, relues par la voie rapide.
- DestockTCG laisse un bouton d'achat masqué (`d-none`) dans ses fiches en rupture : les éléments masqués sont ignorés.
- Philibert : la fiche reçue par le bot montre un bouton actif même quand le navigateur dit indisponible ; note ajoutée. Ses UPC descellées ne sont plus en vente.
- games-zone.store : arnaque signalée. Oupi : prix hors taxe selon le pays, non ajouté.

## 23/12, 12h30 : recherche Europe
- Prix en forte baisse : tendance Cardmarket Noctali 571 € (11/10) -> 330-350 € ; TCGRadar : 22 boutiques en stock, plus bas 300 € (Hongrie).
- DreamLand (BE) : UPC 299,99 €, livraison BE/NL seulement, demandes fermées. Media Expert (PL) : 1 099,99 zł, retrait magasin.
- Cardmarket refuse le navigateur cloud ; ne pas contourner. Écartés : cardnexus.store, zypheratcg.com, pokekhlass.com, pokestore-france.com.

## 23/12, 13h30 : fiches introuvables et boutiques à contacter
- `plan_du_site` : pour les boutiques sans catalogue lisible, fiches retrouvées dans le sitemap déclaré par robots.txt, deux fois par jour. Résultat dans RAPPORT.md.
- WooCommerce : recherche « ultra premium » d'abord, les autres en rotation ; un site lent garde ce qui a été lu.
- `/contact` : UPC en rupture (ou en magasin seulement) à 360 € max, avec Insta (config `insta`, sinon trouvé sur les pages), téléphone et message à copier. Le bot n'écrit jamais lui-même.
- `retrait` (config ou texte de la fiche : click & collect uniquement) : plus d'alerte. GoRetroGaming et Fairplay concernés.
- `texte` : fiche lue en texte quand elle n'a pas de données structurées (Planet Fantasy, Givet Jouer, Fantasiapelit).
- `/upc` signale les boutiques clés que le bot ne peut plus relire (Next Hobby). Site qui refuse 4 fois de suite : pause triplée.
- Hobby House retirée (liquidation judiciaire). RareCards : 9,95 € vers la France, gratuit dès 300 €. Maximus : conditions BE/NL seulement.

23/12, 14h : date de livraison visible sur les précommandes lointaines, +2 boutiques (Kuro Star, SHCards), PikaPlasma retirée (site disparu), 2 flux de rumeurs morts retirés.

23/12, 14h30 : Mint2Play a répondu (jamais reçu d'UPC) : sortie de /contact (réglage « contacte »), fiches toujours surveillées.

23/12, 20h30 : +Pikoba (NL, UPC en précommande), Next Hobby n'a plus que Mentali.

27/12, 17h15 : Shopify limitait le bot depuis 15h20 (85 boutiques en 429). Lectures deux fois moins nombreuses, coupe-circuit commun (Frein) après 3 refus, pause de 30 min à 4 h. Message silencieux vers 19 h même sans nouveauté.
