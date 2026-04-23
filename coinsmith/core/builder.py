"""
builder.py - Main orchestrator for CoinSmith transaction building.

Ties together all modules: validation, coin selection, fee+change,
locktime/RBF, PSBT construction, and report generation.
"""

from typing import Any, Dict

from .validator import validate_fixture
from .fee_engine import compute_fee_and_change, DUST_THRESHOLD
from .locktime import compute_sequence_and_locktime, classify_locktime, is_rbf_signaling
from .psbt_builder import build_psbt
from .report import build_report


def build_transaction(fixture: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main entry point: build a PSBT transaction from a fixture.

    Returns the JSON report dict (ok=True or ok=False).
    """
    # 1. Validate fixture
    val_result = validate_fixture(fixture)
    if not val_result.get("ok"):
        return val_result

    network = fixture["network"]
    utxos = fixture["utxos"]
    payments = fixture["payments"]
    change_template = fixture["change"]
    fee_rate = float(fixture["fee_rate_sat_vb"])
    rbf = fixture.get("rbf")  # may be None
    locktime_val = fixture.get("locktime")
    current_height = fixture.get("current_height")
    policy = fixture.get("policy") or {}
    max_inputs = policy.get("max_inputs")

    # 2. Compute nSequence and nLockTime from RBF/locktime matrix
    nsequence, nlocktime = compute_sequence_and_locktime(rbf, locktime_val, current_height)
    locktime_type = classify_locktime(nlocktime)
    rbf_signaling = is_rbf_signaling(nsequence)

    # 3. Coin selection + fee + change (iterative convergence)
    try:
        result = compute_fee_and_change(
            utxos=utxos,
            payments=payments,
            change_template=change_template,
            fee_rate=fee_rate,
            max_inputs=max_inputs,
        )
    except ValueError as e:
        report = getattr(e, "report", None)
        if report:
            return report
        return {"ok": False, "error": {"code": "BUILD_ERROR", "message": str(e)}}
    except Exception as e:
        # Unsupported script type etc.
        return {"ok": False, "error": {"code": "BUILD_ERROR", "message": str(e)}}

    selected_inputs = result["selected_inputs"]
    fee_sats = result["fee_sats"]
    vbytes = result["vbytes"]
    has_change = result["has_change"]
    change_sats = result.get("change_sats")

    # 4. Build output list for PSBT
    psbt_outputs = list(payments)  # payment outputs
    change_output = None
    change_index = None

    if has_change and change_sats is not None:
        change_output = {
            "value_sats": change_sats,
            "script_pubkey_hex": change_template["script_pubkey_hex"],
            "script_type": change_template["script_type"],
            "address": change_template.get("address", ""),
        }
        change_index = len(payments)
        psbt_outputs = list(payments) + [change_output]

    # 5. Verify balance invariant
    input_total = sum(u["value_sats"] for u in selected_inputs)
    output_total = sum(o["value_sats"] for o in psbt_outputs)
    if input_total != output_total + fee_sats:
        return {
            "ok": False,
            "error": {
                "code": "BALANCE_ERROR",
                "message": (
                    f"Balance invariant violated: inputs={input_total}, "
                    f"outputs={output_total}, fee={fee_sats}, "
                    f"diff={input_total - output_total - fee_sats}"
                ),
            },
        }

    # 6. Build PSBT
    try:
        psbt_base64 = build_psbt(
            selected_inputs=selected_inputs,
            outputs=psbt_outputs,
            nsequence=nsequence,
            nlocktime=nlocktime,
        )
    except Exception as e:
        return {"ok": False, "error": {"code": "PSBT_ERROR", "message": str(e)}}

    # 7. Build report
    report = build_report(
        network=network,
        selected_inputs=selected_inputs,
        payment_outputs=payments,
        change_output=change_output,
        change_index=change_index,
        fee_sats=fee_sats,
        vbytes=vbytes,
        rbf_signaling=rbf_signaling,
        nlocktime=nlocktime,
        locktime_type=locktime_type,
        psbt_base64=psbt_base64,
    )

    return report
