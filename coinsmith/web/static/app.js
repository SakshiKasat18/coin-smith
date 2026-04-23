/* ============================================================
   Coin Smith — Frontend Logic
   All results sections rendered in strict order:
     1. Summary stats
     2. Inputs / Outputs
     3. Value Flow
     4. Warnings
     5. Story (plain English — dynamic from JSON)
     6. Glossary (static HTML, always last)
   ============================================================ */
"use strict";

// ── State ──────────────────────────────────────────────────────
let currentReport = null;
let currentMode   = "simple";

// ── DOM helper ─────────────────────────────────────────────────
const $ = id => document.getElementById(id);

// ── Constants ──────────────────────────────────────────────────
const MAX_FIXTURE_BYTES = 200 * 1024; // 200 KB client-side guard
const PSBT_SNIPPET_LEN  = 80;

const WARN_META = {
  HIGH_FEE:      { icon: "🔴", label: "HIGH FEE",      desc: "Fee exceeds 1,000,000 sats or 200 sat/vB — unusually high." },
  DUST_CHANGE:   { icon: "🟡", label: "DUST CHANGE",   desc: "Change output is below the 546-sat dust threshold — unsafe to broadcast." },
  SEND_ALL:      { icon: "🟠", label: "SEND ALL",      desc: "No change output created — all leftover sats are absorbed as miner fee." },
  RBF_SIGNALING: { icon: "🔵", label: "RBF SIGNALING", desc: "Transaction opts into Replace-By-Fee — fee can be bumped before confirmation." },
};

const EXAMPLE = {
  network: "mainnet",
  utxos: [{
    txid: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    vout: 0, value_sats: 100000,
    script_pubkey_hex: "0014aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    script_type: "p2wpkh",
    address: "bc1qaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }],
  payments: [{
    address: "bc1qbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    script_pubkey_hex: "0014bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    script_type: "p2wpkh", value_sats: 70000
  }],
  change: {
    address: "bc1qcccccccccccccccccccccccccccccccccccccccc",
    script_pubkey_hex: "0014cccccccccccccccccccccccccccccccccccccccc",
    script_type: "p2wpkh"
  },
  fee_rate_sat_vb: 5, rbf: true,
  locktime: 850000, current_height: 850000
};

// ── Helpers ────────────────────────────────────────────────────
const fmt = n => Number(n).toLocaleString();
const esc = s => String(s).replace(/[&<>"']/g, c =>
  ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[c]));

// ================================================================
// INIT
// ================================================================
document.addEventListener("DOMContentLoaded", () => {
  $("buildBtn").addEventListener("click",   buildTx);
  $("loadBtn").addEventListener("click",    loadExample);
  $("clearBtn").addEventListener("click",   clearAll);
  $("modeSimple").addEventListener("click", () => setMode("simple"));
  $("modeDev").addEventListener("click",    () => setMode("dev"));
  $("copyBtn").addEventListener("click",    copyPsbt);

  // ── File upload: read selected JSON file into the fixture textarea ──
  $("fixtureUpload").addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (!file) return;

    // Show filename next to button
    $("uploadFilename").textContent = file.name;

    const reader = new FileReader();
    reader.onload = (event) => {
      // Populate textarea — do NOT auto-submit
      $("fixture").value = event.target.result;
      $("fixture").focus();
    };
    reader.onerror = () => {
      showError(`Could not read file "${file.name}". Please try again.`);
    };
    reader.readAsText(file);

    // Reset the input so the same file can be re-selected if needed
    e.target.value = "";
  });

  setMode("simple");
  checkHealth();
});

// ================================================================
// MODE TOGGLE
// ================================================================
function setMode(mode) {
  currentMode = mode;
  $("modeSimple").classList.toggle("active", mode === "simple");
  $("modeDev").classList.toggle("active",    mode === "dev");
  if (currentReport && currentReport.ok) {
    $("simpleView").classList.toggle("hidden", mode !== "simple");
    $("devView").classList.toggle("hidden",    mode !== "dev");
  }
}

// ================================================================
// HEALTH CHECK
// ================================================================
async function checkHealth() {
  try {
    const r = await fetch("/api/health");
    if (r.ok && (await r.json()).ok) {
      $("statusDot").className = "status-dot online";
    }
  } catch (_) { /* offline — dot stays grey */ }
}

