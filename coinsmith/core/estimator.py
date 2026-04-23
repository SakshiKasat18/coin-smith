"""
estimator.py - Deterministic transaction vbytes estimator for CoinSmith.

Bitcoin SegWit transactions use virtual bytes (vbytes):
    weight = base_size * 4 + witness_size
    vbytes = ceil(weight / 4)

We estimate sizes BEFORE signing using expected witness sizes per script type.
"""

import math
from typing import List

# --- Input base sizes (non-witness bytes) ---
# Format: txid(32) + vout(4) + scriptSig_varint + scriptSig + nSequence(4)
INPUT_BASE = {
    "p2wpkh": 41,
    "p2wsh": 41,
    "p2pkh": 148,
    "p2sh": 64,
    "p2sh_p2wpkh": 64,
    "p2tr": 41,
}

# --- Witness sizes per input (witness bytes, weight=1 each) ---
# p2wpkh stack: count(1) + sig_len(1)+sig(72) + pk_len(1)+pk(33) = 108
# p2pkh: no segwit witness; just empty stack marker = 1 byte
# p2sh-p2wpkh: same witness as p2wpkh = 108
# p2tr key-path: count(1) + len(1) + schnorr_sig(64) = 66
INPUT_WITNESS = {
    "p2wpkh": 108,
    "p2wsh": None,
    "p2pkh": 1,
    "p2sh": 108,
    "p2sh_p2wpkh": 108,
    "p2tr": 66,
}

# --- Output sizes (base bytes) ---
# value(8) + scriptPubKey_len(varint=1) + scriptPubKey
OUTPUT_SIZE = {
    "p2wpkh": 31,  # 8+1+22
    "p2wsh":  43,  # 8+1+34
    "p2pkh":  34,  # 8+1+25
    "p2sh":   32,  # 8+1+23
    "p2tr":   43,  # 8+1+34
}

SEGWIT_TYPES = {"p2wpkh", "p2wsh", "p2sh", "p2sh_p2wpkh", "p2tr"}


def varint_size(n: int) -> int:
    """Return the byte size of a Bitcoin CompactSize (varint) for value n."""
    if n < 0xFD:
        return 1
    elif n <= 0xFFFF:
        return 3
    elif n <= 0xFFFFFFFF:
        return 5
    return 9


def estimate_vbytes(input_types: List[str], output_types: List[str]) -> int:
    """
    Estimate transaction vbytes for given input and output script types.

    Raises ValueError for unsupported script types.
    """
    for stype in input_types:
        if stype not in INPUT_BASE:
            raise ValueError(f"Unsupported input script type: {stype!r}")
        if INPUT_WITNESS.get(stype) is None:
            raise ValueError(
                f"Script type {stype!r} requires complex witness; only p2wpkh/p2pkh/p2sh/p2tr supported"
            )
    for stype in output_types:
        if stype not in OUTPUT_SIZE:
            raise ValueError(f"Unsupported output script type: {stype!r}")

    has_segwit = any(t in SEGWIT_TYPES for t in input_types)

    n_in = len(input_types)
    n_out = len(output_types)

    # Base size: version(4) + vin_count_varint + inputs + vout_count_varint + outputs + locktime(4)
    base = 4  # nVersion
    base += varint_size(n_in)
    for stype in input_types:
        base += INPUT_BASE[stype]
    base += varint_size(n_out)
    for stype in output_types:
        base += OUTPUT_SIZE[stype]
    base += 4  # nLockTime

    if not has_segwit:
        # Pure legacy: vbytes == bytes
        return base

    # Witness size: marker(1) + flag(1) + per-input witness data
    witness_size = 2  # segwit marker + flag
    for stype in input_types:
        witness_size += INPUT_WITNESS[stype]  # type: ignore[operator]

    weight = base * 4 + witness_size
    return math.ceil(weight / 4)
