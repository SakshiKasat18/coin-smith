# CoinSmith

**Bitcoin transaction builder — construct PSBTs from structured inputs with a visual explanation engine.**

[![CI](https://github.com/SakshiKasat18/coin-smith/actions/workflows/ci.yml/badge.svg)](https://github.com/SakshiKasat18/coin-smith/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

---

## What is CoinSmith?

Bitcoin transactions look simple on the surface — but construction involves a chain of interdependent decisions: which UTXOs to spend, how large the transaction is in vbytes, whether a change output is needed, how RBF and locktime interact, and how all of it encodes into a valid PSBT.

Most wallets hide this entirely. Most transaction libraries require a running node, a wallet database, or a third-party API.

CoinSmith removes all of that. You describe what you want to spend and where — CoinSmith handles UTXO selection, fee convergence, change logic, and full BIP-174 PSBT serialization entirely offline, using only Python's standard library.

> Built as part of Summer of Bitcoin 2026 (Week 2) and extended into a standalone engineering tool.

---

## How It Works

```
Structured Input (JSON)
        ↓
  Validation Engine          ← schema checks, hex validity, type enforcement
        ↓
  UTXO Selection             ← greedy largest-first, respects max_inputs policy
        ↓
  vbytes Estimator           ← per-type byte sizing using SegWit weight formula
        ↓
  Fee + Change Convergence   ← iterative loop until stable; dust absorbed as fee
        ↓
  RBF / Locktime Engine      ← BIP-125 interaction matrix, anti-fee-sniping
        ↓
  PSBT Builder               ← BIP-174 binary serialization, Python stdlib only
        ↓
  JSON Report + PSBT (base64)
        ↓
   ┌────────────┐
   │  CLI       │  coinsmith input.json --out tx.json
   │  Web UI    │  http://127.0.0.1:3000
   └────────────┘
```

Each step is a separate module — independent, deterministic, and testable in isolation.

---

## Features

- **UTXO selection** — greedy largest-first strategy; selects the minimum inputs needed
- **vbytes estimation** — per-type byte sizes for P2WPKH, P2PKH, P2SH, P2TR using the SegWit weight formula: `ceil((base × 4 + witness) / 4)`
- **Iterative fee convergence** — loops until fee and change are stable; handles size growth from adding a change output
- **Dust handling** — change below 546 sats is absorbed into fee (`SEND_ALL`); never creates non-standard outputs
- **RBF support** — BIP-125 opt-in via `nSequence = 0xFFFFFFFD`; full interaction matrix with locktime
- **Locktime** — block height or Unix timestamp `nLockTime`; anti-fee-sniping when `rbf: true` + `current_height`
- **PSBT generation** — complete BIP-174 serialization from scratch (`struct`, `base64`); no external Bitcoin libraries
- **Safety warnings** — `HIGH_FEE`, `SEND_ALL`, `DUST_CHANGE`, `RBF_SIGNALING`
- **Input validation** — strict schema: txid length/hex, vout type, duplicate UTXO detection, all field types
- **Explainability layer** — plain-English narrative of every decision made during construction
- **Web UI** — Simple mode (summary + value flow) and Developer mode (raw PSBT + protocol metadata)
- **Zero external dependencies** — only Flask for the web UI; core logic uses Python stdlib only

---

## Architecture

```
coin-smith/
├── coinsmith/
│   ├── core/
│   │   ├── builder.py       # Orchestrator — calls each module in sequence
│   │   ├── validator.py     # Fixture schema validation
│   │   ├── selection.py     # UTXO (coin) selection
│   │   ├── estimator.py     # vbytes estimation per script type
│   │   ├── fee_engine.py    # Iterative fee + change convergence
│   │   ├── locktime.py      # RBF / nLockTime logic (BIP-125 matrix)
│   │   ├── psbt_builder.py  # BIP-174 PSBT binary serialization
│   │   └── report.py        # JSON report + warning assembly
│   ├── web/
│   │   ├── app.py           # Flask server (3 endpoints)
│   │   ├── templates/       # HTML UI (single-page)
│   │   └── static/          # CSS + JS (no framework)
│   └── cli.py               # CLI entrypoint (coinsmith command)
├── api/
│   └── index.py             # Vercel WSGI entry point
├── tests/
│   ├── fixtures/            # 24 regression fixtures (edge cases)
│   └── test_all.py          # Unit + integration tests (35 tests)
├── examples/                # Minimal copy-paste inputs
│   ├── simple_transfer.json
│   ├── multi_input.json
│   └── rbf_opt_in.json
├── docs/                    # UI screenshots
├── Makefile                 # install / test / run targets
├── pyproject.toml
└── vercel.json
```

**Data flow:** `builder.py` is the only entry point. It calls `validator → selection → fee_engine → locktime → psbt_builder → report` in sequence. No module calls another except through `builder.py` — making each step independently testable.

---

## Quick Start

**Install:**

```bash
git clone https://github.com/SakshiKasat18/coin-smith.git
cd coin-smith
make install        # or: pip install -e .
```

**CLI:**

```bash
coinsmith examples/simple_transfer.json
coinsmith examples/rbf_opt_in.json --out tx.json
```

**Web UI:**

```bash
make run            # or: python -m coinsmith.web.app
# Open http://127.0.0.1:3000
```

---

## CLI Usage

The CLI reads a JSON fixture file, builds the transaction, and prints the result to stdout (or a file with `--out`).

```bash
coinsmith INPUT [--out FILE]
```

| Flag | Description |
|---|---|
| `INPUT` | Path to a JSON fixture file |
| `--out FILE` | Write output to file instead of stdout |

Exit codes: `0` on success, `1` on any error. Errors are printed to stderr.

**Input format:**

```json
{
  "network": "mainnet",
  "utxos": [
    {
      "txid": "aaaa...aaaa",
      "vout": 0,
      "value_sats": 100000,
      "script_pubkey_hex": "0014...",
      "script_type": "p2wpkh"
    }
  ],
  "payments": [
    {
      "script_pubkey_hex": "0014...",
      "script_type": "p2wpkh",
      "value_sats": 70000
    }
  ],
  "change": {
    "script_pubkey_hex": "0014...",
    "script_type": "p2wpkh"
  },
  "fee_rate_sat_vb": 5,
  "rbf": true,
  "current_height": 850000
}
```

Optional fields: `rbf`, `locktime`, `current_height`, `policy.max_inputs`.

---

## Example Output

```json
{
  "ok": true,
  "network": "mainnet",
  "strategy": "greedy",
  "selected_inputs": [
    {
      "txid": "aaaa...aaaa",
      "vout": 0,
      "value_sats": 100000,
      "script_type": "p2wpkh"
    }
  ],
  "outputs": [
    { "n": 0, "value_sats": 70000, "is_change": false },
    { "n": 1, "value_sats": 29300, "is_change": true }
  ],
  "change_index": 1,
  "fee_sats": 700,
  "fee_rate_sat_vb": 5.0,
  "vbytes": 140,
  "rbf_signaling": true,
  "locktime": 850000,
  "locktime_type": "block_height",
  "psbt_base64": "cHNidP8B...",
  "warnings": [{ "code": "RBF_SIGNALING" }]
}
```

**Balance invariant:** `sum(inputs) == sum(outputs) + fee_sats` — enforced in `builder.py` before the PSBT is built.

---

## Web UI

![CoinSmith Overview](docs/ui-overview.png)

The web UI has two modes:

**Simple mode** — for understanding what happened:
- total inputs and outputs, fee and fee rate, selected UTXOs, outputs with change labeled, value flow visualization, warning pills

**Developer mode** — for protocol-level inspection:
- `nSequence`, locktime type and value, raw PSBT (base64, copyable), full transaction metadata, plain-English construction narrative

![CoinSmith Details](docs/ui-details.png)

**Web API:**

| Endpoint | Method | Description |
|---|---|---|
| `GET /` | — | Serves the web UI |
| `GET /api/health` | — | Health check: `{"ok": true}` |
| `POST /api/build` | JSON body | Builds transaction, returns JSON report |

Request body is a JSON fixture (same format as CLI). Response is the full report or `{"ok": false, "error": {...}}`.

---

## Error Handling

All failures return a machine-readable JSON error:

```json
{ "ok": false, "error": { "code": "INSUFFICIENT_FUNDS", "message": "need 80000 sats, available 50000 sats" } }
```

Error codes: `INVALID_FIXTURE` · `INSUFFICIENT_FUNDS` · `POLICY_VIOLATION` · `BALANCE_ERROR` · `PSBT_ERROR` · `BUILD_ERROR`

---

## Running Tests

35 tests covering all modules: validator, estimator, locktime/RBF, coin selection, fee+change convergence, PSBT builder, and full end-to-end pipeline.

```bash
make install        # installs pytest and pytest-cov
make test           # runs pytest tests/ -v
```

The test suite includes:
- **Unit tests** — each module tested independently
- **Integration tests** — full fixture → report pipeline
- **Regression fixtures** — 24 edge-case JSON files covering dust, mixed script types, large UTXO pools, anti-fee-sniping, multi-payment, and policy enforcement

---

## Examples

Three copy-paste-ready examples in `examples/`:

| File | What it tests |
|---|---|
| `simple_transfer.json` | One P2WPKH input → payment + change |
| `multi_input.json` | Multiple UTXOs required to cover payment |
| `rbf_opt_in.json` | BIP-125 RBF with anti-fee-sniping locktime |

---

## Configuration

```bash
cp .env.example .env
```

| Variable | Default | Description |
|---|---|---|
| `PORT` | `3000` | Port for the local web server |

---

## Deploy to Vercel

```bash
npm i -g vercel
vercel
```

Vercel picks up `vercel.json` and `requirements.txt` automatically. All routes are served by the Flask app via `api/index.py`.

---

## Part of a Larger Bitcoin Toolkit

```
ChainLens → CoinSmith → Sherlock
Understand → Build    → Analyze
```

- **ChainLens** — parse and visualize Bitcoin transactions
- **CoinSmith** — construct transactions from structured inputs *(this project)*
- **Sherlock** — analyze transaction patterns at scale

---

## Contributing

Issues and pull requests are welcome. Run `make test` before submitting.

---

## License

MIT

---

## Acknowledgements

Built as part of [Summer of Bitcoin 2026](https://www.summerofbitcoin.org/) — Week 2 challenge.
