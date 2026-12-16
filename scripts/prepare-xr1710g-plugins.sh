#!/usr/bin/env bash
# Use caller-supplied snapshots and keep private source out of the Git tree.
set -euo pipefail
cd "$(dirname "$0")/.."
vantage=$(realpath "${1:?Vantage checkout required}")
appdpi=$(realpath "${2:?AppDPI source snapshot required}")
test "$(git -C "$vantage" rev-parse HEAD)" = c17fd6bc6369f9ba9a4d917eeaf8e1c909ddef78
test -s "$appdpi/src/bpf/appdpi_tc.o"
test -s "$appdpi/rules/panabit.rulepack"

dest=package/feeds/xr1710g
mkdir -p "$dest"
for name in luci-theme-vantage luci-app-vantage; do
    rm -rf "$dest/$name"
    cp -a "$vantage/$name" "$dest/$name"
    sed -i 's/^PKG_VERSION:=1\.3\.1$/PKG_VERSION:=1.3.2/' "$dest/$name/Makefile"
    grep -Fxq 'PKG_VERSION:=1.3.2' "$dest/$name/Makefile"
    find "$dest/$name" -type d -exec chmod a+rx {} +
    find "$dest/$name" -type f -exec chmod a+r {} +
done

# The source snapshot is obtained through GitHub's commit-addressed archive.
# Match upstream's UTC commit date and history count even without .git.
sed -i 's/^APPDPI_VERSION:=.*/APPDPI_VERSION:=2026.12.16/; s/^APPDPI_RELEASE:=.*/APPDPI_RELEASE:=1001/' \
    "$appdpi/openwrt/appdpi/Makefile"
# This ImmortalWrt tree names the libgcc runtime package libgcc.
sed -i 's/+libgcc1 /+libgcc /g' "$appdpi/openwrt/appdpi/Makefile"
for name in appdpi appdpi-rulepack; do
    ln -sfnT "$appdpi/openwrt/$name" "$dest/$name"
done
python3 - "$appdpi" <<'PY'
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
for directory in (root / "scripts", root / "openwrt"):
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        content = path.read_bytes()
        if (path.suffix in (".sh", ".init") or content.startswith(b"#!")) and b"\r\n" in content:
            path.write_bytes(content.replace(b"\r\n", b"\n"))

# OpenWrt runs APK post-install hooks on the build host with IPKG_INSTROOT.
# Runtime maintenance in the upstream hook must run only on the router.
recipe = root / "openwrt/appdpi/Makefile"
text = recipe.read_text()
marker = "define Package/appdpi/postinst\n#!/bin/sh\n"
guard = '[ -z "$${IPKG_INSTROOT:-}" ] || exit 0\n'
if marker + guard not in text:
    if text.count(marker) != 1:
        raise ValueError("AppDPI post-install hook changed")
    recipe.write_text(text.replace(marker, marker + guard))

path = root / "openwrt/appdpi/files/luci/acl.d/luci-app-appdpi.json"
acl = json.loads(path.read_text())
permissions = acl["luci-app-appdpi"]
for directory in ("/var/run/appdpi", "/tmp/run/appdpi"):
    for name in ("devices.json", "ips.json"):
        key = f"{directory}/{name}"
        permissions["read"]["file"][key] = ["read"]
        if key in permissions.get("write", {}).get("file", {}):
            raise ValueError(f"unexpected write access to {key}")
path.write_text(json.dumps(acl, indent=1, ensure_ascii=False) + "\n")
PY
rm -f tmp/info/.scan-packageinfo.stamp tmp/.packageinfo tmp/info/.packageinfo-feeds_xr1710g_*
