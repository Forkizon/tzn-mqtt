#!/usr/bin/env python3
"""Make the CycloneDX SBOM from cargo-cyclonedx match one release binary.

cargo-cyclonedx resolves features like `cargo metadata`, which merges in the
features that dev-dependencies enable. Its SBOM can therefore list crates that
are not in the release binary (for example crates only enabled by features
that test dependencies turn on). This script keeps only the crates that
`cargo tree -e normal --target <triple>` resolves, which is what
`cargo build --release` links, and fails if that list has a crate the SBOM
does not.

It also adds the statically linked components that are not crates: musl
libc, the Rust standard library and LLVM libunwind.

usage: sbom.py --target <triple> --version <release> --musl-version <x.y.z>
               --input <cargo-cyclonedx.json> --output <sbom.json>
"""

import argparse
import json
import subprocess
import sys


def linked_crates(target):
    """(name, version) of every crate the release build links for target."""
    out = subprocess.run(
        ["cargo", "tree", "--locked", "--target", target, "-e", "normal",
         "--prefix", "none", "--format", "{p}"],
        check=True, capture_output=True, text=True).stdout
    crates = set()
    for line in out.splitlines():
        # "name vX.Y.Z", optionally followed by " (source)" or " (*)".
        fields = line.split()
        if len(fields) >= 2 and fields[1].startswith("v"):
            crates.add((fields[0], fields[1][1:]))
    return crates


def rustc_version():
    # "rustc 1.98.0 (hash date)" -> "1.98.0"
    out = subprocess.run(["rustc", "--version"], check=True,
                         capture_output=True, text=True).stdout
    return out.split()[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--musl-version", required=True)
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    with open(args.input) as f:
        bom = json.load(f)

    root = bom["metadata"]["component"]
    linked = linked_crates(args.target)
    linked.discard((root["name"], root["version"]))

    kept, dropped = [], []
    for c in bom.get("components", []):
        (kept if (c["name"], c.get("version")) in linked else dropped).append(c)

    missing = linked - {(c["name"], c.get("version")) for c in kept}
    if missing:
        sys.exit("SBOM is missing linked crates: "
                 + ", ".join(f"{n} {v}" for n, v in sorted(missing)))
    for c in dropped:
        print(f"dropped (not linked for {args.target}): "
              f"{c['name']} {c.get('version')}", file=sys.stderr)

    refs = {c["bom-ref"] for c in kept} | {root["bom-ref"]}
    deps = []
    for d in bom.get("dependencies", []):
        if d["ref"] in refs:
            deps.append({"ref": d["ref"],
                         "dependsOn": [r for r in d.get("dependsOn", [])
                                       if r in refs]})

    rust = rustc_version()
    extra = [
        {
            "type": "library",
            "bom-ref": f"pkg:generic/musl@{args.musl_version}",
            "name": "musl",
            "version": args.musl_version,
            "description": "C standard library, statically linked from the "
                           f"Rust {rust} self-contained musl target files",
            "licenses": [{"expression": "MIT"}],
            "purl": f"pkg:generic/musl@{args.musl_version}",
            "externalReferences": [
                {"type": "website", "url": "https://musl.libc.org"}],
        },
        {
            "type": "library",
            "bom-ref": f"pkg:generic/rust-std@{rust}",
            "name": "rust-std",
            "version": rust,
            "description": "Rust standard library (core, alloc, std, "
                           "compiler_builtins)",
            "licenses": [{"expression": "MIT OR Apache-2.0"}],
            "purl": f"pkg:generic/rust-std@{rust}",
            "externalReferences": [
                {"type": "website", "url": "https://www.rust-lang.org"}],
        },
        {
            "type": "library",
            "bom-ref": f"pkg:generic/llvm-libunwind?rust={rust}",
            "name": "llvm-libunwind",
            "description": f"LLVM libunwind as shipped with Rust {rust}",
            "licenses": [{"expression": "Apache-2.0 WITH LLVM-exception"}],
        },
    ]
    kept.extend(extra)
    for d in deps:
        if d["ref"] == root["bom-ref"]:
            d["dependsOn"].extend(c["bom-ref"] for c in extra)

    root["version"] = args.version
    bom["components"] = kept
    bom["dependencies"] = deps

    with open(args.output, "w") as f:
        json.dump(bom, f, indent=2)
        f.write("\n")
    print(f"{args.output}: {len(kept)} components "
          f"({len(dropped)} not-linked crates dropped)", file=sys.stderr)


if __name__ == "__main__":
    main()
