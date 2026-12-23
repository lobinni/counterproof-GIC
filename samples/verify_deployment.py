#!/usr/bin/env python3
"""Verify a live deployment against the contract source in this repository.

    python3 samples/verify_deployment.py
    GENLAYER_CONTRACT_ADDRESS=0x... python3 samples/verify_deployment.py --rpc https://studio.genlayer.com/api

It asks the GenLayer RPC for `gen_getContractSchema` on the deployed address, parses the
public methods straight out of `contracts/counterproof.py`, and compares them name by name:
parameters, order, types, read/write and the empty constructor. Any drift — a method renamed
locally but not redeployed, an argument added, a view flipped to a write — fails the script.

Stdlib only: no SDK, no API key, no wallet. It never sends a transaction.

Exit codes: 0 = deployed ABI matches the source, 1 = mismatch, 2 = could not reach the RPC.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "contracts" / "counterproof.py"

DEFAULT_ADDRESS = "0x2D1ec3973233aF0A331D860De8D26FE3CC56dc19"
DEFAULT_RPC = "https://studio.genlayer.com/api"

# GenLayer Studionet
NETWORK = {
    "name": "GenLayer Studionet (hosted Studio)",
    "chain_id": 61999,
    "currency": "GEN",
    "explorer": "https://explorer-studio.genlayer.com/address/",
}

# python annotation -> schema type
TYPE_MAP = {"str": "string", "u256": "int", "int": "int", "bool": "bool"}

METHOD_RE = re.compile(
    r"@gl\.public\.(write|view)\s+def\s+(\w+)\s*\((.*?)\)\s*->\s*([\w]+)",
    re.DOTALL,
)
PARAM_RE = re.compile(r"(\w+)\s*:\s*([\w\[\]]+)")


def source_methods(path: pathlib.Path = SOURCE) -> dict:
    """Public methods declared in the contract source, in declaration order."""
    text = path.read_text()
    out = {}
    for kind, name, params, ret in METHOD_RE.findall(text):
        args = []
        for chunk in params.split(","):
            chunk = chunk.strip()
            if not chunk or chunk == "self":
                continue
            m = PARAM_RE.match(chunk)
            if not m:
                continue
            arg_name, arg_type = m.group(1), m.group(2)
            args.append([arg_name, TYPE_MAP.get(arg_type, arg_type)])
        out[name] = {"params": args, "readonly": kind == "view", "ret": TYPE_MAP.get(ret, ret)}
    return out


def fetch_schema(address: str, rpc: str) -> dict:
    payload = json.dumps(
        {"jsonrpc": "2.0", "method": "gen_getContractSchema", "params": [address], "id": 1}
    ).encode()
    request = urllib.request.Request(
        rpc,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "counterproof-verify/1.0 (stdlib urllib)",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        body = json.load(response)
    if "error" in body:
        raise RuntimeError(f"RPC error: {body['error']}")
    return body["result"]


def compare(source: dict, deployed: dict) -> list:
    problems = []
    for name in sorted(set(source) | set(deployed)):
        if name not in deployed:
            problems.append(f"missing on chain: {name}")
            continue
        if name not in source:
            problems.append(f"present on chain but not in source: {name}")
            continue
        want, got = source[name], deployed[name]
        if want["params"] != got["params"]:
            problems.append(
                f"{name}: params differ — source {want['params']} vs chain {got['params']}"
            )
        if want["readonly"] != got.get("readonly"):
            problems.append(
                f"{name}: readonly differs — source {want['readonly']} vs chain {got.get('readonly')}"
            )
        if want["ret"] != got.get("ret"):
            problems.append(f"{name}: return type differs — source {want['ret']} vs chain {got.get('ret')}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", default=os.environ.get("GENLAYER_CONTRACT_ADDRESS", DEFAULT_ADDRESS))
    parser.add_argument("--rpc", default=os.environ.get("GENLAYER_RPC_URL", DEFAULT_RPC))
    parser.add_argument("--json", action="store_true", help="print the deployed schema as JSON")
    args = parser.parse_args()

    print(f"network   {NETWORK['name']} · chain id {NETWORK['chain_id']} · {NETWORK['currency']}")
    print(f"rpc       {args.rpc}")
    print(f"address   {args.address}")
    print(f"explorer  {NETWORK['explorer']}{args.address}")
    print(f"source    contracts/counterproof.py")

    try:
        deployed = fetch_schema(args.address, args.rpc)
    except Exception as exc:  # noqa: BLE001 - report and use the documented exit code
        print(f"\nERROR could not read the deployment: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(deployed, indent=2, sort_keys=True))
        return 0

    methods = deployed.get("methods", {})
    ctor = deployed.get("ctor", {}).get("params", [])
    print(f"\ndeployed  {len(methods)} methods, constructor params {ctor}")

    source = source_methods()
    print(f"source    {len(source)} public methods\n")

    width = max(len(n) for n in set(source) | set(methods)) if (source or methods) else 1
    print(f"{'method'.ljust(width)}  chain        source")
    for name in sorted(set(source) | set(methods)):
        on_chain = "yes" if name in methods else "MISSING"
        in_source = "yes" if name in source else "MISSING"
        marker = "  " if on_chain == in_source == "yes" else "!!"
        print(f"{marker} {name.ljust(width)}  {on_chain.ljust(12)} {in_source}")

    problems = compare(source, methods)
    if ctor:
        problems.append(f"constructor takes parameters: {ctor}")

    print()
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print("\nDeployment does not match contracts/counterproof.py.")
        return 1
    print("PASS deployed ABI matches contracts/counterproof.py exactly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
