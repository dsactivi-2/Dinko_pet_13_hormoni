#!/usr/bin/env bash
# Run after sync_docs.py in a full checkout of main.
set -euo pipefail
branch=automation/docs-sync
title='docs: Projektunterlagen synchronisieren'
git add -- README.md AGENTS.md CHANGELOG.md docs/ablaeufe/ docs/INDEX.md docs/architecture.md docs/kampagne.md
if git diff --cached --quiet; then
  exit 0
fi

# Use the generated tree on current main. Keep the previous bot commit as
# a parent so repeated updates can use an ordinary fast-forward push.
tree=$(git write-tree)
parents=(-p HEAD)
remote=$(git ls-remote --heads origin "refs/heads/$branch")
if [[ -n $remote ]]; then
  git fetch origin "refs/heads/$branch"
  previous=$(git rev-parse FETCH_HEAD)
  if ! git merge-base --is-ancestor "$previous" HEAD; then
    parents+=(-p "$previous")
  fi
fi
if [[ -z $remote ]] || [[ $(git rev-parse "$previous^{tree}") != "$tree" ]] || ! git merge-base --is-ancestor HEAD "$previous"; then
  commit=$(git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit-tree "$tree" "${parents[@]}" -m "$title")
  git push origin "$commit:refs/heads/$branch"
fi
existing=$(gh pr list --base main --head "$branch" --state open --json number --jq 'length')
if [[ $existing == 0 ]]; then
  gh pr create --base main --head "$branch" --title "$title" --body 'Aktueller Dokumentindex, Paketstand, Testmodule, Gesprächswerkzeuge und Änderungshistorie aus main. Fachliche Änderungen bitte im Review prüfen.'
fi
