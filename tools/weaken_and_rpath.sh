#!/bin/bash
# 给 fat dylib 的每个 slice 补 rpath 并把 CydiaSubstrate 依赖降为 weak。
# 用法: weaken_and_rpath.sh <in.dylib> <out.dylib> [额外 install-name 变更: old new]
set -e
TC=~/theos/toolchain/linux/iphone/bin
LIPO=$TC/llvm-lipo
INT=$TC/llvm-install-name-tool
IN="$1"; OUT="$2"; OLD="${3:-}"; NEW="${4:-}"
TMP=$(mktemp -d)
ARCHS=$($LIPO -archs "$IN")
i=0
for a in $ARCHS; do
  $LIPO -thin "$a" "$IN" -output "$TMP/s$i"
  $INT -add_rpath "@loader_path/../../../Library/Frameworks" "$TMP/s$i" 2>/dev/null || true
  $INT -add_rpath "@loader_path/../../../usr/lib" "$TMP/s$i" 2>/dev/null || true
  $INT -add_rpath "@loader_path/.jbroot/Library/Frameworks" "$TMP/s$i" 2>/dev/null || true
  if [ -n "$OLD" ]; then $INT -change "$OLD" "$NEW" "$TMP/s$i"; fi
  python3 "$(dirname "$0")/weaken_substrate.py" "$TMP/s$i"
  i=$((i+1))
done
$LIPO -create "$TMP"/s* -output "$OUT"
rm -rf "$TMP"
echo "patched -> $OUT ($($LIPO -archs "$OUT"))"
