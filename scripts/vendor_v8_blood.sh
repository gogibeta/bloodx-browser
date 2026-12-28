#!/usr/bin/env sh
set -eu
COMMIT="4ea6687dbed81d2da41e94b1e7ba8101ec476811"
DEST="deps/v8-blood"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone --filter=blob:none https://github.com/yvescomputer/v8-blood.git "$TMP/v8-blood"
git -C "$TMP/v8-blood" checkout --detach "$COMMIT"
rm -rf "$DEST"
mkdir -p "$DEST/src"
cp "$TMP/v8-blood/LICENSE" "$DEST/LICENSE"
cp "$TMP/v8-blood/LICENSE.v8" "$DEST/LICENSE.v8"
cp -R "$TMP/v8-blood/licenses" "$DEST/licenses"
sed '/entry:/d' "$TMP/v8-blood/package.blood" > "$DEST/package.blood"
cp -R "$TMP/v8-blood/src/"* "$DEST/src/"
rm -rf "$DEST/src/d8" "$DEST/src/test262"
find "$DEST/src" -type f \( -name '*_tests.blood' -o -name '*_test.blood' -o -name 'tests.blood' \) -delete
rm -f "$DEST/src/interpreter/bytecode_expectations.blood"       "$DEST/src/regexp/gen/gen_unicode_tables.blood"       "$DEST/src/regexp/oracle/oracle.blood"
echo "Vendored v8-blood @ $COMMIT into $DEST ($(find "$DEST/src" -name '*.blood' | wc -l) library files)."
