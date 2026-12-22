# Suivi
## Fait
- Bot, alertes, commandes Telegram, flux de rumeurs, rapport par boutique, tests hors ligne
- Testé depuis GitHub Actions le 22/12 : voir RAPPORT.md sur la branche `etat` pour l'état à jour
## En cours
- TELEGRAM_TOKEN ajouté ; reste TELEGRAM_CHAT_ID (le bot envoie l’identifiant tant qu’il manque)
## Constats
- Bloquent les serveurs GitHub : Fnac, Cultura, King Jouet, Carrefour, Play-In (403), Smyths et Micromania (page anti-robot), JouéClub et La Grande Récré (page vide). On ne contourne pas ; relais : Dealabs, TouteslesBox, Restock Collector.
- Auchan : seules les fiches `/pr-C…` sont suivies (constaté sur une fiche vendue par Auchan ; les autres semblent venir de vendeurs tiers)
- Google News interdit par robots.txt, flux du Crocodeal en panne, cardz.gg en 403
## À faire
- Boutiques à adresse non confirmée : Ludifolie, Kingdultes, Magic Franco, Comptoir des Écoliers ; Amazon (invitations) ; E.Leclerc (fiches en 404)
## À savoir
- Dépôt privé : quota de 2 000 min GitHub Actions par mois, donc 5 min entre passages seulement du 22 au 24 décembre, puis une fois par heure
