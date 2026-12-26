"""Check installed Rust daed, including the complete pinned WebUI, geodata, LuCI console and default theme."""
import argparse
import json
from pathlib import Path
import stat
import subprocess

from importlib import import_module
payload = import_module("fetch-rust-daed-payload")

EXPECTED_MENU_TITLES = {
    "admin/status/daed": "Rust DAED",
    "admin/status/daed/overview": "总览",
    "admin/status/daed/log": "日志",
    "admin/status/daed/config": "配置",
    "admin/status/daed/dns": "DNS",
    "admin/status/daed/routing": "路由",
    "admin/status/daed/group": "群组",
    "admin/status/daed/node": "节点",
    "admin/status/daed/subscription": "订阅",
}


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
    for asset in ("usr/share/daed/web/embed-luci.css", "usr/share/daed/web/embed-luci.js"):
        installed_asset = rootfs / asset
        if not installed_asset.is_file() or installed_asset.stat().st_size == 0:
            raise ValueError(f"Required LuCI embed WebUI asset missing or empty: {asset}")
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

    config_lines = set((root / ".config").read_text().splitlines())
    if "CONFIG_PACKAGE_luci-app-daed=y" in config_lines:
        menu_file = rootfs / "usr/share/luci/menu.d/luci-app-daed.json"
        acl_file = rootfs / "usr/share/rpcd/acl.d/luci-app-daed.json"
        menu = json.loads(menu_file.read_text(encoding="utf-8"))
        if "admin/services/daed" in menu:
            raise ValueError("Legacy admin/services/daed menu entry must not exist")
        if set(menu.keys()) != set(EXPECTED_MENU_TITLES.keys()):
            raise ValueError("Installed LuCI daed menu keys differ from expected 8-panel layout")
        for key, title in EXPECTED_MENU_TITLES.items():
            entry = menu[key]
            if entry.get("title") != title:
                raise ValueError(f"Installed LuCI daed menu title differs for {key}")
            if entry.get("action", {}).get("path") != "daed/console":
                raise ValueError(f"Installed LuCI daed action differs for {key}")
            if entry.get("depends", {}).get("acl") != ["luci-app-daed"]:
                raise ValueError(f"Installed LuCI daed ACL dependency differs for {key}")
        view = rootfs / "www/luci-static/resources/view/daed/console.js"
        legacy_view = rootfs / "www/luci-static/resources/view/daed/open.js"
        if not view.is_file() or view.stat().st_size == 0:
            raise ValueError("Installed LuCI daed console.js view missing")
        if legacy_view.exists():
            raise ValueError("Legacy LuCI daed open.js view must not exist")
        acl = json.loads(acl_file.read_text(encoding="utf-8"))
        grant = acl.get("luci-app-daed", {})
        if (grant.get("read", {}).get("ubus", {}).get("rc") != ["list"]
                or grant.get("read", {}).get("uci") != ["daed"]
                or grant.get("write", {}).get("ubus", {}).get("rc") != ["init"]):
            raise ValueError("Installed LuCI daed RPCD ACL differs")
        subprocess.run(["node", root / "scripts/check-daed-launcher.cjs", view, menu_file, acl_file],
                       cwd=root, check=True)

    if "CONFIG_PACKAGE_luci-theme-vantage=y" in config_lines:
        vantage_css = rootfs / "www/luci-static/vantage/vantage.css"
        if not vantage_css.is_file() or vantage_css.stat().st_size == 0:
            raise ValueError("Vantage theme stylesheet missing or empty")
        vantage_default = rootfs / "etc/uci-defaults/95-vantage-default-theme"
        if not vantage_default.is_file():
            raise ValueError("Default Vantage theme uci-defaults script missing")
        raw_default = vantage_default.read_bytes()
        if b"\r\n" in raw_default:
            raise ValueError("Default Vantage theme uci-defaults script contains CRLF")
        mode = stat.S_IMODE(vantage_default.stat().st_mode)
        if not (mode & stat.S_IXUSR):
            raise ValueError(f"Default Vantage theme uci-defaults script is not executable: {mode:o}")
        text_default = raw_default.decode("utf-8")
        for token in (
            "[ -s /www/luci-static/vantage/vantage.css ]",
            "luci.themes.Vantage='/luci-static/vantage'",
            "luci.main.mediaurlbase='/luci-static/vantage'",
        ):
            if token not in text_default:
                raise ValueError(f"Default Vantage theme uci-defaults script missing: {token}")

    print(f"PASS: {control}, pinned static {spec['tag']} ELF, both geodata files, "
          f"{len(actual)} WebUI files (incl. embed-luci), 8-panel LuCI console, "
          f"init, config, backup paths and default Vantage theme.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--rootfs", type=Path)
    args = parser.parse_args()
    verify(args.root.resolve(), args.rootfs.resolve() if args.rootfs else None)
