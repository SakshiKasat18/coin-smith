"""
test_all.py - Unit tests for CoinSmith.

Covers: validator, estimator, locktime/RBF, coin selection, fee/change, PSBT, end-to-end builder.
"""

import base64
import math
import sys
import os
import json
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from coinsmith.core.validator import validate_fixture
from coinsmith.core.estimator import estimate_vbytes
from coinsmith.core.locktime import compute_sequence_and_locktime, classify_locktime, is_rbf_signaling
from coinsmith.core.selection import select_coins
from coinsmith.core.fee_engine import compute_fee_and_change, DUST_THRESHOLD
from coinsmith.core.psbt_builder import build_psbt
from coinsmith.core.builder import build_transaction


# ---- Helpers ----

def make_utxo(value, idx=0, stype="p2wpkh"):
    txid = f"{'aa' * 31}{idx:02x}"
    return {
        "txid": txid,
        "vout": 0,
        "value_sats": value,
        "script_pubkey_hex": "0014" + "aa" * 20,
        "script_type": stype,
        "address": "bc1qtest",
    }


def make_payment(value, stype="p2wpkh"):
    return {
        "address": "bc1qrecipient",
        "script_pubkey_hex": "0014" + "bb" * 20,
        "script_type": stype,
        "value_sats": value,
    }


CHANGE_TEMPLATE = {
    "address": "bc1qchange",
    "script_pubkey_hex": "0014" + "cc" * 20,
    "script_type": "p2wpkh",
}


def make_fixture(utxo_values, payment_values, fee_rate=5, rbf=None, locktime=None,
                 current_height=None, max_inputs=None, stype="p2wpkh"):
    f = {
        "network": "mainnet",
        "utxos": [make_utxo(v, i, stype) for i, v in enumerate(utxo_values)],
        "payments": [make_payment(v, stype) for v in payment_values],
        "change": CHANGE_TEMPLATE,
        "fee_rate_sat_vb": fee_rate,
    }
    if rbf is not None:
        f["rbf"] = rbf
    if locktime is not None:
        f["locktime"] = locktime
    if current_height is not None:
        f["current_height"] = current_height
    if max_inputs is not None:
        f["policy"] = {"max_inputs": max_inputs}
    return f


# ============================================================
# 1. Validator Tests
# ============================================================

class TestValidator:
    def test_valid_fixture(self):
        r = validate_fixture(make_fixture([100000], [70000]))
        assert r["ok"] is True

    def test_missing_network(self):
        f = make_fixture([100000], [70000])
        del f["network"]
        assert validate_fixture(f)["ok"] is False

    def test_invalid_txid(self):
        f = make_fixture([100000], [70000])
        f["utxos"][0]["txid"] = "zzzz"
        assert validate_fixture(f)["ok"] is False

    def test_duplicate_utxo(self):
        f = make_fixture([100000], [70000])
        f["utxos"].append(f["utxos"][0].copy())
        assert validate_fixture(f)["ok"] is False

    def test_invalid_script_type(self):
        f = make_fixture([100000], [70000])
        f["utxos"][0]["script_type"] = "p2unknown"
        assert validate_fixture(f)["ok"] is False


# ============================================================
# 2. Estimator Tests
# ============================================================

class TestEstimator:
    def test_p2wpkh_single(self):
        v = estimate_vbytes(["p2wpkh"], ["p2wpkh"])
        assert 100 <= v <= 125, f"got {v}"

    def test_adding_change_increases_vbytes(self):
        v1 = estimate_vbytes(["p2wpkh"], ["p2wpkh"])
        v2 = estimate_vbytes(["p2wpkh"], ["p2wpkh", "p2wpkh"])
        assert v2 > v1

    def test_p2pkh_legacy_range(self):
        v = estimate_vbytes(["p2pkh"], ["p2pkh"])
        assert 190 <= v <= 220, f"got {v}"

    def test_unsupported_type_raises(self):
        with pytest.raises(ValueError):
            estimate_vbytes(["p2unknown"], ["p2wpkh"])


# ============================================================
# 3. Locktime / RBF Tests
# ============================================================

class TestLocktime:
    def test_rbf_true_nsequence(self):
        seq, lt = compute_sequence_and_locktime(True, None, None)
        assert seq == 0xFFFFFFFD
        assert lt == 0

    def test_rbf_false_no_locktime(self):
        seq, lt = compute_sequence_and_locktime(False, None, None)
        assert seq == 0xFFFFFFFF
        assert lt == 0

    def test_locktime_without_rbf(self):
        seq, lt = compute_sequence_and_locktime(False, 850000, None)
        assert seq == 0xFFFFFFFE
        assert lt == 850000

    def test_anti_fee_sniping(self):
        _, lt = compute_sequence_and_locktime(True, None, 850000)
        assert lt == 850000

    def test_explicit_locktime_overrides_anti_fee_sniping(self):
        _, lt = compute_sequence_and_locktime(True, 900000, 850000)
        assert lt == 900000

    def test_classify_locktime_none(self):
        assert classify_locktime(0) == "none"

    def test_classify_locktime_block_height(self):
        assert classify_locktime(499999999) == "block_height"
        assert classify_locktime(850000) == "block_height"

    def test_classify_locktime_unix_timestamp(self):
        assert classify_locktime(500000000) == "unix_timestamp"
        assert classify_locktime(1700000000) == "unix_timestamp"


