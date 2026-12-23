#!/usr/bin/env bash
# Surveille en continu pendant environ 5 h 20, puis le workflow relance un nouveau passage.
# Dépôt privé : un seul tour, pour ne pas vider le quota de minutes.
set -u
export TZ=Europe/Paris
fin=$(( $(date +%s) + 19200 ))
sha=$(git rev-parse HEAD)
depot="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}"
prive=$(gh api "repos/${GITHUB_REPOSITORY}" --jq .private || echo true)
pousser() {
  ( cd /tmp/etat && rm -rf .git && git init -q -b etat && git add -A \
    && git -c user.name=poke-watcher -c user.email=poke-watcher@users.noreply.github.com commit -qm "Rapport" \
    && git push -qf "$depot" etat ) || echo "rapport non enregistré"
}
while :; do
  debut=$(date +%s)
  timeout 240 python3 poke.py /tmp/etat || echo "tour en échec"
  pousser
  [ "$prive" = "false" ] || { echo "dépôt privé : un seul tour"; exit 0; }
  h=$(date +%-H); pas=300; rapide=110; { [ "$h" -ge 1 ] && [ "$h" -lt 7 ]; } && { pas=900; rapide=240; }
  # Voie rapide entre deux passages complets : fiches les plus attendues et réponses aux commandes.
  while [ $(( debut + pas - $(date +%s) )) -gt $(( rapide + 20 )) ]; do
    sleep "$rapide"; timeout 100 python3 poke.py /tmp/etat rapide || echo "voie rapide en échec"
  done
  pousser      # garde ce que la voie rapide vient de noter, même si une nouvelle version prend le relais
  attente=$(( debut + pas - $(date +%s) )); [ "$attente" -gt 0 ] && sleep "$attente"
  [ "$(date +%s)" -ge "$fin" ] && break
  neuf=$(git ls-remote "$depot" refs/heads/main | cut -f1)
  [ -n "$neuf" ] && [ "$neuf" != "$sha" ] && { echo "nouvelle version : on laisse la place"; break; }
done
# Relève automatique, jusqu'au 31 janvier 2027.
[ "$(date +%Y%m%d)" -le 20270131 ] && gh workflow run veille.yml --repo "$GITHUB_REPOSITORY" --ref main
exit 0
