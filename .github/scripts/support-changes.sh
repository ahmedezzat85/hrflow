#!/usr/bin/env bash
# Reads changed file paths (one per line) on stdin and prints which Support checks a pull request needs:
#   support=true|false     tests, scans          (Support code, platform_kit, this pipeline)
#   boundaries=true|false  module boundary check (also any HRFlow Python change)
#   stack=true|false       test stack            (also the test stack files, HRFlow's images, its platform link and
#                                                 its Google sign-in, which the test stack signs in through)
#   frontend=true|false    support/fe checks     (also HRFlow's colour tokens, which the pages are built from)
# Documentation (Markdown anywhere, or anything under docs/) never needs them.
set -euo pipefail
CODE=$(grep -vE '(\.md$|^docs/)' || true)
has() { echo "$CODE" | grep -qE "$1" && echo true || echo false; }
SUPPORT=$(has '^(support/|libs/platform_kit/|\.github/workflows/support-ci\.yml$|\.github/scripts/support-changes\.sh$)')
if [ "$SUPPORT" = true ]; then B=true; else B=$(has '^be/.*\.py$'); fi
if [ "$SUPPORT" = true ]; then S=true; else S=$(has '^(deploy/test/|deploy/prod/Dockerfile\.(app|web)$|be/requirements\.txt$|be/platform_link/|be/(main|config|models_db|auth|google_oauth)\.py$|be/routers/auth\.py$|be/migrations/|fe/api\.js$)'); fi
if [ "$SUPPORT" = true ]; then F=true; else F=$(has '^fe/src/styles/tokens\.css$'); fi
echo "support=$SUPPORT"
echo "boundaries=$B"
echo "stack=$S"
echo "frontend=$F"
