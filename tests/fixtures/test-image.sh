#!/usr/bin/env bash
set -euo pipefail
container=$(docker create "$TEST_IMAGE")
tmp=$(mktemp -d)
trap 'docker rm -f "$container" >/dev/null; rm -rf "$tmp"' EXIT
docker cp "$container:/message.txt" "$tmp/message.txt"
cmp tests/fixtures/image/message.txt "$tmp/message.txt"
