"""
selection.py - Coin selection (UTXO selection) for CoinSmith.

Strategy: Greedy largest-first.

We sort UTXOs by value descending and select the minimum number needed
to cover (payment_total + estimated_fee). If the first selection doesn't
cover once change is considered (fee increases with change output), we
add another UTXO.

The caller (fee_engine) handles the iterative fee+change convergence.
This module only does initial selection given a target amount.
"""

from typing import List, Dict, Any, Optional


def select_coins(
    utxos: List[Dict[str, Any]],
    target_sats: int,
    max_inputs: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Select UTXOs using a greedy largest-first strategy.

    Args:
        utxos:      Available UTXOs (each with value_sats).
        target_sats: Minimum total value needed (payments + fee estimate).
        max_inputs: Optional maximum number of inputs allowed.

    Returns:
        List of selected UTXOs.

    Raises:
        ValueError: With structured error dict on insufficient funds or policy violation.
    """
    if not utxos:
        raise _funding_error("No UTXOs available")

    # Sort largest-first for greedy selection
    # This minimizes the number of inputs selected, reducing fees
    sorted_utxos = sorted(utxos, key=lambda u: u["value_sats"], reverse=True)

    selected = []
    total = 0

    for utxo in sorted_utxos:
        if max_inputs is not None and len(selected) >= max_inputs:
            break
        selected.append(utxo)
        total += utxo["value_sats"]
        if total >= target_sats:
            break

    if total < target_sats:
        # Check if policy is the limiting factor
        if max_inputs is not None:
            all_total = sum(u["value_sats"] for u in utxos)
            if all_total >= target_sats:
                raise _policy_error(
                    f"Insufficient funds with max_inputs={max_inputs} policy; "
                    f"need {target_sats} sats, max {max_inputs} inputs yield {total} sats"
                )
        raise _funding_error(
            f"Insufficient funds: need {target_sats} sats, available {sum(u['value_sats'] for u in utxos)} sats"
        )

    return selected


def _funding_error(msg: str) -> Exception:
    err = ValueError(msg)
    err.report = {"ok": False, "error": {"code": "INSUFFICIENT_FUNDS", "message": msg}}  # type: ignore[attr-defined]
    return err


def _policy_error(msg: str) -> Exception:
    err = ValueError(msg)
    err.report = {"ok": False, "error": {"code": "POLICY_VIOLATION", "message": msg}}  # type: ignore[attr-defined]
    return err
