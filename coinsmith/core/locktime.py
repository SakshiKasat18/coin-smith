"""
locktime.py - RBF and locktime engine for CoinSmith.

Implements the BIP-125 nSequence / nLockTime interaction matrix:

rbf  | locktime present | current_height | nSequence    | nLockTime
-----|------------------|----------------|--------------|----------
F/ab | no               | —              | 0xFFFFFFFF   | 0
F/ab | yes              | —              | 0xFFFFFFFE   | locktime
true | no               | yes            | 0xFFFFFFFD   | current_height
true | yes              | —              | 0xFFFFFFFD   | locktime
true | no               | no             | 0xFFFFFFFD   | 0

locktime_type classification:
  "none"            if nLockTime == 0
  "block_height"    if 0 < nLockTime < 500_000_000
  "unix_timestamp"  if nLockTime >= 500_000_000
"""

NSEQUENCE_FINAL = 0xFFFFFFFF       # no RBF, no locktime
NSEQUENCE_LOCKTIME = 0xFFFFFFFE   # locktime enabled, no RBF
NSEQUENCE_RBF = 0xFFFFFFFD        # BIP-125 RBF opt-in

UNIX_THRESHOLD = 500_000_000


def compute_sequence_and_locktime(rbf, locktime_val, current_height):
    """
    Compute (nSequence, nLockTime) from fixture fields.

    Args:
        rbf:            bool or None
        locktime_val:   int or None (explicit fixture locktime)
        current_height: int or None

    Returns:
        (nSequence: int, nLockTime: int)
    """
    rbf = bool(rbf)  # None -> False

    if rbf:
        # RBF always signals with 0xFFFFFFFD
        nsequence = NSEQUENCE_RBF
        if locktime_val is not None:
            # Explicit locktime overrides anti-fee-sniping
            nlocktime = locktime_val
        elif current_height is not None:
            # Anti-fee-sniping: use current block height as locktime
            nlocktime = current_height
        else:
            nlocktime = 0
    else:
        # No RBF
        if locktime_val is not None and locktime_val != 0:
            # Enable locktime without RBF
            nsequence = NSEQUENCE_LOCKTIME
            nlocktime = locktime_val
        else:
            # Fully final inputs
            nsequence = NSEQUENCE_FINAL
            nlocktime = 0

    return nsequence, nlocktime


def classify_locktime(nlocktime: int) -> str:
    """
    Classify nLockTime value.

    Returns "none", "block_height", or "unix_timestamp".
    """
    if nlocktime == 0:
        return "none"
    elif nlocktime < UNIX_THRESHOLD:
        return "block_height"
    else:
        return "unix_timestamp"


def is_rbf_signaling(nsequence: int) -> bool:
    """Return True if nSequence value signals RBF (BIP-125: <= 0xFFFFFFFD)."""
    return nsequence <= NSEQUENCE_RBF
