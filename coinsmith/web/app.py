"""
app.py - Flask web server for CoinSmith.

Endpoints:
  GET  /            - Web UI (rendered via templates/index.html)
  GET  /api/health  - Health check { "ok": true }
  POST /api/build   - Build PSBT from fixture JSON → JSON report
"""

import json
import os
import re

try:
    from flask import Flask, request, jsonify, render_template
except ImportError:
    import sys
    print("Flask not installed. Run: pip install flask", file=sys.stderr)
    sys.exit(1)

from coinsmith.core.builder import build_transaction

# Resolve template and static folders relative to this file
_HERE = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(_HERE, "templates"),
    static_folder=os.path.join(_HERE, "static"),
)

# ---- API safety limits ----
MAX_BODY_BYTES = 200_000   # 200 KB (shown in UI)
MAX_UTXO_COUNT = 1000
HEX_RE = re.compile(r'^[0-9a-fA-F]+$')


def _pre_validate(fixture: dict):
    """
    Lightweight safety checks before full builder validation.
    Returns (ok: bool, error_dict or None).
    """
    utxos = fixture.get("utxos", [])
    if not isinstance(utxos, list):
        return False, _api_err("INVALID_FIXTURE", "utxos must be a list")

    if len(utxos) > MAX_UTXO_COUNT:
        return False, _api_err("INVALID_FIXTURE", f"Too many UTXOs: max {MAX_UTXO_COUNT}")

    seen = set()
    for i, u in enumerate(utxos):
        if not isinstance(u, dict):
            return False, _api_err("INVALID_FIXTURE", f"utxos[{i}] must be an object")

        val = u.get("value_sats")
        if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
            return False, _api_err("INVALID_FIXTURE", f"utxos[{i}].value_sats must be a positive integer")

        spk = u.get("script_pubkey_hex", "")
        if not isinstance(spk, str) or not spk or len(spk) % 2 != 0 or not HEX_RE.match(spk):
            return False, _api_err("INVALID_FIXTURE", f"utxos[{i}].script_pubkey_hex is not valid hex")

        key = f"{u.get('txid')}:{u.get('vout')}"
        if key in seen:
            return False, _api_err("INVALID_FIXTURE", f"Duplicate UTXO: {key}")
        seen.add(key)

    payments = fixture.get("payments", [])
    if isinstance(payments, list):
        for i, p in enumerate(payments):
            if isinstance(p, dict):
                val = p.get("value_sats")
                if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
                    return False, _api_err("INVALID_FIXTURE", f"payments[{i}].value_sats must be a positive integer")

    return True, None


def _api_err(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health")
def health():
    return jsonify({"ok": True})


@app.route("/api/build", methods=["POST"])
def build():
    # Read body with manual size check (compatible with all Flask versions)
    raw = request.get_data()
    if len(raw) > MAX_BODY_BYTES:
        return jsonify(_api_err("PAYLOAD_TOO_LARGE", "Request body exceeds 200 KB limit")), 413

    try:
        fixture = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as e:
        return jsonify(_api_err("INVALID_JSON", f"Invalid JSON: {e}")), 400

    if not isinstance(fixture, dict):
        return jsonify(_api_err("INVALID_FIXTURE", "Fixture must be a JSON object")), 400

    ok, err = _pre_validate(fixture)
    if not ok:
        return jsonify(err), 400

    report = build_transaction(fixture)
    status = 200 if report.get("ok") else 400
    return jsonify(report), status


def main():
    port = int(os.environ.get("PORT", 3000))
    print(f"http://127.0.0.1:{port}", flush=True)
    app.run(host="0.0.0.0", port=port, debug=False)


if __name__ == "__main__":
    main()
