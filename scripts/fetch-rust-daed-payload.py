"""Stage only the verified Rust daed binary, geodata and complete WebUI."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tarfile
import urllib.request

PAYLOAD = "PATCH/daed-pkg/payload.json"
REQUIRED = {
    "usr/bin/daed",
    "usr/share/daed/geoip.dat",
    "usr/share/daed/geosite.dat",
    "usr/share/daed/web/index.html",
    "usr/share/daed/web/embed-luci.css",
    "usr/share/daed/web/embed-luci.js",
}
WEB_ROOT = "usr/share/daed/web/"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def validate_binary(path, spec):
    binary = path.read_bytes()
    if sha256(binary) != spec["binary_sha256"]:
        raise ValueError("Rust daed binary SHA256 mismatch")
    if binary[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", binary, 18)[0] != 183:
        raise ValueError("Expected little-endian ELF64 AArch64")
    headers = subprocess.run(["readelf", "-lW", "-dW", path], check=True,
                             capture_output=True, text=True).stdout
    if not re.search(r"^\s+LOAD\s", headers, re.M) or re.search(r"\bINTERP\b|\(NEEDED\)", headers):
        raise ValueError("Expected static AArch64 ELF with PT_LOAD and no INTERP/NEEDED")
    if spec["binary_version"].encode() not in binary or spec["ui_revision"].encode() not in binary:
        raise ValueError("Pinned daemon or WebUI version marker missing")


def read_payload(root, archive):
    spec = json.loads((root / PAYLOAD).read_text())
    if archive:
        raw = archive.read_bytes()
    else:
        url = (f"https://github.com/{spec['repository']}/releases/download/"
               f"{spec['tag']}/{spec['asset']}")
        with urllib.request.urlopen(url, timeout=180) as response:
            raw = response.read()
    if sha256(raw) != spec["archive_sha256"]:
        raise ValueError("Pinned public archive SHA256 mismatch")

    payload = {}
    # The upstream APK uses multiple concatenated gzip streams with tar padding.
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz", ignore_zeros=True) as package:
        for member in package:
            name = member.name.removeprefix("./")
            if name not in REQUIRED and not name.startswith(WEB_ROOT):
                continue
            if member.isdir():
                continue
            if not member.isfile() or ".." in PurePosixPath(name).parts or name in payload:
                raise ValueError(f"Unexpected archive member: {name}")
            payload[name] = package.extractfile(member).read()

    if REQUIRED - payload.keys() or any(not blob for blob in payload.values()):
        raise ValueError("Required Rust daed payload files are missing or empty")
    web_paths = sorted(name for name in payload if name.startswith(WEB_ROOT))
    if len(web_paths) != spec["web_files"]:
        raise ValueError("Unexpected WebUI file count")
    index = payload[WEB_ROOT + "index.html"].decode()
    assets = re.findall(r'(?:src|href)="\./([^"]+)"', index)
    if not assets or any(WEB_ROOT + name not in payload for name in assets):
        raise ValueError("index.html references absent WebUI assets")
    return spec, payload


def prepare(root, archive):
    spec, payload = read_payload(root, archive)
    destination = root / "feeds/packages/net/daed/prebuilt-data"
    if destination.exists():
        raise ValueError("Refresh the daed feed overlay before staging its payload")
    for name, data in payload.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755 if name == "usr/bin/daed" else 0o644)
    validate_binary(destination / "usr/bin/daed", spec)
    print(f"PASS: {spec['tag']} static AArch64, pinned archive and ELF, "
          f"{spec['web_files']} WebUI files and both geodata files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    prepare(args.root.resolve(), args.archive)