# ============================================================
# 4. Coin Selection Tests
# ============================================================

class TestCoinSelection:
    def test_largest_first(self):
        utxos = [make_utxo(10000, 0), make_utxo(50000, 1), make_utxo(5000, 2)]
        selected = select_coins(utxos, 45000)
        assert selected[0]["value_sats"] == 50000
        assert len(selected) == 1

    def test_insufficient_funds(self):
        with pytest.raises(ValueError):
            select_coins([make_utxo(10000)], 50000)

    def test_max_inputs_policy(self):
        utxos = [make_utxo(10000, i) for i in range(5)]
        with pytest.raises(ValueError):
            select_coins(utxos, 45000, max_inputs=1)


# ============================================================
# 5. Fee + Change Tests
# ============================================================

class TestFeeAndChange:
    def test_basic_change_created(self):
        r = compute_fee_and_change([make_utxo(100000)], [make_payment(70000)], CHANGE_TEMPLATE, 5)
        assert r["has_change"] is True
        assert r["change_sats"] >= DUST_THRESHOLD

    def test_balance_invariant(self):
        r = compute_fee_and_change([make_utxo(100000)], [make_payment(70000)], CHANGE_TEMPLATE, 5)
        input_total = sum(u["value_sats"] for u in r["selected_inputs"])
        output_total = 70000 + r["change_sats"]
        assert input_total == output_total + r["fee_sats"]

    def test_dust_leftover_becomes_send_all(self):
        v = estimate_vbytes(["p2wpkh"], ["p2wpkh"])
        fee = math.ceil(v * 5)
        payment_val = 100000 - fee - 200  # 200 sats leftover (< 546 dust)
        r = compute_fee_and_change([make_utxo(100000)], [make_payment(payment_val)], CHANGE_TEMPLATE, 5)
        assert r["has_change"] is False

    def test_fee_rate_meets_target(self):
        r = compute_fee_and_change([make_utxo(100000)], [make_payment(70000)], CHANGE_TEMPLATE, 5)
        assert r["fee_sats"] / r["vbytes"] >= 5.0 - 0.01


# ============================================================
# 6. End-to-End Builder Tests
# ============================================================

class TestBuilder:
    def test_basic_build(self):
        r = build_transaction(make_fixture([100000], [70000], fee_rate=5))
        assert r.get("ok") is True
        assert r.get("psbt_base64")
        assert r.get("change_index") is not None
        it = sum(i["value_sats"] for i in r["selected_inputs"])
        ot = sum(o["value_sats"] for o in r["outputs"])
        assert it == ot + r["fee_sats"]

    def test_rbf_signaling(self):
        r = build_transaction(make_fixture([100000], [70000], rbf=True))
        assert r.get("ok") is True
        assert r.get("rbf_signaling") is True
        codes = [w["code"] for w in r.get("warnings", [])]
        assert "RBF_SIGNALING" in codes

    def test_no_rbf(self):
        r = build_transaction(make_fixture([100000], [70000], rbf=False))
        assert r.get("ok") is True
        assert r.get("rbf_signaling") is False

    def test_locktime_block_height(self):
        r = build_transaction(make_fixture([100000], [70000], locktime=850000))
        assert r.get("ok") is True
        assert r.get("locktime") == 850000
        assert r.get("locktime_type") == "block_height"

    def test_locktime_unix_timestamp(self):
        r = build_transaction(make_fixture([100000], [70000], locktime=1700000000))
        assert r.get("ok") is True
        assert r.get("locktime_type") == "unix_timestamp"

    def test_anti_fee_sniping(self):
        r = build_transaction(make_fixture([100000], [70000], rbf=True, current_height=850000))
        assert r.get("ok") is True
        assert r.get("locktime") == 850000

    def test_max_inputs_violation(self):
        r = build_transaction(make_fixture([10000, 10000], [15000], max_inputs=1))
        assert r.get("ok") is False

    def test_insufficient_funds(self):
        r = build_transaction(make_fixture([1000], [70000]))
        assert r.get("ok") is False

    def test_psbt_magic_bytes(self):
        r = build_transaction(make_fixture([100000], [70000]))
        if r.get("ok"):
            decoded = base64.b64decode(r["psbt_base64"])
            assert decoded[:5] == b'psbt\xff'

    def test_send_all_warning(self):
        v = estimate_vbytes(["p2wpkh"], ["p2wpkh"])
        fee = math.ceil(v * 5)
        payment_val = 100000 - fee - 100  # 100 sats leftover (dust)
        r = build_transaction(make_fixture([100000], [payment_val]))
        if r.get("ok"):
            codes = [w["code"] for w in r.get("warnings", [])]
            assert "SEND_ALL" in codes

    def test_fixture_files(self):
        """Run all example fixtures from examples/ directory."""
        examples_dir = os.path.join(os.path.dirname(__file__), "..", "examples")
        if not os.path.isdir(examples_dir):
            pytest.skip("examples/ directory not found")
        for fname in os.listdir(examples_dir):
            if fname.endswith(".json"):
                with open(os.path.join(examples_dir, fname)) as f:
                    fixture = json.load(f)
                r = build_transaction(fixture)
                assert r.get("ok") is True, f"{fname}: {r.get('error')}"