// ================================================================
// LOAD EXAMPLE / CLEAR
// ================================================================
function loadExample() {
  $("fixture").value = JSON.stringify(EXAMPLE, null, 2);
  $("fixture").focus();
}

function clearAll() {
  $("fixture").value = "";
  $("uploadFilename").textContent = "";
  $("errorPanel").classList.add("hidden");
  $("results").classList.add("hidden");
  $("storySection").classList.add("hidden");
  $("idlePlaceholder").classList.remove("hidden");
  currentReport = null;
}

// ================================================================
// BUILD TRANSACTION
// ================================================================
async function buildTx() {
  const raw = $("fixture").value.trim();

  // ── Client-side guards ──────────────────────────────────────
  if (!raw) {
    showError("Please paste a fixture JSON in the input area."); return;
  }
  if (new Blob([raw]).size > MAX_FIXTURE_BYTES) {
    showError(
      `Fixture JSON exceeds the ${(MAX_FIXTURE_BYTES / 1024).toFixed(0)} KB limit. ` +
      "Please check your input."
    ); return;
  }

  let fixture;
  try {
    fixture = JSON.parse(raw);
  } catch (e) {
    showError(`Invalid JSON — ${e.message}`); return;
  }

  if (typeof fixture !== "object" || fixture === null || Array.isArray(fixture)) {
    showError("Fixture must be a JSON object, not an array or primitive."); return;
  }

  // ── Fire the request ────────────────────────────────────────
  setBuilding(true);
  $("errorPanel").classList.add("hidden");
  $("results").classList.add("hidden");
  $("storySection").classList.add("hidden");

  try {
    const resp = await fetch("/api/build", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(fixture)
    });

    let data;
    try {
      data = await resp.json();
    } catch (e) {
      throw new Error(`Server returned a non-JSON response (HTTP ${resp.status}).`);
    }

    currentReport = data;
    renderReport(data);
  } catch (e) {
    showError(`Request failed — ${e.message}`);
  } finally {
    setBuilding(false);
  }
}

function setBuilding(on) {
  $("buildBtn").disabled = on;
  $("buildBtn").classList.toggle("loading", on);
  $("fixture").classList.toggle("building", on);
}

// ================================================================
// SHOW ERROR
// ================================================================
function showError(msg) {
  $("errorPanel").classList.remove("hidden");
  $("errorMsg").innerHTML = `<strong>Error</strong>${esc(msg)}`;
}

// ================================================================
// RENDER REPORT — top-level dispatcher
// ================================================================
function renderReport(r) {
  $("idlePlaceholder").classList.add("hidden");

  if (!r.ok) {
    showError(`[${esc(r.error?.code || "ERROR")}] ${esc(r.error?.message || "Unknown error")}`);
    $("simpleView").classList.add("hidden");
    $("devView").classList.add("hidden");
    $("results").classList.remove("hidden");
    return;
  }

  $("errorPanel").classList.add("hidden");

  const inputTotal = r.selected_inputs.reduce((s, i) => s + i.value_sats, 0);
  const changeOut  = r.outputs.find(o => o.is_change) || null;
  const payOuts    = r.outputs.filter(o => !o.is_change);

  // ── Render into BOTH simple and dev panels ──────────────────
  renderStats(r, inputTotal, "statsGrid",      "rbfLockRow");
  renderStats(r, inputTotal, "statsGridDev",   "rbfLockRowDev");
  renderIOList(r.selected_inputs, "inputsList",    "input");
  renderIOList(r.selected_inputs, "inputsListDev", "input");
  renderIOList(r.outputs,         "outputsList",    "output");
  renderIOList(r.outputs,         "outputsListDev", "output");
  renderFlow(r, payOuts, changeOut);
  renderWarnings(r.warnings, "warningsPanel",    "warningsList",    "warningsDescList");
  renderWarnings(r.warnings, "warningsPanelDev", "warningsListDev", "warningsDescListDev");

  // ── Tech details (dev-only) ──────────────────────────────────
  renderTech(r);

  // ── Story (plain English) — shown in BOTH modes, below results
  renderStory(r, inputTotal, payOuts, changeOut);

  // Show results and story
  $("results").classList.remove("hidden");
  $("results").classList.add("animate-in");
  $("storySection").classList.remove("hidden");
  $("storySection").classList.add("animate-in");

  // Apply current mode
  $("simpleView").classList.toggle("hidden", currentMode !== "simple");
  $("devView").classList.toggle("hidden",    currentMode !== "dev");
}

