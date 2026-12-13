#!/usr/bin/env bash
# Builds the R2 endpoint from the R2_ACCOUNT_ID secret and saves it for later steps.
#
# Pasted values sometimes carry a stray newline or space, or the whole endpoint URL instead of
# the bare account ID. This cleans those up, and fails with a clear message (never the value)
# if what's left isn't a 32-character Cloudflare account ID.
set -euo pipefail

raw="${R2_ACCOUNT_ID:-}"
if [ -z "$raw" ]; then
  echo "::error::R2_ACCOUNT_ID secret is missing. See docs/weekly-video.md."
  exit 1
fi

id="$(printf '%s' "$raw" | tr -d '[:space:]')"
id="${id#https://}"
id="${id#http://}"
id="${id%%/*}"
id="${id%.r2.cloudflarestorage.com}"
id="$(printf '%s' "$id" | tr '[:upper:]' '[:lower:]')"

if ! printf '%s' "$id" | grep -Eq '^[0-9a-f]{32}$'; then
  echo "::error::R2_ACCOUNT_ID doesn't look like a Cloudflare account ID (32 letters and numbers, 0-9 and a-f). After cleanup it is ${#id} characters long. Copy the Account ID from the R2 overview page and set the secret again."
  exit 1
fi

echo "::add-mask::$id"
echo "R2_ENDPOINT=https://$id.r2.cloudflarestorage.com" >> "$GITHUB_ENV"

# The key pair gets the same whitespace cleanup.
for name in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY; do
  value="$(printf '%s' "${!name:-}" | tr -d '[:space:]')"
  if [ -z "$value" ]; then
    echo "::error::$name (from the R2 secrets) is missing. See docs/weekly-video.md."
    exit 1
  fi
  # R2 access key IDs are 32 characters and secret access keys are 64.
  want=32; secret=R2_ACCESS_KEY_ID
  [ "$name" = AWS_SECRET_ACCESS_KEY ] && want=64 && secret=R2_SECRET_ACCESS_KEY
  if [ "${#value}" -ne "$want" ]; then
    echo "::error::$secret should be $want characters but is ${#value}. Copy it again from the R2 API token page and set the secret again."
    exit 1
  fi
  echo "::add-mask::$value"
  echo "$name=$value" >> "$GITHUB_ENV"
done
echo "R2 endpoint and keys are set."
