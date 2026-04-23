"""
fee_engine.py - Fee + change convergence engine for CoinSmith.

CRITICAL ALGORITHM: Iterative convergence.

The challenge with fee+change calculation is that:
1. Adding a change output increases transaction size
2. Larger size means higher fee
3. Higher fee means less leftover for change
4. If leftover after adding change goes below dust (546 sats), we must
   remove the change output and absorb leftover as fee (SEND_ALL)

We iterate until stable (no more changes to the output set).

Balance invariant: sum(inputs) == sum(payment_outputs) + change_output + fee
"""

import math
from typing import List, Dict, Any, Optional, Tuple

from .estimator import estimate_vbytes
from .selection import select_coins

DUST_THRESHOLD = 546  # satoshis; outputs below this are non-standard


def compute_fee_and_change(
    utxos: List[Dict[str, Any]],
    payments: List[Dict[str, Any]],
    change_template: Dict[str, Any],
    fee_rate: float,
    max_inputs: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Select coins, compute fee with iterative convergence, determine change.

    Returns a dict with:
        selected_inputs, fee_sats, vbytes, change_sats (or None), has_change

    Raises ValueError with .report attribute on failure.
    """
    payment_total = sum(p["value_sats"] for p in payments)
    payment_types = [p["script_type"] for p in payments]
    change_type = change_template["script_type"]

    # --- Phase 1: Initial selection without change output ---
    # Estimate fee for tx with just payment outputs to get lower bound target
    # We'll start with a rough target and refine.
    #
    # Use a two-pass approach:
    # Pass 1: Estimate fee without change, select coins for (payment_total + fee_no_change)
    # Pass 2: Check if adding change output is worthwhile; recompute fee
    # Iterate until stable.

    # Start with a single dummy input type to estimate overhead
    # We don't know input types yet, so bootstrap with the most common type
    # from available UTXOs (sorted by value, take first few)
    sorted_utxos = sorted(utxos, key=lambda u: u["value_sats"], reverse=True)

    # Iterate: we'll refine selected inputs based on fee
    # Maximum iterations to prevent infinite loops
    MAX_ITER = 20

    prev_state = None

    # Initial rough target: payment_total + 0 fee (we'll refine)
    target = payment_total
    selected = None

    for iteration in range(MAX_ITER):
        # Select coins for current target
        selected = select_coins(utxos, target, max_inputs)
        input_total = sum(u["value_sats"] for u in selected)
        input_types = [u["script_type"] for u in selected]

        # --- Try WITHOUT change first ---
        vbytes_no_change = estimate_vbytes(input_types, payment_types)
        fee_no_change = math.ceil(vbytes_no_change * fee_rate)
        leftover_no_change = input_total - payment_total - fee_no_change

        if leftover_no_change < 0:
            # Not enough funds even for no-change tx; need more inputs
            target = payment_total + fee_no_change
            continue

        # --- Try WITH change ---
        vbytes_with_change = estimate_vbytes(input_types, payment_types + [change_type])
        fee_with_change = math.ceil(vbytes_with_change * fee_rate)
        change_sats = input_total - payment_total - fee_with_change

        if change_sats >= DUST_THRESHOLD:
            # We can create a change output; fee is fee_with_change
            state = ("change", len(selected), fee_with_change, change_sats)
            if state == prev_state:
                # Converged
                return {
                    "selected_inputs": selected,
                    "fee_sats": fee_with_change,
                    "vbytes": vbytes_with_change,
                    "change_sats": change_sats,
                    "has_change": True,
                }
            prev_state = state
            # Update target to ensure we have enough for change tx
            target = payment_total + fee_with_change
            # Don't continue yet; check if selected already covers this
            if input_total >= payment_total + fee_with_change + DUST_THRESHOLD:
                # Current selection is sufficient
                return {
                    "selected_inputs": selected,
                    "fee_sats": fee_with_change,
                    "vbytes": vbytes_with_change,
                    "change_sats": change_sats,
                    "has_change": True,
                }
            # Need more inputs
            continue
        else:
            # Change would be dust or negative; absorb into fee (SEND_ALL scenario)
            # But first verify we have enough for payment + no-change fee
            if leftover_no_change < 0:
                target = payment_total + fee_no_change
                continue

            # Absorb leftover as fee
            actual_fee = input_total - payment_total
            actual_vbytes = vbytes_no_change

            state = ("no_change", len(selected), actual_fee)
            if state == prev_state:
                return {
                    "selected_inputs": selected,
                    "fee_sats": actual_fee,
                    "vbytes": actual_vbytes,
                    "change_sats": None,
                    "has_change": False,
                }
            prev_state = state
            target = payment_total + fee_no_change
            # Re-check with potentially smaller selection
            new_selected = select_coins(utxos, target, max_inputs)
            new_input_total = sum(u["value_sats"] for u in new_selected)
            new_input_types = [u["script_type"] for u in new_selected]
            new_vbytes_nc = estimate_vbytes(new_input_types, payment_types)
            new_fee_nc = math.ceil(new_vbytes_nc * fee_rate)
            new_leftover = new_input_total - payment_total - new_fee_nc

            if new_leftover >= 0:
                # Check change again with new selection
                new_vbytes_wc = estimate_vbytes(new_input_types, payment_types + [change_type])
                new_fee_wc = math.ceil(new_vbytes_wc * fee_rate)
                new_change = new_input_total - payment_total - new_fee_wc
                if new_change >= DUST_THRESHOLD:
                    return {
                        "selected_inputs": new_selected,
                        "fee_sats": new_fee_wc,
                        "vbytes": new_vbytes_wc,
                        "change_sats": new_change,
                        "has_change": True,
                    }
                else:
                    return {
                        "selected_inputs": new_selected,
                        "fee_sats": new_input_total - payment_total,
                        "vbytes": new_vbytes_nc,
                        "change_sats": None,
                        "has_change": False,
                    }

    # If we exhausted iterations, return best effort with last selection
    if selected is not None:
        input_total = sum(u["value_sats"] for u in selected)
        input_types = [u["script_type"] for u in selected]
        vbytes_nc = estimate_vbytes(input_types, payment_types)
        fee_nc = math.ceil(vbytes_nc * fee_rate)
        leftover = input_total - payment_total - fee_nc
        if leftover < 0:
            err = ValueError("Insufficient funds after convergence")
            err.report = {"ok": False, "error": {"code": "INSUFFICIENT_FUNDS", "message": "Cannot cover payments and fees"}}  # type: ignore[attr-defined]
            raise err
        vbytes_wc = estimate_vbytes(input_types, payment_types + [change_type])
        fee_wc = math.ceil(vbytes_wc * fee_rate)
        change_sats = input_total - payment_total - fee_wc
        if change_sats >= DUST_THRESHOLD:
            return {
                "selected_inputs": selected,
                "fee_sats": fee_wc,
                "vbytes": vbytes_wc,
                "change_sats": change_sats,
                "has_change": True,
            }
        return {
            "selected_inputs": selected,
            "fee_sats": input_total - payment_total,
            "vbytes": vbytes_nc,
            "change_sats": None,
            "has_change": False,
        }

    err = ValueError("Coin selection failed")
    err.report = {"ok": False, "error": {"code": "INSUFFICIENT_FUNDS", "message": "Cannot cover payments and fees"}}  # type: ignore[attr-defined]
    raise err