// ================================================================
// STATS GRID + RBF/LOCK ROW
// (renders into two separate panel instances: simple + dev)
// ================================================================
function renderStats(r, inputTotal, gridId, rowId) {
  const outputTotal = r.outputs.reduce((s, o) => s + o.value_sats, 0);
  $(gridId).innerHTML = `
    <div class="stat-card blue">
      <div class="stat-label">Total In</div>
      <div class="stat-value blue">${fmt(inputTotal)}</div>
      <div class="stat-unit">sats</div>
    </div>
    <div class="stat-card green">
      <div class="stat-label">Total Out</div>
      <div class="stat-value green">${fmt(outputTotal)}</div>
      <div class="stat-unit">sats</div>
    </div>
    <div class="stat-card yellow">
      <div class="stat-label">Fee</div>
      <div class="stat-value yellow">${fmt(r.fee_sats)}</div>
      <div class="stat-unit">sats</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Fee Rate</div>
      <div class="stat-value">${Number(r.fee_rate_sat_vb).toFixed(2)}</div>
      <div class="stat-unit">sat/vB</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Size</div>
      <div class="stat-value white">${r.vbytes}</div>
      <div class="stat-unit">vbytes</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Inputs / Outs</div>
      <div class="stat-value white">${r.selected_inputs.length} / ${r.outputs.length}</div>
    </div>`;

  const rbfHtml = r.rbf_signaling
    ? `<span class="rbf-pill rbf-on">🔄 RBF On</span>`
    : `<span class="rbf-pill rbf-off">🔒 RBF Off</span>`;
  const ltClass = r.locktime_type === "none" ? "lt-pill lt-none" : "lt-pill";
  const ltIcon  = r.locktime_type === "unix_timestamp" ? "⏰"
                : r.locktime_type === "block_height"   ? "🧱" : "—";
  const ltText  = r.locktime_type === "none"
    ? "No Timelock"
    : `${ltIcon} ${fmt(r.locktime)} (${r.locktime_type.replace(/_/g, " ")})`;

  $(rowId).innerHTML = `
    ${rbfHtml}
    <span class="${ltClass}">${ltText}</span>
    <span class="net-pill">testnet</span>`;
}

// ================================================================
// INPUT / OUTPUT LIST (shared renderer for both panels)
// mode: "input" | "output"
// ================================================================
function renderIOList(items, listId, mode) {
  if (!items.length) {
    $(listId).innerHTML = `<li class="text-muted" style="font-size:.83rem">None</li>`;
    return;
  }

  if (mode === "input") {
    $(listId).innerHTML = items.map(inp => `
      <li class="io-item is-input">
        <div class="io-item-top">
          <span class="io-sats text-accent">${fmt(inp.value_sats)} sats</span>
          <div class="io-tags"><span class="badge badge-script">${esc(inp.script_type)}</span></div>
        </div>
        <div class="txid">${esc(inp.txid)}:<strong>${inp.vout}</strong></div>
        ${inp.address ? `<div class="txid">${esc(inp.address)}</div>` : ""}
      </li>`).join("");
  } else {
    $(listId).innerHTML = items.map(o => {
      const badge = o.is_change
        ? `<span class="badge badge-change">✦ CHANGE</span>`
        : `<span class="badge badge-payment">PAYMENT</span>`;
      return `
      <li class="io-item ${o.is_change ? "is-change" : "is-payment"}">
        <div class="io-item-top">
          <span class="io-sats ${o.is_change ? "text-green" : ""}">${fmt(o.value_sats)} sats</span>
          <div class="io-tags">${badge}<span class="badge badge-script">${esc(o.script_type)}</span></div>
        </div>
        ${o.address ? `<div class="txid">${esc(o.address)}</div>` : ""}
      </li>`;
    }).join("");
  }
}

