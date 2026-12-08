#!/usr/bin/env bash
# Replace the feed definitions before scanning buildroot package metadata.
set -euo pipefail
cd "$(dirname "$0")/.."
test -d feeds/packages/net
test -d feeds/luci/applications
rm -rf feeds/packages/net/daed feeds/luci/applications/luci-app-daed
cp -a PATCH/daed-pkg/daed feeds/packages/net/daed
cp -a PATCH/luci-app-daed feeds/luci/applications/luci-app-daed

python3 scripts/fetch-rust-daed-payload.py "$@"
./scripts/feeds update -i packages luci
./scripts/feeds install -f -p packages daed
./scripts/feeds install -f -p luci luci-app-daed
test "$(readlink -f package/feeds/packages/daed)" = "$PWD/feeds/packages/net/daed"
test "$(readlink -f package/feeds/luci/luci-app-daed)" = "$PWD/feeds/luci/applications/luci-app-daed"
rm -f tmp/info/.scan-packageinfo.stamp tmp/.packageinfo tmp/info/.packageinfo-feeds_packages_daed tmp/info/.packageinfo-feeds_luci_luci-app-daed
