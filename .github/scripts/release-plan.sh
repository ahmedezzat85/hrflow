#!/usr/bin/env bash
# Works out what the Release workflow releases, and refuses what the branch rules (AGENTS.md, "Branches and Releases")
# do not allow. Reads git only: origin/main, origin/production and the vX.Y.Z tags. Changes nothing.
#   release-plan.sh hotfix                       the tip of production, next patch version
#   release-plan.sh release minor|major [commit] a commit of main (default: the latest), next minor or major version
# Prints branch=, sha=, last= and next= on stdout; explanations go to stderr.
set -euo pipefail
TYPE=${1:-}; BUMP=${2:-}; COMMIT=${3:-}
fail() { echo "$*" >&2; exit 1; }

LIVE=$(git rev-parse -q --verify 'refs/remotes/origin/production^{commit}') || fail "There is no production branch."
MAIN=$(git rev-parse -q --verify 'refs/remotes/origin/main^{commit}') || fail "There is no main branch."
LAST=$(git tag --list 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 || true)
[ -n "$LAST" ] || fail "There is no earlier release tag to count from."
LAST_SHA=$(git rev-parse "refs/tags/$LAST^{commit}")
git merge-base --is-ancestor "$LAST_SHA" "$LIVE" || fail "The last release $LAST is not on production. Find out why before releasing."
IFS=. read -r MAJOR MINOR PATCH <<< "${LAST#v}"

case "$TYPE" in
  hotfix)
    [ -z "$COMMIT" ] || fail "A hotfix always releases the tip of production; leave the commit empty."
    BRANCH=production; SHA=$LIVE
    [ "$SHA" != "$LAST_SHA" ] || fail "Nothing to release: production is already $LAST. Merge the fix into production first."
    NEXT="v$MAJOR.$MINOR.$((PATCH+1))" ;;
  release)
    BRANCH=main; SHA=$MAIN
    if [ -n "$COMMIT" ]; then
      [[ "$COMMIT" =~ ^[0-9a-f]{7,40}$ ]] || fail "Not a commit: $COMMIT"
      SHA=$(git rev-parse -q --verify "$COMMIT^{commit}") || fail "Unknown commit: $COMMIT"
      git merge-base --is-ancestor "$SHA" "$MAIN" || fail "$COMMIT is not on main."
    fi
    [ "$SHA" != "$LIVE" ] || fail "Nothing to release: production is already at $SHA."
    if ! git merge-base --is-ancestor "$LIVE" "$SHA"; then
      if git merge-base --is-ancestor "$SHA" "$LIVE"; then fail "$SHA was already released."; fi
      echo "Not in the commit to release, but on production:" >&2
      git log --oneline "$SHA..$LIVE" >&2
      fail "Merge production back into main with a merge commit (not a squash), then release a commit that contains it."
    fi
    case "$BUMP" in
      minor) NEXT="v$MAJOR.$((MINOR+1)).0" ;;
      major) NEXT="v$((MAJOR+1)).0.0" ;;
      *) fail "A release from main is minor or major; patch versions are hotfixes from production." ;;
    esac ;;
  *) fail "Choose hotfix or release." ;;
esac

echo "$TYPE $NEXT: $SHA from $BRANCH. Last release: $LAST." >&2
printf 'branch=%s\nsha=%s\nlast=%s\nnext=%s\n' "$BRANCH" "$SHA" "$LAST" "$NEXT"
