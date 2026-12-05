#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${PROJECT_DIR}/bin/apple_gainmap_writer"
MODULE_CACHE="${TMPDIR:-/tmp}/hdr-converter-swift-module-cache"
mkdir -p "$(dirname "$TARGET")" "$MODULE_CACHE"

if ! command -v swiftc >/dev/null 2>&1; then
  echo "Xcode Command Line Tools are required to build the Apple Gain Map encoder." >&2
  exit 1
fi

ARCH="$(uname -m)"
swiftc -module-cache-path "$MODULE_CACHE" -target "${ARCH}-apple-macosx15.0" -O \
  "$PROJECT_DIR/scripts/apple_gainmap_writer.swift" \
  -o "$TARGET"
chmod 755 "$TARGET"
echo "Built $TARGET"
