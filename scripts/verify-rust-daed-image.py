"""Check installed Rust daed, including the complete pinned WebUI and geodata."""
import argparse
import json
from pathlib import Path
import stat
import subprocess

from importlib import import_module
payload = import_module("fetch-rust-daed-payload")


def verify(root, rootfs):
    if rootfs is None:
        found = [p for p in (root / "build_dir").glob("target-*/root-airoha")
                 if (p / "etc/openwrt_release").is_file()]
        if len(found) != 1:
            raise ValueError(f"Expected one firmware root; found {len(found)}")
        rootfs = found[0]
    control = rootfs / "etc/openwrt_release"
    if not control.is_file() or not control.read_text().strip():
        raise ValueError("Firmware root positive control openwrt_release missing")
    spec = json.loads((root / payload.PAYLOAD).read_text())
    payload.validate_binary(rootfs / "usr/bin/daed", spec)

    staged = root / "feeds/packages/net/daed/prebuilt-data"
    expected = {p.relative_to(staged) for p in staged.rglob("*") if p.is_file()}
    if {Path(p) for p in payload.REQUIRED} - expected:
        raise ValueError("Verified build payload unavailable")
    web = rootfs / payload.WEB_ROOT
    actual = {p.relative_to(rootfs) for p in web.rglob("*") if p.is_file()}
    if actual != {p for p in expected if str(p).startswith(payload.WEB_ROOT)}:
        raise ValueError("Installed WebUI inventory differs from the release")
    if len(actual) != spec["web_files"]:
        raise ValueError("Installed WebUI file count differs from the release")
    for name in sorted(expected):
        installed = rootfs / name
        if payload.sha256(installed.read_bytes()) != payload.sha256((staged / name).read_bytes()):
            raise ValueError(f"Installed release payload differs: {name}")
        mode = stat.S_IMODE(installed.stat().st_mode)
        wanted = 0o755 if str(name) == "usr/bin/daed" else 0o644
        if mode != wanted:
            raise ValueError(f"Installed release payload mode differs: {name}: {mode:o}")

    integration = root / "PATCH/daed-pkg/daed/files"
    for name in ("etc/init.d/daed", "etc/config/daed", "lib/upgrade/keep.d/daed"):
        if (rootfs / name).read_bytes() != (integration / name).read_bytes():
            raise ValueError(f"Installed integration file differs: {name}")
    subprocess.run(["bash", root / "scripts/check-daed-init.sh", rootfs / "etc/init.d/daed"],
                   cwd=root, check=True)
    if "CONFIG_PACKAGE_luci-app-daed=y" in (root / ".config").read_text().splitlines():
        menu = json.loads((rootfs / "usr/share/luci/menu.d/luci-app-daed.json").read_text())
        if menu["admin/services/daed"]["action"]["path"] != "daed/open":
            raise ValueError("Installed LuCI daed action differs")
        view = rootfs / "www/luci-static/resources/view/daed/open.js"
        subprocess.run(["node", root / "scripts/check-daed-launcher.cjs", view],
                       cwd=root, check=True)
        json.loads((rootfs / "usr/share/rpcd/acl.d/luci-app-daed.json").read_text())
    print(f"PASS: {control}, pinned static {spec['tag']} ELF, both geodata files, "
          f"{len(actual)} WebUI files, init, config and backup paths.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--rootfs", type=Path)
    args = parser.parse_args()
    verify(args.root.resolve(), args.rootfs.resolve() if args.rootfs else None)
