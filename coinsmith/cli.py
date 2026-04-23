"""
cli.py - Command-line interface for CoinSmith.

Usage:
    coinsmith input.json              # prints result to stdout
    coinsmith input.json --out tx.json  # saves result to file

Exit codes:
    0 - success
    1 - error (invalid input, insufficient funds, etc.)
"""

import argparse
import json
import sys

from coinsmith.core.builder import build_transaction


def main():
    parser = argparse.ArgumentParser(
        prog="coinsmith",
        description="Build Bitcoin transactions from structured inputs — no wallet, no node, no external APIs.",
    )
    parser.add_argument(
        "input",
        metavar="INPUT",
        help="Path to a transaction input JSON file.",
    )
    parser.add_argument(
        "--out",
        metavar="FILE",
        default=None,
        help="Write JSON output to FILE instead of stdout.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        default=True,
        help="Pretty-print JSON output (default: true).",
    )

    args = parser.parse_args()

    # Load input file
    try:
        with open(args.input, "r") as f:
            fixture = json.load(f)
    except FileNotFoundError:
        _error(f"Input file not found: {args.input}")
    except json.JSONDecodeError as e:
        _error(f"Invalid JSON in input file: {e}")

    # Build transaction
    report = build_transaction(fixture)

    # Serialize output
    indent = 2 if args.pretty else None
    output_str = json.dumps(report, indent=indent)

    if args.out:
        try:
            with open(args.out, "w") as f:
                f.write(output_str)
            print(f"Output written to {args.out}", file=sys.stderr)
        except OSError as e:
            _error(f"Could not write output file: {e}")
    else:
        print(output_str)

    if report.get("ok"):
        sys.exit(0)
    else:
        err = report.get("error", {})
        print(
            f"Error [{err.get('code', 'UNKNOWN')}]: {err.get('message', '')}",
            file=sys.stderr,
        )
        sys.exit(1)


def _error(msg: str) -> None:
    print(f"coinsmith: {msg}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
