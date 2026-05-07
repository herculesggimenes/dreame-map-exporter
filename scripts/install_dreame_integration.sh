#!/usr/bin/env bash
set -euo pipefail

VERSION="${DREAME_VACUUM_VERSION:-v2.0.0b23}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

mkdir -p "$ROOT/config/custom_components"

curl -L "https://github.com/Tasshack/dreame-vacuum/archive/refs/tags/${VERSION}.tar.gz" \
  | tar -xz -C "$TMP_DIR"

rm -rf "$ROOT/config/custom_components/dreame_vacuum"
cp -R "$TMP_DIR/dreame-vacuum-${VERSION#v}/custom_components/dreame_vacuum" \
  "$ROOT/config/custom_components/dreame_vacuum"

echo "Installed Tasshack/dreame-vacuum ${VERSION} into config/custom_components/dreame_vacuum"

