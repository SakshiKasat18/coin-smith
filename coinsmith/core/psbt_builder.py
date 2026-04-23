"""
psbt_builder.py - PSBT (BIP-174) builder for CoinSmith.

Builds a valid PSBT entirely with Python stdlib (struct, hashlib, base64).

BIP-174 PSBT format:
  magic: 0x70736274FF ("psbt" + 0xFF separator)
  global records:
    key=0x00 (unsigned tx): serialized unsigned transaction
    key=0x01 (xpub): optional
    0x00 (separator)
  per-input records (one section per input):
    key=0x01 (witness_utxo): prevout scriptPubKey + value (for segwit inputs)
    key=0x00 (non_witness_utxo): full previous tx (for legacy inputs)
    0x00 (separator)
  per-output records:
    0x00 (separator) for each output (no data needed for unsigned)

The unsigned transaction must have empty scriptSigs and no witness data.
"""

import struct
import base64
from typing import List, Dict, Any, Optional


# ---- Low-level serialization helpers ----

def _varint(n: int) -> bytes:
    """Encode n as a Bitcoin CompactSize (variable-length integer)."""
    if n < 0xFD:
        return bytes([n])
    elif n <= 0xFFFF:
        return b'\xfd' + struct.pack('<H', n)
    elif n <= 0xFFFFFFFF:
        return b'\xfe' + struct.pack('<I', n)
    else:
        return b'\xff' + struct.pack('<Q', n)


def _push(data: bytes) -> bytes:
    """Length-prefixed push: varint(len) + data."""
    return _varint(len(data)) + data


def _le32(n: int) -> bytes:
    return struct.pack('<I', n)


def _le64(n: int) -> bytes:
    return struct.pack('<Q', n)


def _hex_to_bytes(h: str) -> bytes:
    return bytes.fromhex(h)


# ---- Transaction serialization ----

def _serialize_tx(
    inputs: List[Dict[str, Any]],
    outputs: List[Dict[str, Any]],
    nsequence: int,
    nlocktime: int,
) -> bytes:
    """
    Serialize an UNSIGNED Bitcoin transaction (no scriptSig, no witness).

    For PSBT, the unsigned tx must have:
    - Empty scriptSig for each input
    - nSequence per spec
    - No witness data (witness is in PSBT per-input sections)

    This is a non-segwit serialization (legacy format for the global unsigned tx).
    """
    tx = b''
    tx += _le32(2)  # nVersion = 2

    # Inputs
    tx += _varint(len(inputs))
    for inp in inputs:
        tx += _hex_to_bytes(inp["txid"])[::-1]  # txid in little-endian
        tx += _le32(inp["vout"])
        tx += _varint(0)  # empty scriptSig
        tx += _le32(nsequence)

    # Outputs
    tx += _varint(len(outputs))
    for out in outputs:
        tx += _le64(out["value_sats"])
        spk = _hex_to_bytes(out["script_pubkey_hex"])
        tx += _push(spk)

    tx += _le32(nlocktime)
    return tx


def _psbt_kv(key: bytes, value: bytes) -> bytes:
    """Encode a single PSBT key-value pair: <key_len> <key> <val_len> <val>."""
    return _push(key) + _push(value)


def _serialize_witness_utxo(value_sats: int, script_pubkey_hex: str) -> bytes:
    """
    Serialize witness_utxo field (PSBT input type 0x01).
    Format: value(8 LE) + scriptPubKey_len(varint) + scriptPubKey
    """
    spk = _hex_to_bytes(script_pubkey_hex)
    return _le64(value_sats) + _push(spk)


def build_psbt(
    selected_inputs: List[Dict[str, Any]],
    outputs: List[Dict[str, Any]],
    nsequence: int,
    nlocktime: int,
) -> str:
    """
    Build a PSBT (BIP-174) and return as base64 string.

    Args:
        selected_inputs: UTXOs with txid, vout, value_sats, script_pubkey_hex, script_type
        outputs: Payment + change outputs with value_sats, script_pubkey_hex
        nsequence: nSequence value for all inputs
        nlocktime: nLockTime for the transaction

    Returns:
        Base64-encoded PSBT string.
    """
    PSBT_MAGIC = b'psbt\xff'
    PSBT_SEPARATOR = b'\x00'

    # Serialize the global unsigned transaction
    unsigned_tx = _serialize_tx(selected_inputs, outputs, nsequence, nlocktime)

    psbt = PSBT_MAGIC

    # --- Global section ---
    # Key 0x00: unsigned transaction
    psbt += _psbt_kv(b'\x00', unsigned_tx)
    # Separator
    psbt += PSBT_SEPARATOR

    # --- Per-input sections ---
    SEGWIT_TYPES = {"p2wpkh", "p2wsh", "p2sh_p2wpkh", "p2sh", "p2tr"}
    for inp in selected_inputs:
        stype = inp.get("script_type", "")
        if stype in SEGWIT_TYPES:
            # witness_utxo (key 0x01): required for segwit inputs
            # This allows signers to verify amounts without downloading full tx
            wu = _serialize_witness_utxo(inp["value_sats"], inp["script_pubkey_hex"])
            psbt += _psbt_kv(b'\x01', wu)
        else:
            # Known Limitation: BIP-174 requires `non_witness_utxo` (key 0x00, full prev tx)
            # for legacy P2PKH inputs so that signers can verify the input value.
            # We use `witness_utxo` (key 0x01) here as a simplification — the PSBT will
            # parse correctly but hardware wallets may reject signing for P2PKH inputs
            # without the full previous transaction. Fixing this requires storing the
            # serialized previous tx in the UTXO fixture, which is out of scope for v1.
            wu = _serialize_witness_utxo(inp["value_sats"], inp["script_pubkey_hex"])
            psbt += _psbt_kv(b'\x01', wu)
        # Separator
        psbt += PSBT_SEPARATOR

    # --- Per-output sections ---
    for _ in outputs:
        psbt += PSBT_SEPARATOR

    return base64.b64encode(psbt).decode("ascii")
