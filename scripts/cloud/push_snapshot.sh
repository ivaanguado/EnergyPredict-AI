#!/usr/bin/env bash
# Force-push the contents of a directory as a single orphan commit.
#
#   scripts/cloud/push_snapshot.sh <branch> <directory> <message>
#
# Used by .github/workflows/cloud-worker.yml (through scripts/cloud/state.sh
# for the encrypted state). Each branch always holds one commit, so history
# does not grow. The working tree and the current branch are not touched.
#
# Content allowlist (defence in depth against publishing private data):
#   worker-state    only state.db.gpg
#   published-data  manifest.json plus predictions.csv / metrics.csv;
#                   observations.csv only with
#                   ENERGYPREDICT_OBSERVATIONS_LICENSE_CONFIRMED=true
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/cloud/lib.sh
. "$here/lib.sh"

[ $# -eq 3 ] || { echo "usage: $0 <branch> <directory> <message>" >&2; exit 64; }
branch="$1"
source_dir="$2"
message="$3"

[ -d "$source_dir" ] || { echo "Missing directory: $source_dir" >&2; exit 1; }

case "$branch" in
  "$STATE_BRANCH") allowed=("$STATE_FILE"); required="$STATE_FILE" ;;
  "$PUBLICATION_BRANCH")
    allowed=(manifest.json predictions.csv metrics.csv)
    if [ "${ENERGYPREDICT_OBSERVATIONS_LICENSE_CONFIRMED:-}" = "true" ]; then
      allowed+=(observations.csv)
    fi
    required="manifest.json"
    ;;
  *) echo "Refusing to push to unexpected branch: $branch" >&2; exit 1 ;;
esac

[ -f "$source_dir/$required" ] || { echo "Missing $required in $source_dir" >&2; exit 1; }

while IFS= read -r -d '' entry; do
  name="${entry#"$source_dir"/}"
  ok=false
  for candidate in "${allowed[@]}"; do
    if [ "$name" = "$candidate" ] && [ -f "$entry" ]; then ok=true; fi
  done
  if [ "$ok" != true ]; then
    echo "Refusing to push $name to $branch (not in allowlist)." >&2
    exit 1
  fi
done < <(find "$source_dir" -mindepth 1 -print0)

export GIT_AUTHOR_NAME="github-actions[bot]"
export GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME"
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

GIT_INDEX_FILE="$(mktemp -u)"
export GIT_INDEX_FILE
trap 'rm -f "$GIT_INDEX_FILE"' EXIT

git -c core.autocrlf=false --work-tree="$source_dir" add --all --force .
tree="$(git write-tree)"
commit="$(git commit-tree "$tree" -m "$message")"
git_remote push --quiet --force origin "$commit:refs/heads/$branch"
echo "Pushed $(git rev-parse --short "$commit") to $branch"
