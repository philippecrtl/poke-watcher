# poke-watcher
Radar personnel de restocks Pokémon : GitHub Actions vérifie des fiches produits et envoie les alertes sur Telegram.

- `poke.py` : le programme. `config.json` : produits, prix maximum, boutiques.
- Branche `etat` : `RAPPORT.md` (boutiques qui marchent ou bloquent) et la mémoire du bot.
- Secrets GitHub nécessaires : `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`. Jamais dans le code.
- Tests : `python3 -m unittest discover tests`

Le bot n'achète rien, respecte robots.txt et n'essaie pas de contourner un blocage.
