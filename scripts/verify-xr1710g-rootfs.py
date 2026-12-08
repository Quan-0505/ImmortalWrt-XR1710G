"""Inspect the XR1710G theme, AppDPI and kernel settings in a built image."""
import argparse
from fnmatch import fnmatchcase
import json
from pathlib import Path
import stat

from importlib import import_module
daed = import_module("verify-rust-daed-image")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def check(root, rootfs, manifest, kernel):
    daed.verify(root, rootfs)
    packages = dict(line.split(" - ", 1) for line in manifest.read_text().splitlines() if line)
    expected = {
        "daed": "3.2.4-r1",
        "luci-app-daed": "3.2.4-r1",
        "luci-theme-vantage": "1.3.2-r1",
        "luci-app-vantage": "1.3.2-r1",
        "luci-i18n-vantage-zh-cn": "1.3.2-r1",
        "luci-i18n-vantage-theme-zh-cn": "1.3.2-r1",
        "appdpi": "2026.12.07-r982",
        "appdpi-rulepack": "20261204.153410-r1",
        "luci-app-appdpi": "2026.12.07-r982",
        "luci-i18n-appdpi-zh-cn": "2026.12.07-r982",
    }
    for name, version in expected.items():
        need(packages.get(name) == version, f"{name}: expected {version}, got {packages.get(name)}")
    need(packages["kernel"].startswith("6.18.66~"), f"Unexpected kernel {packages['kernel']}")
    forbidden = {"kixdns", "kixdns-stats", "luci-app-kixdns"}
    need(not forbidden & packages.keys(), "KIX DNS package installed")
    config = set(kernel.read_text().splitlines())
    config_required = ["NETKIT", "DEBUG_INFO_BTF", "BPF", "BPF_SYSCALL", "BPF_JIT",
                       "VETH", "NET_CLS_ACT", "NET_SCH_INGRESS", "NET_CLS_BPF", "NET_AIROHA_NPU"]
    for symbol in config_required:
        need(f"CONFIG_{symbol}=y" in config, f"Missing CONFIG_{symbol}=y")

    theme = rootfs / "www/luci-static/vantage"
    entries = list(theme.rglob("*"))
    need(any(path.suffix == ".css" for path in entries), "Vantage CSS positive control missing")
    for path in [theme, *entries]:
        mask = 0o555 if path.is_dir() else 0o444
        need(path.stat().st_mode & mask == mask, f"uhttpd cannot read or traverse {path}")
    defaults = rootfs / "etc/uci-defaults/91-xr1710g-theme.sh"
    mode = defaults.stat().st_mode
    need(mode & stat.S_IXUSR and "luci.main.mediaurlbase='/luci-static/vantage'" in defaults.read_text(),
         "Vantage default theme setup missing")

    acl = json.loads((rootfs / "usr/share/rpcd/acl.d/luci-app-appdpi.json").read_text())
    grants = acl["luci-app-appdpi"]
    for directory in ("/var/run/appdpi", "/tmp/run/appdpi"):
        for name in ("devices.json", "ips.json"):
            key = f"{directory}/{name}"
            need(grants["read"]["file"].get(key) == ["read"], f"Missing read access for {key}")
            need(not any(fnmatchcase(key, rule)
                         for rule in grants.get("write", {}).get("file", {})), f"Writable ACL: {key}")
    for name in ("etc/init.d/appdpi", "usr/lib/appdpi/update-geoip.sh", "usr/lib/appdpi/data-update.sh"):
        script = rootfs / name
        need(b"\r\n" not in script.read_bytes(), f"CRLF in {name}")
    for name in ("usr/bin/appdpi", "usr/lib/appdpi/appdpi_tc.o", "etc/appdpi/panabit.rulepack"):
        need((rootfs / name).stat().st_size > 0, f"AppDPI file missing: {name}")
    print(json.dumps({"packages": {name: packages[name] for name in [*expected, "kernel"]},
                      "kernel_symbols": config_required, "vantage_entries": len(entries),
                      "vantage_default": str(defaults.relative_to(rootfs)),
                      "appdpi_statistics_acl": "devices.json and ips.json read only",
                      "kix_dns_packages": []}, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rootfs", required=True, type=Path)
    cli.add_argument("--manifest", required=True, type=Path)
    cli.add_argument("--kernel-config", required=True, type=Path)
    args = cli.parse_args()
    check(Path.cwd(), args.rootfs.resolve(), args.manifest, args.kernel_config)
