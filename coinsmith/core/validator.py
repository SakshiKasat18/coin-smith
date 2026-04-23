"""
validator.py - Fixture validation for CoinSmith.
"""

import re
from typing import Any, Dict, Optional

SUPPORTED_SCRIPT_TYPES = [
    "p2pkh",
    "p2sh",
    "p2wpkh",
    "p2wsh",
    "p2tr",
    "p2sh_p2wpkh",
    "p2sh-p2wpkh"
]
HEX_RE = re.compile(r'^[0-9a-fA-F]+$')
VALID_NETWORKS = ("mainnet", "testnet", "signet", "regtest")


def _is_valid_hex(s: Any) -> bool:
    return isinstance(s, str) and bool(s) and len(s) % 2 == 0 and bool(HEX_RE.match(s))


def _validate_utxo(utxo, idx):
    if not isinstance(utxo, dict):
        return f"utxos[{idx}] must be an object"
    txid = utxo.get("txid")
    if not isinstance(txid, str) or not _is_valid_hex(txid) or len(txid) != 64:
        return f"utxos[{idx}].txid must be a 64-char hex string"
    vout = utxo.get("vout")
    if not isinstance(vout, int) or isinstance(vout, bool) or vout < 0:
        return f"utxos[{idx}].vout must be a non-negative integer"
    value = utxo.get("value_sats")
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return f"utxos[{idx}].value_sats must be a positive integer"
    spk = utxo.get("script_pubkey_hex")
    if not _is_valid_hex(spk):
        return f"utxos[{idx}].script_pubkey_hex must be a valid hex string"
    stype = utxo.get("script_type")
    if isinstance(stype, str):
        stype = stype.replace("-", "_")
        utxo["script_type"] = stype
    if not isinstance(stype, str) or stype not in SUPPORTED_SCRIPT_TYPES:
        return f"utxos[{idx}].script_type must be one of {sorted(SUPPORTED_SCRIPT_TYPES)}"
    return None


def _validate_payment(pmt, idx):
    if not isinstance(pmt, dict):
        return f"payments[{idx}] must be an object"
    spk = pmt.get("script_pubkey_hex")
    if not _is_valid_hex(spk):
        return f"payments[{idx}].script_pubkey_hex must be a valid hex string"
    stype = pmt.get("script_type")
    if isinstance(stype, str):
        stype = stype.replace("-", "_")
        pmt["script_type"] = stype
    if not isinstance(stype, str) or stype not in SUPPORTED_SCRIPT_TYPES:
        return f"payments[{idx}].script_type must be one of {sorted(SUPPORTED_SCRIPT_TYPES)}"
    value = pmt.get("value_sats")
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return f"payments[{idx}].value_sats must be a positive integer"
    return None


def _validate_change(change):
    if not isinstance(change, dict):
        return "change must be an object"
    spk = change.get("script_pubkey_hex")
    if not _is_valid_hex(spk):
        return "change.script_pubkey_hex must be a valid hex string"
    stype = change.get("script_type")
    if isinstance(stype, str):
        stype = stype.replace("-", "_")
        change["script_type"] = stype
    if not isinstance(stype, str) or stype not in SUPPORTED_SCRIPT_TYPES:
        return f"change.script_type must be one of {sorted(SUPPORTED_SCRIPT_TYPES)}"
    return None


def validate_fixture(fixture):
    if not isinstance(fixture, dict):
        return _err("fixture must be a JSON object")
    network = fixture.get("network")
    if network not in VALID_NETWORKS:
        return _err(f"network must be one of {VALID_NETWORKS}, got: {network!r}")
    utxos = fixture.get("utxos")
    if not isinstance(utxos, list) or len(utxos) == 0:
        return _err("utxos must be a non-empty array")
    for i, u in enumerate(utxos):
        msg = _validate_utxo(u, i)
        if msg:
            return _err(msg)
    seen = set()
    for u in utxos:
        key = f"{u['txid']}:{u['vout']}"
        if key in seen:
            return _err(f"Duplicate UTXO: {key}")
        seen.add(key)
    payments = fixture.get("payments")
    if not isinstance(payments, list) or len(payments) == 0:
        return _err("payments must be a non-empty array")
    for i, p in enumerate(payments):
        msg = _validate_payment(p, i)
        if msg:
            return _err(msg)
    change = fixture.get("change")
    if change is None:
        return _err("change template is required")
    msg = _validate_change(change)
    if msg:
        return _err(msg)
    fee_rate = fixture.get("fee_rate_sat_vb")
    if not isinstance(fee_rate, (int, float)) or isinstance(fee_rate, bool) or fee_rate <= 0:
        return _err("fee_rate_sat_vb must be a positive number")
    rbf = fixture.get("rbf")
    if rbf is not None and not isinstance(rbf, bool):
        return _err("rbf must be a boolean if provided")
    locktime = fixture.get("locktime")
    if locktime is not None:
        if not isinstance(locktime, int) or isinstance(locktime, bool) or not (0 <= locktime <= 0xFFFFFFFF):
            return _err("locktime must be a uint32 (0–4294967295)")
    current_height = fixture.get("current_height")
    if current_height is not None:
        if not isinstance(current_height, int) or isinstance(current_height, bool) or current_height < 0:
            return _err("current_height must be a non-negative integer")
    policy = fixture.get("policy")
    if policy is not None:
        if not isinstance(policy, dict):
            return _err("policy must be an object")
        max_inputs = policy.get("max_inputs")
        if max_inputs is not None:
            if not isinstance(max_inputs, int) or isinstance(max_inputs, bool) or max_inputs < 1:
                return _err("policy.max_inputs must be a positive integer")
    return {"ok": True}


def _err(message):
    return {"ok": False, "error": {"code": "INVALID_FIXTURE", "message": message}}
