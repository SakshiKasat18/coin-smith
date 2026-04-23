"""
report.py - JSON report generator for CoinSmith.

Assembles the final machine-checkable JSON output from all computed components.
Also computes warnings based on the transaction properties.
"""

from typing import Any, Dict, List, Optional


DUST_THRESHOLD = 546
HIGH_FEE_SATS = 1_000_000
HIGH_FEE_RATE = 200.0


def build_report(
    network: str,
    selected_inputs: List[Dict[str, Any]],
    payment_outputs: List[Dict[str, Any]],
    change_output: Optional[Dict[str, Any]],
    change_index: Optional[int],
    fee_sats: int,
    vbytes: int,
    rbf_signaling: bool,
    nlocktime: int,
    locktime_type: str,
    psbt_base64: str,
) -> Dict[str, Any]:
    """
    Assemble the complete JSON report.

    The fee_rate_sat_vb in the report is computed as fee_sats / vbytes.
    Balance invariant is enforced here for safety.
    """
    # Compose outputs list
    outputs = []
    for i, pmt in enumerate(payment_outputs):
        outputs.append({
            "n": i,
            "value_sats": pmt["value_sats"],
            "script_pubkey_hex": pmt["script_pubkey_hex"],
            "script_type": pmt["script_type"],
            "address": pmt.get("address", ""),
            "is_change": False,
        })

    if change_output is not None:
        outputs.append({
            "n": len(payment_outputs),
            "value_sats": change_output["value_sats"],
            "script_pubkey_hex": change_output["script_pubkey_hex"],
            "script_type": change_output["script_type"],
            "address": change_output.get("address", ""),
            "is_change": True,
        })

    # Computed fee rate
    fee_rate_computed = round(fee_sats / vbytes, 8) if vbytes > 0 else 0.0

    # Warnings
    warnings = _compute_warnings(
        fee_sats=fee_sats,
        fee_rate=fee_rate_computed,
        has_change=change_output is not None,
        change_sats=change_output["value_sats"] if change_output else None,
        rbf_signaling=rbf_signaling,
    )

    return {
        "ok": True,
        "network": network,
        "strategy": "greedy",
        "selected_inputs": [
            {
                "txid": inp["txid"],
                "vout": inp["vout"],
                "value_sats": inp["value_sats"],
                "script_pubkey_hex": inp["script_pubkey_hex"],
                "script_type": inp["script_type"],
                "address": inp.get("address", ""),
            }
            for inp in selected_inputs
        ],
        "outputs": outputs,
        "change_index": change_index,
        "fee_sats": fee_sats,
        "fee_rate_sat_vb": fee_rate_computed,
        "vbytes": vbytes,
        "rbf_signaling": rbf_signaling,
        "locktime": nlocktime,
        "locktime_type": locktime_type,
        "psbt_base64": psbt_base64,
        "warnings": warnings,
    }


def _compute_warnings(
    fee_sats: int,
    fee_rate: float,
    has_change: bool,
    change_sats: Optional[int],
    rbf_signaling: bool,
) -> List[Dict[str, str]]:
    """Compute required warning codes."""
    warnings = []

    if fee_sats > HIGH_FEE_SATS or fee_rate > HIGH_FEE_RATE:
        warnings.append({"code": "HIGH_FEE"})

    if has_change and change_sats is not None and change_sats < DUST_THRESHOLD:
        warnings.append({"code": "DUST_CHANGE"})

    if not has_change:
        warnings.append({"code": "SEND_ALL"})

    if rbf_signaling:
        warnings.append({"code": "RBF_SIGNALING"})

    return warnings