// ================================================================
// VALUE FLOW DIAGRAM (simple view only — one instance)
// ================================================================
function renderFlow(r, payOuts, changeOut) {
  // Inputs box
  $("flowInputs").innerHTML = `
    <div class="flow-label">📥 Inputs (${r.selected_inputs.length})</div>
    ${r.selected_inputs.map((inp, i) => `
      <div class="flow-row" style="${i > 0 ? "border-top:1px solid var(--border);margin-top:6px;padding-top:10px" : ""}">
        <span class="flow-sats">${fmt(inp.value_sats)} sats</span>
        <span class="badge badge-script">${esc(inp.script_type)}</span>
      </div>`).join("")}`;

  // Transaction box
  $("flowTx").innerHTML = `
    <div class="flow-label">⚡ Transaction</div>
    <div class="flow-row">
      <span class="flow-type">Fee</span>
      <span class="flow-sats text-yellow">${fmt(r.fee_sats)} sats</span>
    </div>
    <div class="flow-row">
      <span class="flow-type">Rate</span>
      <span class="flow-sats">${Number(r.fee_rate_sat_vb).toFixed(2)} sat/vB</span>
    </div>
    <div class="flow-row">
      <span class="flow-type">Size</span>
      <span class="flow-sats">${r.vbytes} vbytes</span>
    </div>`;

  // Outputs box
  $("flowOutputs").innerHTML = `
    <div class="flow-label">📤 Outputs (${r.outputs.length})</div>
    ${r.outputs.map((o, i) => {
      const badge = o.is_change
        ? `<span class="badge badge-change">CHANGE</span>`
        : `<span class="badge badge-payment">PAYMENT</span>`;
      return `
      <div class="flow-row" style="${i > 0 ? "border-top:1px solid var(--border);margin-top:6px;padding-top:10px" : ""}">
        <span class="flow-sats ${o.is_change ? "text-green" : ""}">${fmt(o.value_sats)} sats</span>
        ${badge}
      </div>`;
    }).join("")}`;
}

// ================================================================
// WARNINGS PANEL (rendered into two panel instances)
// ================================================================
function renderWarnings(warnings, panelId, listId, descId) {
  const panel = $(panelId);
  if (!warnings || !warnings.length) { panel.classList.add("hidden"); return; }
  panel.classList.remove("hidden");

  $(listId).innerHTML = warnings.map(w => {
    const m = WARN_META[w.code] || { icon: "⚠️", label: w.code, desc: "" };
    return `<span class="warn warn-${esc(w.code)}" title="${esc(m.desc)}">${m.icon} ${m.label}</span>`;
  }).join("");

  $(descId).innerHTML = warnings.map(w => {
    const m = WARN_META[w.code] || { icon: "⚠️", label: w.code, desc: w.code };
    return `<div class="warn-desc"><span class="warn-desc-dot">${m.icon}</span><span>${esc(m.desc)}</span></div>`;
  }).join("");
}

// ================================================================
// DYNAMIC STORY — generated entirely from the JSON report fields.
// No hardcoded values. Works for any fixture.
// ================================================================
function renderStory(r, inputTotal, payOuts, changeOut) {
  const nIn      = r.selected_inputs.length;
  const coinWord = nIn === 1 ? "coin" : "coins";
  const feeRate  = Number(r.fee_rate_sat_vb).toFixed(1);

  let html = "";

  // Paragraph 1: coin selection
  html += `<div class="story-para">
    Your wallet selected <strong>${nIn} ${coinWord}</strong> from your available funds,
    totalling <strong>${fmt(inputTotal)} sats</strong>.
  </div>`;

  // Paragraph 2: where the money goes
  html += `<div class="story-para">The transaction sends:</div>
  <div style="margin-top:6px;display:flex;flex-direction:column;gap:4px;">`;

  if (payOuts.length === 0) {
    // Edge case: no explicit payment outputs (shouldn't happen in valid fixtures)
    html += `<div class="story-item">
      <span class="story-bullet">→</span>
      <span>No payment outputs (all funds returned as change or fee)</span>
    </div>`;
  } else {
    payOuts.forEach(o => {
      const addrSnippet = o.address
        ? ` to <span class="mono" style="font-size:0.79rem;color:var(--muted)">${esc(o.address.slice(0, 16))}…</span>`
        : " to a recipient";
      html += `<div class="story-item">
        <span class="story-bullet">→</span>
        <span><strong>${fmt(o.value_sats)} sats</strong>${addrSnippet}</span>
      </div>`;
    });
  }

  if (changeOut) {
    html += `<div class="story-item">
      <span class="story-bullet">→</span>
      <span><strong>${fmt(changeOut.value_sats)} sats</strong> returned to your wallet as <strong>change</strong></span>
    </div>`;
  } else {
    html += `<div class="story-item">
      <span class="story-bullet" style="color:var(--accent)">⚠</span>
      <span>No change output — leftover sats become the miner fee (send-all)</span>
    </div>`;
  }

  html += `</div>`;

  // Paragraph 3: fee breakdown
  html += `<div class="story-para">
    Miner fee: <strong>${fmt(r.fee_sats)} sats</strong>
    <span class="text-muted">&nbsp;(${feeRate} sat/vB × ${r.vbytes} vbytes)</span>
  </div>`;

  // Conditional: RBF
  if (r.rbf_signaling) {
    html += `<div class="story-note rbf">
      🔄 This transaction signals <strong>Replace-By-Fee</strong> — if it gets stuck in the mempool,
      you can broadcast a replacement with a higher fee before it confirms.
    </div>`;
  }

  // Conditional: locktime
  if (r.locktime_type !== "none") {
    const ltDesc = r.locktime_type === "block_height"
      ? `block height <strong>${fmt(r.locktime)}</strong>`
      : `Unix timestamp <strong>${fmt(r.locktime)}</strong>`;
    html += `<div class="story-note lock">
      🔒 This transaction is <strong>timelocked</strong> — miners cannot include it in a block
      before ${ltDesc}.
    </div>`;
  }

  $("storyBox").innerHTML = html;
}

