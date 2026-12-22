#!/usr/bin/env bash
# Surveille en continu pendant environ 5 h 20, puis le workflow relance un nouveau passage.
# Dépôt privé : un seul tour, pour ne pas vider le quota de minutes.
set -u
export TZ=Europe/Paris
fin=$(( $(date +%s) + 19200 ))
sha=$(git rev-parse HEAD)
depot="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}"
prive=$(gh api "repos/${GITHUB_REPOSITORY}" --jq .private || echo true)
while :; do
  debut=$(date +%s)
  timeout 240 python3 poke.py /tmp/etat || echo "tour en échec"
  ( cd /tmp/etat && rm -rf .git && git init -q -b etat && git add -A \
    && git -c user.name=poke-watcher -c user.email=poke-watcher@users.noreply.github.com commit -qm "Rapport" \
    && git push -qf "$depot" etat ) || echo "rapport non enregistré"
  [ "$prive" = "false" ] || { echo "dépôt privé : un seul tour"; exit 0; }
  h=$(date +%-H); pas=300; { [ "$h" -ge 23 ] || [ "$h" -lt 7 ]; } && pas=900
  attente=$(( debut + pas - $(date +%s) )); [ "$attente" -gt 0 ] && sleep "$attente"
  [ "$(date +%s)" -ge "$fin" ] && break
  neuf=$(git ls-remote "$depot" refs/heads/main | cut -f1)
  [ -n "$neuf" ] && [ "$neuf" != "$sha" ] && { echo "nouvelle version : on laisse la place"; break; }
done
# Relève automatique, jusqu'au 31 janvier 2027.
[ "$(date +%Y%m%d)" -le 20270131 ] && gh workflow run veille.yml --repo "$GITHUB_REPOSITORY" --ref main
exit 0
