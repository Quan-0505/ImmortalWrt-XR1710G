"""Verify XR1710G FIT integrity and compare board invariants with a reference FIT."""
import argparse
import binascii
import hashlib
import json
from pathlib import Path
import struct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cells(value):
    return list(struct.unpack(f">{len(value) // 4}I", value))


def strings(value):
    return value.rstrip(b"\0").decode().split("\0")


def parse_fdt(blob):
    magic, size, off_struct, off_strings, _, _, _, _, size_strings, size_struct = (
        struct.unpack_from(">10I", blob)
    )
    require(magic == 0xd00dfeed and size <= len(blob)
            and off_struct + size_struct <= size and off_strings + size_strings <= size,
            "Invalid FDT header")
    nodes = {}
    stack = []
    cursor = off_struct
    while cursor < off_struct + size_struct:
        token, = struct.unpack_from(">I", blob, cursor)
        cursor += 4
        if token == 1:
            end = blob.index(b"\0", cursor, off_struct + size_struct)
            stack.append(blob[cursor:end].decode())
            nodes["/".join(stack) or "/"] = {}
            cursor = (end + 4) & ~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, offset = struct.unpack_from(">II", blob, cursor)
            cursor += 8
            name_at = off_strings + offset
            end = blob.index(b"\0", name_at, off_strings + size_strings)
            nodes["/".join(stack) or "/"][blob[name_at:end].decode()] = blob[cursor:cursor+length]
            cursor = (cursor + length + 3) & ~3
        elif token == 9:
            require(not stack, "Unbalanced FDT nodes")
            return nodes, size
        elif token != 4:
            raise ValueError(f"Unexpected FDT token {token}")
    raise ValueError("Missing FDT end token")


def fit_images(blob):
    nodes, fit_size = parse_fdt(blob)
    images = {}
    for path, props in nodes.items():
        if not path.startswith("/images/") or path.count("/") != 2:
            continue
        name = path.rsplit("/", 1)[-1]
        if "data" in props:
            data = props["data"]
        else:
            size, = cells(props["data-size"])
            if "data-position" in props:
                start, = cells(props["data-position"])
            else:
                start, = cells(props["data-offset"])
                start += (fit_size + 3) & ~3
            require(start >= fit_size and start + size <= len(blob), f"Invalid range for {name}")
            data = blob[start:start+size]
        hashes = {}
        for node, attrs in nodes.items():
            if not node.startswith(path + "/hash"):
                continue
            algorithm, = strings(attrs["algo"])
            actual = (struct.pack(">I", binascii.crc32(data)) if algorithm == "crc32"
                      else hashlib.new(algorithm, data).digest())
            require(actual == attrs["value"], f"{algorithm} FIT hash mismatch for {name}")
            hashes[algorithm] = actual.hex()
        require({"crc32", "sha1"} <= hashes.keys(), f"Missing FIT hashes for {name}")
        images[name] = (data, hashes)
    require({"kernel-1", "fdt-1", "rootfs-1"} <= images.keys(), "Expected kernel, fdt-1 and rootfs")
    return nodes, images


def board_evidence(data, layout):
    nodes, _ = parse_fdt(data)
    compatible = strings(nodes["/"]["compatible"])
    board = "gemtek,xr1710g" + ("-ubi" if layout == "ubi" else "")
    require(compatible[0] == board, f"Expected {board}, got {compatible}")
    partitions = {}
    nand_size = 512 * 1024**2
    for name, attrs in nodes.items():
        parent = nodes.get(name.rpartition("/")[0], {})
        if parent.get("compatible") != b"fixed-partitions\0" or "label" not in attrs or "reg" not in attrs:
            continue
        label, = strings(attrs["label"])
        start, size = cells(attrs["reg"])
        end = nand_size if layout == "ubi" and label == "ubi" and size == 0 else start + size
        require(start < end <= nand_size, f"Invalid NAND range for {label}")
        require(label not in partitions, f"Duplicate partition {label}")
        partitions[label] = {"start": start, "size": size, "end": end}
    ranges = sorted((p["start"], p["end"], name) for name, p in partitions.items())
    require(bool(ranges), "No fixed NAND partitions")
    require(all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])),
            "Overlapping NAND partitions")
    mdio = "/soc/switch@1fb58000/mdio"
    phy5 = nodes[mdio + "/ethernet-phy@5"]
    phy8 = nodes[mdio + "/ethernet-phy@8"]
    phy = {name: {"reset-before-id-read": "reset-before-id-read" in p,
                  "realtek,patch-rtk-serdes": "realtek,patch-rtk-serdes" in p,
                  "reg": cells(p["reg"])}
           for name, p in (("phy5", phy5), ("phy8", phy8))}
    require(phy["phy5"] == {"reset-before-id-read": False, "realtek,patch-rtk-serdes": True,
                            "reg": [5]} and phy["phy8"]["reg"] == [8], "Unexpected PHY properties")
    require(not phy["phy8"]["reset-before-id-read"], "phy8 control contains an unexpected reset")
    npu = nodes["/soc/npu@1e900000"]
    pool = nodes["/reserved-memory/dma-pool@84a00000"]
    status, = strings(npu["status"])
    dma_index = strings(npu["memory-region-names"]).index("dma")
    dma_handle = cells(npu["memory-region"])[dma_index]
    require(status == "okay" and dma_handle == cells(pool["phandle"])[0]
            and strings(pool["compatible"]) == ["shared-dma-pool"] and "no-map" in pool,
            "Unexpected NPU DMA pool or status")
    max_opp = max(struct.unpack(">Q", p["opp-hz"])[0] for p in nodes.values() if "opp-hz" in p)
    require(max_opp == 1_300_000_000, f"Unexpected maximum OPP {max_opp}")
    return {
        "board": board, "dtb_nodes": len(nodes), "partitions": partitions, "phy": phy,
        "positive_control": "phy5 contains realtek,patch-rtk-serdes",
        "npu": {"status": status, "dma_pool_reg_cells": cells(pool["reg"]), "no_map": True,
                "dma_coherent": "dma-coherent" in npu or "dma-coherent" in nodes["/soc"]},
        "max_opp_hz": max_opp,
    }


def inspect(path, layout):
    blob = path.read_bytes()
    nodes, images = fit_images(blob)
    board = board_evidence(images["fdt-1"][0], layout)
    return {"file": path.name, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest(),
            "fit_nodes": len(nodes),
            "subimages": {name: {"bytes": len(data), "hashes": hashes}
                          for name, (data, hashes) in images.items()}, **board}, images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--layout", required=True, choices=("factory", "ubi"))
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    before, _ = inspect(args.baseline, args.layout)
    after, images = inspect(args.image, args.layout)
    for field in ("board", "partitions", "phy", "npu", "max_opp_hz"):
        require(before[field] == after[field], f"{field} changed relative to the baseline")
    if args.extract:
        args.extract.mkdir(parents=True, exist_ok=True)
        (args.extract / "fdt-1.dtb").write_bytes(images["fdt-1"][0])
        (args.extract / "rootfs.squashfs").write_bytes(images["rootfs-1"][0])
    print(json.dumps({"layout": args.layout, "baseline": before, "candidate": after,
                      "dtb_node_delta": after["dtb_nodes"] - before["dtb_nodes"]}, indent=2))


if __name__ == "__main__":
    main()