// ================================================================
// TECHNICAL TABLE + PSBT SNIPPET
// ================================================================
function renderTech(r) {
  const yesNo = v => v
    ? `<span class="badge" style="background:rgba(69,170,242,.12);color:var(--blue);border:1px solid rgba(69,170,242,.3)">Yes</span>`
    : `<span class="badge badge-script">No</span>`;

  const rows = [
    ["Network",       `<span class="net-pill">testnet</span>`],
    ["Strategy",      esc(r.strategy || "greedy")],
    ["vBytes",        `${r.vbytes} vbytes`],
    ["Fee",           `${fmt(r.fee_sats)} sats`],
    ["Fee Rate",      `${Number(r.fee_rate_sat_vb).toFixed(4)} sat/vB`],
    ["Change Index",  r.change_index !== null && r.change_index !== undefined
                        ? String(r.change_index) : "none"],
    ["RBF Signaling", yesNo(r.rbf_signaling)],
    ["Locktime",      fmt(r.locktime)],
    ["Locktime Type", esc(r.locktime_type)],
  ];
  $("techTable").innerHTML = rows.map(([k, v]) =>
    `<tr><td>${k}</td><td>${v}</td></tr>`).join("");

  // PSBT snippet: show first N chars + ellipsis + last N chars
  const psbt = r.psbt_base64 || "";
  let psbtHtml;
  if (psbt.length <= PSBT_SNIPPET_LEN * 2 + 8) {
    // Short enough to show in full
    psbtHtml = `<span>${esc(psbt)}</span>`;
  } else {
    const head = esc(psbt.slice(0, PSBT_SNIPPET_LEN));
    const tail = esc(psbt.slice(-PSBT_SNIPPET_LEN));
    psbtHtml   =
      `<span>${head}</span>` +
      `<span class="psbt-ellipsis">  ……  </span>` +
      `<span>${tail}</span>`;
  }
  $("psbtSnippet").innerHTML = psbtHtml;
}

// ================================================================
// COPY PSBT (full string, not snippet)
// ================================================================
function copyPsbt() {
  if (!currentReport?.psbt_base64) return;
  const btn  = $("copyBtn");
  const full = currentReport.psbt_base64;

  const restore = () => {
    btn.textContent = "📋 Copy PSBT";
    btn.classList.remove("copied");
  };

  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(full).then(() => {
      btn.textContent = "✓ Copied!";
      btn.classList.add("copied");
      setTimeout(restore, 2200);
    }).catch(() => fallbackCopy(full, btn, restore));
  } else {
    fallbackCopy(full, btn, restore);
  }
}

function fallbackCopy(text, btn, restore) {
  const ta = Object.assign(document.createElement("textarea"), {
    value: text,
    style: "position:fixed;top:0;left:0;opacity:0"
  });
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand("copy");
    btn.textContent = "✓ Copied!";
    btn.classList.add("copied");
    setTimeout(restore, 2200);
  } catch (_) {
    btn.textContent = "Copy failed";
    setTimeout(restore, 2200);
  }
  document.body.removeChild(ta);
}
