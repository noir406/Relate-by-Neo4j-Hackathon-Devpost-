# -*- coding: utf-8 -*-
"""Single-user local HTTP server for StructMem on Neo4j Relate (POST /add, POST /search, POST /verify)."""
from __future__ import annotations

import argparse
import atexit
import base64
from contextlib import ExitStack, closing
from ipaddress import ip_address
import json
import os
import re
import shutil
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from collections.abc import Callable
from review_contract import english_review
from structmem.orthogonal import StateFlowWorkbench
from structmem.prepayment import review_prepayment

from structmem.api import StructMemService
from structmem.llm_client import OpenAICompatClient, load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))
DEMO_PACKS = ("project-decisions", "analogy-smokescreen")
PACK_HEADER = "X-StructMem-Pack"
PICKER_HEADER = "X-StructMem-Local-UI"

HTML_UI = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StructMem on Neo4j Relate</title>
<style>html{color-scheme:light dark}body{margin:0}</style>
</head>
<body>
<div id="structmem-review-desk" lang="en">
  <header class="top">
    <div class="brand"><span class="brand-symbol" aria-hidden="true"><span></span><span></span><span></span></span><div><strong>StructMem</strong><small>on Neo4j Relate</small></div></div>
    <div class="pack-controls"><label id="packControl" hidden>Mechanism pack
      <select id="packChoice"></select></label><button type="button" id="browseGraphFile" hidden>Open .rl…</button><div class="pack" id="pack" aria-live="polite"></div></div>
  </header>
  <div id="stats" class="stats" aria-label="Relate graph statistics"></div>
  <p id="packStatus" role="status"></p>
  <main>
  <div class="desk" id="reviewView" hidden>
    <div class="explorer-nav"><button type="button" id="returnGraph">← Mechanism graph</button><button type="button" id="openWorkbenchFromReview">State .rl Workbench ⊗</button></div>
    <div id="contractWorkflow">
    <div class="intro"><h1>Prepayment review</h1><p>Trace who gets paid, who owes the refund, and what protects the advance.</p></div>
    <div class="controls" aria-label="Contract examples">
      <button class="primary" type="button" data-case="split">Run example</button>
      <button type="button" data-case="partial">Partial Contract</button>
      <button type="button" data-case="safe">Real US SEC clause (Retained)</button>
      <button type="button" data-case="azul">Real US SEC Multi-Stream (Azul/ATR)</button>
      <button type="button" data-case="guarantee">Real Public Guarantee (Chinese source)</button>
      <button class="edit" type="button" id="openContract" aria-controls="contractEditor" aria-expanded="false">Review contract</button>
    </div>
    <form id="contractEditor" class="editor" hidden>
      <label for="prepaymentText">Contract text</label>
      <textarea id="prepaymentText" rows="5" spellcheck="false" placeholder="Paste the payment, delivery, refund, and security clauses"></textarea>
      <details>
        <summary>Apply reviewer evidence</summary>
        <label for="contractEvidence">Condition evidence (JSON)</label>
        <textarea id="contractEvidence" rows="3" spellcheck="false" aria-describedby="conditionFormat"></textarea>
        <p id="conditionFormat">For each edge, submit observations with a criterion ID, a judgment, and an exact quote from the text.</p>
      </details>
      <div class="editor-actions"><button class="primary" type="submit">Analyze text</button><span id="editorNote"></span></div>
    </form>
    <p id="prepaymentStatus" class="status" role="status"></p>
    <p id="reviewError" class="error" role="alert" hidden></p>
    <div id="prepaymentResults" hidden>
      <section id="assessment" class="assessment" aria-label="Contract assessment">
        <div><div id="assessmentBadge" class="verdict"></div><h2 id="assessmentTitle"></h2><p id="assessmentCheck"></p></div>
        <div class="assessment-side">
          <div class="case-source" id="caseSource"></div>
          <button type="button" id="sendReviewToWorkbench">Send to State .rl Workbench ⊗</button>
        </div>
      </section>
      <section id="facts" class="facts" aria-label="Evidence from the contract"></section>
      <section id="streamSection" class="streams-panel" aria-label="Payment streams and structural findings" hidden>
        <div class="streams-head"><h2>Payment streams &amp; structural findings</h2><small id="streamSummary"></small></div>
        <div id="streamWarnings" class="stream-warnings"></div>
        <div id="streamCards" class="stream-cards"></div>
      </section>
      <section class="graph" aria-labelledby="graphTitle">
        <header class="section-head"><div><h2 id="graphTitle">Relate paths</h2><p id="graphSummary"></p></div><div class="key" aria-label="Relationship styles"><span><i></i>Assessment</span><span><i></i>Distinction</span><span><i></i>Trigger to verify</span></div></header>
        <div id="graphFrame">
          <svg id="reviewGraph" role="group" aria-label="Directed Relate graph"></svg>
        </div>
        <aside id="reviewNodePanel" class="review-node-panel" aria-labelledby="reviewNodeName" hidden>
          <div class="review-node-top"><span>Node inspector</span><code id="reviewNodeId"></code>
            <button type="button" id="clearReviewNode">Clear selection</button></div>
          <div class="review-node-body" aria-live="polite">
            <div><h3 id="reviewNodeName"></h3><p id="reviewNodeSummary"></p></div>
            <div id="reviewNodeChecks" hidden><h3>Evidence to look for</h3><ul id="reviewNodeCheckRows"></ul></div>
          </div>
        </aside>
        <footer class="graph-foot">
          <div class="edge-evidence" id="edgeEvidence" aria-live="polite"></div>
          <button type="button" class="overview-launch" id="openGraph" aria-controls="graphExplorer" disabled>
            <svg id="overviewMap" width="75" height="43" aria-hidden="true"></svg>
            <span><strong id="overviewTitle">Open full sphere ↗</strong><small id="overviewLabel">Loading mechanism graph…</small></span>
          </button>
        </footer>
      </section>
      <div class="followup">
        <section class="findings" id="comparison"><h2>Compare the evidence</h2><div id="comparisonRows"></div></section>
        <section class="findings checklist"><h2>What to verify next</h2><ol id="questionRows"></ol></section>
      </div>
      <details class="findings" id="prunedPaths" hidden>
        <summary>Ruled-out paths</summary><div id="prunedPathRows"></div>
      </details>
    </div>
    </div>
    <details class="tools">
      <summary>Memory and graph tools</summary>
      <div class="tool-grid">
        <form id="addForm">
          <h2>Record a postmortem <code>POST /add</code></h2>
          <label for="raw">Original quote or raw text</label><textarea id="raw" rows="3"></textarea>
          <label for="src">Source or provenance</label><input id="src">
          <details><summary>Optional fields</summary>
            <label for="title">Title</label><input id="title">
            <label for="fact">Concrete fact</label><input id="fact">
            <label for="trig">Trigger condition</label><input id="trig">
            <label for="out">Outcome or verdict</label><input id="out">
            <label for="clause">Changed clause</label><input id="clause">
            <label for="mid">Mechanism ID</label><input id="mid">
          </details>
          <button type="submit">Add memory</button>
          <pre id="addOut" aria-live="polite"></pre>
        </form>
        <form id="searchForm">
          <h2>Search the graph <code>POST /search</code></h2>
          <label for="q">Proposal or contract context</label><textarea id="q" rows="3"></textarea>
          <label for="tier">Target model tier</label><select id="tier"><option value="strong">Strong</option><option value="fast">Fast</option></select>
          <details><summary>Numerical inputs and directed conditions</summary>
            <label for="rule">Numerical rule</label><input id="rule">
            <label for="b75">Numerical inputs (JSON)</label><input id="b75">
            <label for="conditions">Condition evidence (JSON)</label><textarea id="conditions" rows="2"></textarea>
          </details>
          <button type="submit">Query Relate (.rl)</button>
          <p id="reviewOut" role="status"></p>
          <section id="evidenceConflicts" aria-label="Conflicting evidence" aria-live="polite" hidden></section>
          <pre id="searchOut" aria-live="polite"></pre>
        </form>
      </div>
    </details>
  </div>
  <section class="desk explorer" id="graphExplorer" aria-labelledby="explorerTitle" hidden>
    <div class="explorer-nav"><div class="graph-actions"><button type="button" id="backReview">Contract and memory tools</button><button type="button" id="openWorkbenchFromGraph">State .rl Workbench ⊗</button><button type="button" id="toggleSphere" aria-pressed="false">Show sphere</button><button type="button" id="toggleSphereFiber" aria-pressed="false" hidden>Orthogonal fiber: OFF</button></div><span id="explorerAssessment"></span></div>
    <header class="explorer-intro"><div><h1 id="explorerTitle" tabindex="-1">Mechanism graph</h1><p id="explorerSummary"></p></div>
      <div class="graph-pickers"><label class="path-picker" for="mechanismPicker">Find a mechanism<select id="mechanismPicker"></select></label>
      <label class="path-picker" for="casePath">Highlight review path<select id="casePath"></select></label></div>
    </header>
    <div class="explorer-layout">
      <section class="graph-map" aria-label="Complete loaded mechanism graph">
        <div class="map-legend"><span><i class="legend-solid"></i>Evolution to check</span><span><i class="legend-dashed"></i>Distinction</span><span><i class="legend-muted"></i>Other graph links</span></div>
        <svg id="mechanismMap" role="group" aria-label="Explore connected mechanism nodes"></svg>
        <div id="sphereViewport" hidden><div class="sphere-turns" aria-label="Rotate the sphere">
          <button type="button" data-sphere-turn="-1,0" aria-label="Rotate left">←</button>
          <button type="button" data-sphere-turn="1,0" aria-label="Rotate right">→</button>
          <button type="button" data-sphere-turn="0,-1" aria-label="Rotate up">↑</button>
          <button type="button" data-sphere-turn="0,1" aria-label="Rotate down">↓</button>
        </div><canvas id="sphereCanvas" aria-label="Drag to rotate. Use Find a mechanism to select by keyboard."></canvas>
        <div id="sphereDomains" aria-label="Center on a domain" hidden></div></div>
        <p id="mapStatus" role="status"></p>
      </section>
      <aside class="node-inspector" aria-labelledby="inspectorTitle">
        <div class="inspector-top"><span>Node inspector</span><code id="inspectorId"></code></div>
        <div class="inspector-main">
          <p id="inspectorRole"></p>
          <h2 id="inspectorTitle"></h2>
          <p id="inspectorSummary"></p>
          <section id="inspectorOrthogonal" class="inspector-ortho" hidden>
            <h3>Orthogonal fiber (Flow.rl ⊗ Rules.rl)</h3>
            <div id="inspectorOrthoRows"></div>
            <button type="button" id="inspectorJumpWorkbench">Edit in State .rl Workbench ⊗</button>
          </section>
          <section id="inspectorContext" hidden><h3 id="inspectorContextTitle"></h3><p id="inspectorContextText"></p><p id="inspectorContextEvidence"></p></section>
          <section id="inspectorCards" hidden><h3>Anchored case cards</h3><div id="inspectorCardRows"></div></section>
          <section id="inspectorChecks" hidden><h3>Evidence to look for</h3><ul id="inspectorCheckRows"></ul></section>
        </div>
        <div class="inspector-links" id="inspectorLinks"><h3>Connected nodes</h3><div id="inspectorNeighbors"></div><button type="button" id="showNodePaths">Show paths from this node</button></div>
      </aside>
    </div>
  </section>
  <section class="desk workbench" id="workbenchView" aria-labelledby="wbTitle" hidden>
    <div class="explorer-nav">
      <div class="graph-actions">
        <button type="button" id="wbBackGraph">← Mechanism graph</button>
        <button type="button" id="wbBackReview">Contract review</button>
        <button type="button" class="primary" id="wbProjectSphere">Project onto 3D Sphere ↗</button>
      </div>
      <span id="wbRulesLabel" class="wb-pack-pill"></span>
    </div>
    <header class="wb-head">
      <div>
        <h1 id="wbTitle" tabindex="-1">State-Transition .rl Workbench (Flow.rl ⊗ Rules.rl)</h1>
        <p id="wbDesc">Author live state-transition &amp; funding-flow graphs, project orthogonally onto any Rules .rl pack, export separate or composite .rl files, and link to the 3D sphere.</p>
      </div>
      <div class="wb-io">
        <button type="button" id="wbExportFlow">Export Flow .rl</button>
        <button type="button" id="wbExportRules">Export Rules .rl</button>
        <button type="button" class="primary" id="wbExportProduct">Export Orthogonal Product .rl</button>
        <button type="button" id="wbImportBtn">Import .rl…</button>
        <button type="button" id="wbTransposeXBtn" title="Mount ANY .rl (including rules.rl) onto Axis X as a live flow graph">Transpose → Axis X</button>
        <button type="button" id="wbTransposeYBtn" title="Mount ANY .rl (including flow.rl) onto Axis Y as a dual rule/reference sphere">Transpose → Axis Y</button>
        <input type="file" id="wbImportInput" accept=".rl" hidden>
      </div>
    </header>
    <div class="wb-presets" aria-label="Workbench presets">
      <span>Presets:</span>
      <button type="button" data-wb-preset="multistream">C1/C2/C3 Multi-Stream</button>
      <button type="button" data-wb-preset="cross-loop">3-Doc Cash-Sweep Loop</button>
      <button type="button" data-wb-preset="subcontract-fsm">Back-and-Forth Subcontract + FSM</button>
      <button type="button" data-wb-preset="figure8">Figure-8 Dual-Loop</button>
      <button type="button" data-wb-preset="blank">Blank Graph</button>
      <span id="wbStatus" class="status" role="status"></span>
    </div>
    <div id="wbSummaryBar" class="wb-summary"></div>
    <div id="wbCompatBanner" class="wb-compat" hidden></div>
    <div class="wb-grid">
      <section class="wb-panel">
        <h2>Axis X · Live State-Transition / Flow Graph (<code>flow.rl</code>)</h2>
        <div id="wbCanvasWrap"><svg id="wbFlowSvg" role="img" aria-label="Axis X state transition topology"></svg></div>
        <div id="wbCycleAlert" class="wb-alert" hidden></div>
        <h3>Edges &amp; Counterfactual Switches</h3>
        <div id="wbEdgeList" class="wb-list"></div>
        <details id="wbBounds">
          <summary>Check path bounds</summary>
          <p class="wb-hint">This read-only check uses the normalized workbench graph. It cannot override the original contract.</p>
          <form id="wbBoundsForm">
            <div class="wb-row">
              <label>Start<select id="wbBoundsStart" required></select></label>
              <label>Target<select id="wbBoundsTarget" required></select></label>
              <label>Stream<select id="wbBoundsStream"></select></label>
            </div>
            <p class="wb-hint">Each path stays in one stream. Edges without a stream are shared. Enabled edges count as certain unless selected below.</p>
            <label>Relations in order (comma-separated)<input id="wbBoundsSteps" list="wbBoundsTypes" placeholder="PAYS, PAYS" required></label>
            <datalist id="wbBoundsTypes"></datalist>
            <label>Uncertain edges (optional, select one or more)<select id="wbBoundsEdges" multiple size="4"></select></label>
            <label><input type="checkbox" id="wbBoundsComplete"> This graph includes every possible edge relevant to this query.</label>
            <div class="wb-actions"><button id="wbBoundsCheck" type="submit">Check path</button></div>
            <div id="wbBoundsResult" role="status"></div>
          </form>
        </details>
        <div class="wb-forms">
          <form id="wbNodeForm" novalidate>
            <h3>Add / Update Node</h3>
            <div class="wb-row">
              <label>ID<input id="wbNodeId" placeholder="[Node ID]" required></label>
              <label>Kind<select id="wbNodeKind"><option value="Entity">Entity</option><option value="Stream">Stream</option><option value="State">State</option></select></label>
              <label>Anchor Rule<select id="wbNodeAnchor"></select></label>
            </div>
            <div class="wb-row">
              <label>Label<input id="wbNodeLabel" placeholder="[Display Label]"></label>
              <label><span id="wbLblNode1">Amount</span><input id="wbNodeAmount" placeholder="[Amount]"></label>
              <label><span id="wbLblNode2">Period</span><input id="wbNodePeriod" placeholder="[Period]"></label>
            </div>
            <div class="wb-actions"><button type="submit">Save node</button><span id="wbNodeError" class="status error" role="alert"></span></div>
          </form>
          <form id="wbEdgeForm" novalidate>
            <h3>Add Directed Edge / Transition</h3>
            <div class="wb-row">
              <label>From<select id="wbEdgeFrom"></select></label>
              <label>Relation<input id="wbEdgeType" list="wbEdgeTypeList" placeholder="[Relation]" required><datalist id="wbEdgeTypeList"></datalist></label>
              <label>To<select id="wbEdgeTo"></select></label>
            </div>
            <div class="wb-row">
              <label><span id="wbLblEdgeDoc">Doc ID</span><input id="wbEdgeDoc" placeholder="[Doc ID]"></label>
              <label><span id="wbLblEdgeStream">Stream ID</span><input id="wbEdgeStream" placeholder="[Stream ID]"></label>
            </div>
            <label><span id="wbLblEdgeQuote">Verbatim Quote</span><input id="wbEdgeQuote" placeholder="[Verbatim Quote]"></label>
            <div class="wb-actions"><button type="submit">Add edge</button><span id="wbEdgeError" class="status error" role="alert"></span></div>
          </form>
        </div>
      </section>
      <section class="wb-panel">
        <h2>Orthogonal Product Matrix (<code>Flow.rl ⊗ Rules.rl</code>)</h2>
        <p class="wb-hint">Each <code>(Instance Unit × Rule Edge)</code> cell runs an independent state machine. Refuting C1 never prunes C2/C3; click any row to center the 3D Sphere.</p>
        <div class="wb-table-wrap"><table class="wb-table"><thead><tr><th>Instance Unit (Axis X)</th><th>Rule Edge (Axis Y)</th><th>State</th><th>Verdict &amp; Reason</th><th>3D</th></tr></thead><tbody id="wbMatrixBody"></tbody></table></div>
        <h3>Composite Product Transitions (<code>PRODUCT_TRANSITION</code>)</h3>
        <div id="wbTransList" class="wb-list"></div>
        <form id="wbEvidenceForm" novalidate>
          <h3>Apply Per-Unit Evidence State Transition</h3>
          <div class="wb-row">
            <label>Target Unit<select id="wbEvUnit"></select></label>
            <label>Rule Edge (Axis Y)<select id="wbEvRule"></select></label>
            <label>Judgment<select id="wbEvStatus"><option value="refuted">Refute (Prune cell)</option><option value="confirmed">Confirm (Activate 2nd-hop)</option></select></label>
          </div>
          <label>Evidence Quote<input id="wbEvQuote" placeholder="e.g. For C2, intermediary E exclusively controls payout account." required></label>
          <div class="wb-actions">
            <button type="submit" class="primary">Apply transition</button>
            <button type="button" id="wbQuickConfirmC2">Quick: Confirm C2 (Local)</button>
            <button type="button" id="wbQuickBroadcastD1">Quick: Broadcast D1 (C1 &amp; C3)</button>
            <button type="button" id="wbQuickBroadcastE">Quick: Broadcast E (All 3)</button>
            <button type="button" id="wbQuickAmbig">Quick: Ambiguous 'C1 or C2'</button>
            <button type="button" id="wbClearEv">Clear evidence</button>
          </div>
        </form>
        <div id="wbEvList" class="wb-list"></div>
      </section>
    </div>
  </section>
  </main>
</div>
<style>
#structmem-review-desk {
  color-scheme: light dark;
  --canvas: light-dark(#f2f5f8,#111823); --surface: light-dark(#fff,#182231); --raised: light-dark(#f6f8fa,#202d3d);
  --ink: light-dark(#172538,#eef4fa); --muted: light-dark(#4e6074,#adbed0); --line: light-dark(#d8e1ea,#324257);
  --accent: light-dark(#145aa2,#a4d0ff); --action: light-dark(#145aa2,#a4d0ff); --on-action: light-dark(#fff,#12243b);
  --red: light-dark(#a52a3f,#ffa6b1); --green: light-dark(#166342,#83ddb1); --teal: light-dark(#12656a,#86dcd9);
  --amber: light-dark(#855409,#f4cd82); --blue: light-dark(#205b9a,#a4d0ff);
  --mono: ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, monospace;
  background: var(--canvas); color: var(--ink); min-width: 0;
  font: 14px/1.48 system-ui, -apple-system, "Segoe UI", sans-serif;
}
#structmem-review-desk *, #structmem-review-desk *::before, #structmem-review-desk *::after { box-sizing: border-box; }
#structmem-review-desk [hidden] { display: none !important; }
#structmem-review-desk h1, #structmem-review-desk h2, #structmem-review-desk h3, #structmem-review-desk p { margin: 0; }
#structmem-review-desk .top { padding: 13px clamp(14px,3vw,36px); display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; justify-content: space-between; background: var(--surface); border-bottom: 1px solid var(--line); }
#structmem-review-desk .brand { display: flex; align-items: center; gap: 10px; line-height: 1.12; }
#structmem-review-desk .brand strong { display: block; font-size: 18px; letter-spacing: -.025em; }
#structmem-review-desk .brand small { display: block; margin-top: 3px; color: var(--muted); font-size: 11px; }
#structmem-review-desk .brand-symbol { position: relative; width: 27px; height: 26px; color: var(--accent); }
#structmem-review-desk .brand-symbol::before, #structmem-review-desk .brand-symbol::after { content: ''; position: absolute; left: 7px; top: 12px; width: 16px; border-top: 2px solid currentColor; transform-origin: left; transform: rotate(-31deg); }
#structmem-review-desk .brand-symbol::after { transform: rotate(31deg); }
#structmem-review-desk .brand-symbol span { position: absolute; width: 7px; height: 7px; border-radius: 50%; background: currentColor; top: 9px; left: 2px; }
#structmem-review-desk .brand-symbol span:nth-child(2) { top: 2px; left: 19px; }
#structmem-review-desk .brand-symbol span:nth-child(3) { top: 17px; left: 19px; }
#structmem-review-desk .pack, #structmem-review-desk .chip { display: inline-flex; align-items: center; gap: 7px; border: 1px solid var(--line); background: var(--surface); border-radius: 999px; padding: 4px 9px; }
#structmem-review-desk .pack { padding: 5px 9px; color: var(--muted); font: 12px var(--mono); }
#structmem-review-desk .pack:empty, #structmem-review-desk .status:empty, #structmem-review-desk pre:empty { display: none; }
#structmem-review-desk .pack::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: var(--green); }
#structmem-review-desk .stats, #structmem-review-desk .desk { max-width: 1320px; margin-inline: auto; padding-inline: clamp(12px,3vw,36px); }
#structmem-review-desk .stats { display: flex; flex-wrap: wrap; gap: 6px; padding-block: 12px 3px; }
#structmem-review-desk .chip { color: var(--muted); font-size: 11px; }
#structmem-review-desk .chip strong { color: var(--ink); font: 600 12px var(--mono); }
#structmem-review-desk code { font-family: var(--mono); }
#structmem-review-desk .desk { display: grid; gap: 12px; padding-block: 14px 28px; }
#structmem-review-desk .intro h1 { font-size: clamp(24px,3vw,33px); letter-spacing: -.045em; line-height: 1.16; }
#structmem-review-desk .intro p { margin-top: 4px; color: var(--muted); }
#structmem-review-desk .controls, #structmem-review-desk .editor-actions, #structmem-review-desk .key { display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }
#structmem-review-desk button, #structmem-review-desk input, #structmem-review-desk select, #structmem-review-desk textarea { color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-radius: 7px; font: inherit; }
#structmem-review-desk button { padding: 7px 10px; min-height: 36px; font-size: 12px; font-weight: 650; cursor: pointer; }
#structmem-review-desk button:hover, #structmem-review-desk button[aria-pressed=true] { border-color: var(--accent); }
#structmem-review-desk button[aria-pressed=true]:not(.primary) { color: var(--accent); background: color-mix(in srgb,var(--accent) 7%,var(--surface)); }
#structmem-review-desk button.primary { background: var(--action); color: var(--on-action); border-color: var(--action); }
#structmem-review-desk button:disabled { cursor: default; opacity: .55; }
#structmem-review-desk .edit { margin-inline-start: auto; color: var(--accent); }
#structmem-review-desk :is(button, input, textarea, select, summary):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
#structmem-review-desk g[role=button]:focus { outline: none; }
#structmem-review-desk g[role=button]:focus-visible .svg-edge { stroke-width: 3.2; }
#structmem-review-desk g[role=button]:focus-visible rect.svg-node { stroke: var(--accent); stroke-width: 2.4; }
#structmem-review-desk .editor, #structmem-review-desk .tools, #structmem-review-desk .finding, #structmem-review-desk .facts article, #structmem-review-desk .graph, #structmem-review-desk .findings { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; }
#structmem-review-desk .editor, #structmem-review-desk .tools { padding: 12px; }
#structmem-review-desk label { display: block; margin-top: 8px; font-weight: 650; font-size: 12px; }
#structmem-review-desk input, #structmem-review-desk select, #structmem-review-desk textarea { width: 100%; margin: 4px 0 7px; padding: 7px; }
#structmem-review-desk textarea { vertical-align: top; resize: vertical; }
#structmem-review-desk .status, #structmem-review-desk #editorNote { color: var(--muted); font-size: 12px; }
#structmem-review-desk .error { color: var(--red); }
#structmem-review-desk #prepaymentResults { display: grid; gap: 12px; }
#structmem-review-desk .assessment {
  --state: var(--amber); padding: 13px 16px; display: flex; align-items: center; justify-content: space-between;
  gap: 12px; background: color-mix(in srgb,var(--state) 8%,var(--surface));
  border: 1px solid color-mix(in srgb,var(--state) 35%,var(--line)); border-inline-start: 4px solid var(--state); border-radius: 9px;
}
#structmem-review-desk [data-assessment=transferred] { --state: var(--red); }
#structmem-review-desk [data-assessment=retained] { --state: var(--green); }
#structmem-review-desk [data-assessment=backstopped] { --state: var(--teal); }
#structmem-review-desk [data-assessment=agency] { --state: var(--blue); }
#structmem-review-desk .verdict { color: var(--state); font-size: 11px; font-weight: 750; letter-spacing: .06em; text-transform: uppercase; }
#structmem-review-desk .assessment h2 { font-size: clamp(18px,2.45vw,24px); line-height: 1.25; margin-block: 3px; letter-spacing: -.03em; }
#structmem-review-desk .assessment p { color: var(--muted); font-size: 12px; }
#structmem-review-desk .case-source { max-width: 22ch; color: var(--muted); font-size: 11px; text-align: end; }
#structmem-review-desk .facts { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 8px; align-items: start; }
#structmem-review-desk .facts article { padding: 10px; min-width: 0; min-height: 119px; }
#structmem-review-desk .facts article.split { border-top: 2px solid var(--red); }
#structmem-review-desk .fact-caption { display: flex; flex-wrap: wrap; gap: 2px 8px; justify-content: space-between; color: var(--muted); font-size: 11px; font-weight: 650; }
#structmem-review-desk .fact-caption span { color: var(--red); }
#structmem-review-desk .fact-value { overflow-wrap: anywhere; padding-block: 5px; font-size: 14px; font-weight: 700; }
#structmem-review-desk blockquote { margin: 3px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; border-inline-start: 2px solid var(--line); border-radius: 4px; background: var(--raised); color: var(--muted); padding: 6px 8px; font-size: 11px; }
#structmem-review-desk .facts details { margin-top: 4px; font-size: 11px; color: var(--muted); }
#structmem-review-desk .facts details[open] + blockquote { display: none; }
#structmem-review-desk summary { cursor: pointer; }
#structmem-review-desk .graph { min-width: 0; overflow: hidden; }
#structmem-review-desk .section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 7px; padding: 10px 12px 0; }
#structmem-review-desk h2 { font-size: 15px; line-height: 1.32; letter-spacing: -.015em; }
#structmem-review-desk .section-head p { color: var(--muted); font-size: 11px; }
#structmem-review-desk .key { color: var(--muted); font-size: 11px; gap: 10px; }
#structmem-review-desk .key span { display: inline-flex; gap: 5px; align-items: center; }
#structmem-review-desk .key i { width: 15px; border-top: 2px solid var(--accent); }
#structmem-review-desk .key span:nth-child(2) i { border-top: 2px dashed var(--amber); }
#structmem-review-desk .key span:nth-child(3) i { border-top-color: var(--red); }
#structmem-review-desk #graphFrame { margin: 3px 9px 8px; }
#structmem-review-desk .review-node-panel { margin:0 12px 12px; border:1px solid var(--line); border-radius:8px; overflow:hidden; }
#structmem-review-desk .review-node-top { display:flex; align-items:center; gap:8px; padding:8px 11px; background:var(--raised); color:var(--muted); font-size:11px; }
#structmem-review-desk .review-node-top code { color:var(--accent); }
#structmem-review-desk .review-node-top button { margin-inline-start:auto; }
#structmem-review-desk .review-node-body { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr)); align-items:start; gap:10px; padding:11px; }
#structmem-review-desk .review-node-body p, #structmem-review-desk .review-node-body ul { margin:4px 0 0; color:var(--muted); font-size:12px; }
#structmem-review-desk .review-node-body ul { padding-inline-start:17px; }
#structmem-review-desk .map-node-button[aria-pressed=true] rect { stroke:var(--accent); stroke-width:2; fill:color-mix(in srgb,var(--accent) 11%,var(--raised)); }
#structmem-review-desk #reviewGraph { display: block; width: 100%; }
#structmem-review-desk .edge-review { color: var(--accent); }
#structmem-review-desk .edge-confuse { color: var(--amber); }
#structmem-review-desk .edge-evolve { color: var(--red); }
#structmem-review-desk .svg-edge { fill: none; stroke: currentColor; stroke-width: 1.7; }
#structmem-review-desk .edge-confuse .svg-edge { stroke-dasharray: 5 4; }
#structmem-review-desk .edge-hit { fill: none; stroke: transparent; stroke-width: 18; }
#structmem-review-desk .edge-label { fill: currentColor; font: 600 11px var(--mono); }
#structmem-review-desk .edge-label-bg { fill: var(--surface); }
#structmem-review-desk g[role=button] { cursor: pointer; }
#structmem-review-desk g[role=button]:is(:hover,[aria-pressed=true]) .svg-edge { stroke-width: 2.8; }
#structmem-review-desk .svg-node { fill: var(--raised); stroke: var(--line); }
#structmem-review-desk .svg-node.core { stroke: var(--accent); }
#structmem-review-desk .node-id { fill: var(--ink); font: 700 13px var(--mono); }
#structmem-review-desk .node-caption { fill: var(--muted); font-size: 10px; }
#structmem-review-desk .edge-evidence { display: grid; gap: 2px; padding: 9px 12px; background: var(--raised); border-top: 1px solid var(--line); font-size: 12px; }
#structmem-review-desk .edge-evidence strong { color: var(--ink); overflow-wrap: anywhere; }
#structmem-review-desk .edge-evidence p { color: var(--muted); }
#structmem-review-desk .graph-foot { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; gap: 10px; background: var(--raised); border-top: 1px solid var(--line); padding-right: 9px; }
#structmem-review-desk .graph-foot .edge-evidence { border: 0; }
#structmem-review-desk .overview-launch { display: flex; align-items: center; gap: 8px; text-align: start; min-width: 160px; color: var(--accent); }
#structmem-review-desk .overview-launch span { display: grid; }
#structmem-review-desk .overview-launch small { color: var(--muted); font-weight: 400; font-size: 11px; }
#structmem-review-desk .explorer-nav, #structmem-review-desk .explorer-intro { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px 14px; }
#structmem-review-desk .explorer-nav span, #structmem-review-desk .explorer-intro p, #structmem-review-desk #mapStatus { font-size: 12px; color: var(--muted); }
#structmem-review-desk .explorer-intro h1 { font-size: clamp(23px,3vw,34px); line-height: 1.14; letter-spacing: -.04em; }
#structmem-review-desk .path-picker { width: min(100%,375px); margin: 0; color: var(--muted); }
#structmem-review-desk .path-picker select { margin-bottom: 0; }
#structmem-review-desk .explorer-layout { display: grid; grid-template-columns: minmax(0,1fr) minmax(218px, .47fr); align-items: start; gap: 12px; }
#structmem-review-desk .graph-map, #structmem-review-desk .node-inspector { min-width: 0; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); overflow: hidden; }
#structmem-review-desk .graph-map { padding: 10px 10px 8px; }
#structmem-review-desk .map-legend { color: var(--muted); display: flex; flex-wrap: wrap; align-items: center; gap: 5px 12px; font-size: 11px; }
#structmem-review-desk .map-legend span { display: inline-flex; align-items: center; gap: 4px; }
#structmem-review-desk .map-legend i { width: 15px; border-top: 2px solid var(--red); }
#structmem-review-desk .map-legend .legend-dashed { border-color: var(--amber); border-top-style: dashed; }
#structmem-review-desk .map-legend .legend-muted { border-color: var(--line); }
#structmem-review-desk #mechanismMap {
  display: block; width: 100%; background: radial-gradient(circle,var(--line) .6px,transparent .9px) 0 0/14px 14px;
  border-radius: 7px; margin-top: 7px;
}
#structmem-review-desk .network-base { color: var(--muted); opacity: .32; }
#structmem-review-desk .network-warn { color: var(--red); }
#structmem-review-desk .network-diff { color: var(--amber); }
#structmem-review-desk .network-line { fill: none; stroke: currentColor; stroke-width: 1.1; }
#structmem-review-desk .network-diff .network-line { stroke-dasharray: 5 4; }
#structmem-review-desk .network-warn .network-line, #structmem-review-desk .network-diff .network-line { stroke-width: 2.5; }
#structmem-review-desk .network-node circle { fill: var(--raised); stroke: var(--line); stroke-width: 1.1; }
#structmem-review-desk .network-node.is-in-case circle { stroke: var(--accent); fill: color-mix(in srgb,var(--accent) 9%,var(--surface)); }
#structmem-review-desk .network-node.is-current circle { stroke: var(--accent); stroke-width: 3; }
#structmem-review-desk .network-node:hover circle { stroke: var(--accent); }
#structmem-review-desk .network-node text { fill: var(--ink); text-anchor: middle; dominant-baseline: central; font: 650 11px var(--mono); pointer-events: none; }
#structmem-review-desk .map-node-button:hover rect { stroke: var(--accent); }
#structmem-review-desk #mapStatus { margin: 7px 0 0; }
#structmem-review-desk .inspector-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; background: var(--raised); padding: 10px 12px; border-bottom: 1px solid var(--line); }
#structmem-review-desk .inspector-top span, #structmem-review-desk #inspectorRole { color: var(--muted); font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .07em; }
#structmem-review-desk .inspector-top code { padding: 4px 7px; color: var(--accent); background: var(--surface); border: 1px solid var(--line); border-radius: 4px; font-weight: 750; }
#structmem-review-desk .inspector-main, #structmem-review-desk .inspector-links { padding: 12px; }
#structmem-review-desk #inspectorTitle { font-size: clamp(17px,2vw,22px); margin: 3px 0 6px; }
#structmem-review-desk .inspector-main > p:not(#inspectorRole), #structmem-review-desk .inspector-main li { color: var(--muted); font-size: 12px; }
#structmem-review-desk .inspector-main section { margin-top: 11px; }
#structmem-review-desk .inspector-main h3, #structmem-review-desk .inspector-links h3 { margin-bottom: 5px; font-size: 12px; }
#structmem-review-desk #inspectorContext { border-left: 2px solid var(--accent); background: var(--raised); padding: 7px 8px; }
#structmem-review-desk #inspectorContext p { color: var(--muted); font-size: 11px; }
#structmem-review-desk #inspectorContextEvidence:not(:empty) { margin-top: 5px; }
#structmem-review-desk .inspector-main ul { margin: 0; padding-inline-start: 17px; }
#structmem-review-desk .inspector-main li + li { margin-top: 4px; }
#structmem-review-desk .inspector-links { border-top: 1px solid var(--line); }
#structmem-review-desk #inspectorNeighbors { display: flex; flex-wrap: wrap; gap: 5px; }
#structmem-review-desk #inspectorNeighbors button { min-height: 30px; font: 650 11px var(--mono); padding: 4px 7px; }
#structmem-review-desk .followup, #structmem-review-desk .tool-grid { display: grid; grid-template-columns: minmax(0,1.2fr) minmax(0,1fr); gap: 10px; }
#structmem-review-desk .findings { padding: 12px; }
#structmem-review-desk #comparisonRows { display: grid; gap: 8px; margin-top: 8px; }
#structmem-review-desk .finding { padding: 8px; }
#structmem-review-desk .finding.memory { background: color-mix(in srgb,var(--accent) 6%,var(--surface)); }
#structmem-review-desk .finding h3 { font-size: 12px; }
#structmem-review-desk .finding p, #structmem-review-desk .finding small { color: var(--muted); overflow-wrap: anywhere; font-size: 11px; }
#structmem-review-desk .checklist ol { display: grid; gap: 9px; margin: 8px 0 0; padding-inline-start: 21px; font-size: 12px; }
#structmem-review-desk .checklist li::marker { color: var(--accent); font-family: var(--mono); font-weight: 700; }
#structmem-review-desk .checklist .path-check { padding: 7px 9px; border-left: 2px solid var(--red); background: var(--raised); border-radius: 4px; }
#structmem-review-desk .path-check header { display: flex; flex-wrap: wrap; align-items: baseline; gap: 7px; margin-bottom: 4px; }
#structmem-review-desk .path-check code { color: var(--accent); }
#structmem-review-desk .path-check small { color: var(--muted); }
#structmem-review-desk .criterion-rows { margin: 8px 0; padding-left: 24px; }
#structmem-review-desk .criterion-rows li { padding-block: 5px; }
#structmem-review-desk .criterion-rows small { display: block; color: var(--muted); }
#structmem-review-desk #prunedPaths { margin-top: 12px; }
#structmem-review-desk .decision-criteria { margin: 6px 0 0; font-size: 11px; }
#structmem-review-desk .decision-criteria dt { font-weight: 700; margin-top: 4px; }
#structmem-review-desk .decision-criteria dd { margin: 1px 0 0; color: var(--muted); }
#structmem-review-desk .tool-grid { margin-top: 12px; }
#structmem-review-desk .tool-grid code { color: var(--muted); font-size: 11px; }
#structmem-review-desk .tool-grid form > details { margin-block: 6px; }
#structmem-review-desk #evidenceConflicts article { margin-block: 8px; padding: 8px; border-left: 2px solid var(--amber); background: var(--raised); border-radius: 4px; }
#structmem-review-desk .conflict-columns { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; margin-block: 6px; }
#structmem-review-desk .conflict-columns section { padding: 7px; border: 1px solid var(--line); border-radius: 4px; min-width: 0; }
#structmem-review-desk .conflict-columns blockquote { margin: 4px 0 0; overflow-wrap: anywhere; white-space: pre-wrap; }
@media(max-width:460px) {
  #structmem-review-desk .conflict-columns { grid-template-columns: 1fr; }
}
#structmem-review-desk pre { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--raised); padding: 8px; border-radius: 6px; }
@media(max-width:700px) {
  #structmem-review-desk .facts { grid-template-columns: repeat(2,minmax(0,1fr)); }
  #structmem-review-desk .edit { margin-inline-start: 0; }
  #structmem-review-desk .explorer-layout { grid-template-columns: 1fr; }
}
@media(max-width:540px) {
  #structmem-review-desk .assessment { align-items: start; flex-direction: column; gap: 5px; }
  #structmem-review-desk .case-source { max-width: none; text-align: start; }
  #structmem-review-desk .followup, #structmem-review-desk .tool-grid { grid-template-columns: 1fr; }
  #structmem-review-desk .graph-foot { grid-template-columns: 1fr; gap: 0; padding: 0 9px 9px; }
  #structmem-review-desk .graph-foot .edge-evidence { padding-inline: 3px; }
  #structmem-review-desk .overview-launch { justify-self: end; }
}
#structmem-review-desk .pack-controls, #structmem-review-desk .graph-actions, #structmem-review-desk .graph-pickers {
  display:flex; align-items:center; flex-wrap:wrap; gap:6px 10px;
}
#structmem-review-desk .pack-controls { min-width:0; max-width:100%; }
#structmem-review-desk .pack-controls label { display:flex; align-items:center; gap:7px; margin:0; min-width:0; max-width:100%; }
#structmem-review-desk .pack-controls select { width:auto; min-width:0; max-width:min(52vw,360px); margin:0; }
#structmem-review-desk #packStatus { max-width:1320px; margin:auto; padding:6px clamp(12px,3vw,36px); color:var(--muted); }
#structmem-review-desk #packStatus:empty { display:none; }
#structmem-review-desk #contractWorkflow { display:grid; gap:12px; }
#structmem-review-desk .graph-pickers { flex:0 1 580px; }
#structmem-review-desk .graph-pickers label { flex:1 1 200px; min-width:0; }
#structmem-review-desk #showNodePaths { margin-top:8px; }
#structmem-review-desk #inspectorCardRows { display:grid; gap:6px; }
#structmem-review-desk .memory-card { background:var(--raised); border:1px solid var(--line); border-radius:6px; padding:7px; }
#structmem-review-desk .memory-card summary { font-weight:650; font-size:12px; }
#structmem-review-desk .memory-card p, #structmem-review-desk .memory-card small { color:var(--muted); font-size:11px; overflow-wrap:anywhere; }
#structmem-review-desk .memory-card p { margin-top:4px; }
#structmem-review-desk .sphere-turns { display:flex; gap:5px; margin-top:7px; }
#structmem-review-desk #sphereCanvas { display:block; width:100%; height:clamp(320px,45vw,475px); touch-action:none; cursor:grab; }
#structmem-review-desk #sphereCanvas:active { cursor:grabbing; }
#structmem-review-desk #sphereDomains { display:flex; flex-wrap:wrap; gap:5px; margin-bottom:9px; }
#structmem-review-desk #sphereDomains button { display:inline-flex; align-items:center; gap:6px; font-size:11px; padding:5px 8px; }
#structmem-review-desk #sphereDomains i { width:7px; height:7px; border-radius:100%; background:var(--domain-color); flex:none; }
#structmem-review-desk .wb-head { display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; align-items:flex-end; }
#structmem-review-desk .wb-head h1 { font-size:clamp(20px,2.4vw,27px); letter-spacing:-.035em; }
#structmem-review-desk .wb-head p, #structmem-review-desk .wb-hint { color:var(--muted); font-size:12px; margin-top:4px; }
#structmem-review-desk .wb-io, #structmem-review-desk .wb-presets, #structmem-review-desk .wb-actions, #structmem-review-desk .wb-summary { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
#structmem-review-desk .wb-presets { font-size:12px; color:var(--muted); }
#structmem-review-desk .wb-pack-pill { font:12px var(--mono); color:var(--muted); border:1px solid var(--line); border-radius:999px; padding:4px 10px; background:var(--surface); }
#structmem-review-desk .wb-grid { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.25fr); gap:12px; align-items:start; }
@media (max-width: 960px) { #structmem-review-desk .wb-grid { grid-template-columns:1fr; } }
#structmem-review-desk .wb-panel { background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:12px; display:grid; gap:10px; min-width:0; }
#structmem-review-desk .wb-panel h2 { font-size:15px; }
#structmem-review-desk .wb-panel h3 { font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; margin-top:4px; }
#structmem-review-desk #wbCanvasWrap { border:1px solid var(--line); border-radius:8px; background:var(--raised); overflow:hidden; }
#structmem-review-desk #wbFlowSvg { display:block; width:100%; height:295px; }
#structmem-review-desk .wb-alert { padding:8px 10px; border-radius:7px; border:1px solid color-mix(in srgb,var(--red) 45%,var(--line)); background:color-mix(in srgb,var(--red) 10%,var(--surface)); color:var(--red); font-size:12px; font-weight:600; }
#structmem-review-desk .wb-list { display:grid; gap:6px; max-height:220px; overflow:auto; }
#structmem-review-desk .wb-item { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px; padding:6px 8px; border:1px solid var(--line); border-radius:7px; background:var(--raised); font-size:12px; }
#structmem-review-desk .wb-item.is-off { opacity:.52; border-style:dashed; }
#structmem-review-desk .wb-item small { color:var(--muted); display:block; width:100%; font-size:11px; }
#structmem-review-desk .wb-forms { display:grid; gap:10px; border-top:1px solid var(--line); padding-top:8px; }
#structmem-review-desk #wbBounds { min-width:0; font-size:13px; }
#structmem-review-desk #wbBounds summary { font-weight:650; }
#structmem-review-desk #wbBoundsComplete { width:auto; vertical-align:middle; }
#structmem-review-desk #wbBoundsResult { margin-top:6px; white-space:pre-line; overflow-wrap:anywhere; }
#structmem-review-desk .wb-row { display:grid; grid-template-columns:repeat(auto-fit,minmax(115px,1fr)); gap:6px; }
#structmem-review-desk .wb-table-wrap { overflow:auto; border:1px solid var(--line); border-radius:8px; }
#structmem-review-desk .wb-table { width:100%; border-collapse:collapse; font-size:12px; }
#structmem-review-desk .wb-table th, #structmem-review-desk .wb-table td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
#structmem-review-desk .wb-table th { background:var(--raised); font-size:11px; color:var(--muted); }
#structmem-review-desk .wb-pill { display:inline-block; padding:2px 7px; border-radius:999px; font:700 10px var(--mono); letter-spacing:.03em; }
#structmem-review-desk .wb-pill.s-OPEN { background:color-mix(in srgb,var(--amber) 18%,var(--surface)); color:var(--amber); }
#structmem-review-desk .wb-pill.s-REFUTED { background:color-mix(in srgb,var(--green) 18%,var(--surface)); color:var(--green); }
#structmem-review-desk .wb-pill.s-CONFIRMED, #structmem-review-desk .wb-pill.s-CYCLE_ALERT { background:color-mix(in srgb,var(--red) 18%,var(--surface)); color:var(--red); }
#structmem-review-desk .wb-pill.s-CONFLICT, #structmem-review-desk .wb-pill.s-SCOPE_AMBIGUOUS { background:color-mix(in srgb,#9b6bff 22%,var(--surface)); color:#8b5cf6; }
#structmem-review-desk .inspector-ortho { border:1px solid color-mix(in srgb,var(--accent) 40%,var(--line)); background:color-mix(in srgb,var(--accent) 6%,var(--surface)); border-radius:8px; padding:8px; display:grid; gap:6px; }
#structmem-review-desk #inspectorOrthoRows { display:grid; gap:4px; font-size:11px; }
#structmem-review-desk .assessment-side { display:grid; gap:6px; justify-items:end; }
#structmem-review-desk .streams-panel { background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:12px; display:grid; gap:10px; }
#structmem-review-desk .streams-head { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:6px; }
#structmem-review-desk .streams-head h2 { font-size:15px; }
#structmem-review-desk .streams-head small { color:var(--muted); font-size:11px; }
#structmem-review-desk .stream-warnings { display:grid; gap:6px; }
#structmem-review-desk .stream-warn { padding:8px 10px; border-radius:8px; border:1px solid color-mix(in srgb,var(--red) 40%,var(--line)); background:color-mix(in srgb,var(--red) 8%,var(--surface)); font-size:12px; }
#structmem-review-desk .stream-warn strong { color:var(--red); }
#structmem-review-desk .stream-cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:8px; }
#structmem-review-desk .stream-card { border:1px solid var(--line); border-radius:8px; padding:9px 10px; background:var(--raised); display:grid; gap:4px; font-size:12px; }
#structmem-review-desk .stream-card-top { display:flex; justify-content:space-between; align-items:center; gap:6px; }
#structmem-review-desk .wb-bcast { display:inline-block; margin-top:3px; padding:1px 6px; border-radius:999px; font:650 10px var(--mono); background:color-mix(in srgb,var(--accent) 16%,var(--surface)); color:var(--accent); }
#structmem-review-desk .wb-compat { padding:8px 11px; border-radius:8px; border:1px solid var(--line); background:var(--surface); font-size:12px; display:grid; gap:4px; }
#structmem-review-desk .wb-compat.c-L3_EXACT { border-color:color-mix(in srgb,var(--green) 45%,var(--line)); background:color-mix(in srgb,var(--green) 7%,var(--surface)); }
#structmem-review-desk .wb-compat.c-L2_PARTIAL_FALLBACK { border-color:color-mix(in srgb,var(--amber) 50%,var(--line)); background:color-mix(in srgb,var(--amber) 9%,var(--surface)); }
#structmem-review-desk .wb-compat.c-L1_TOPOLOGY_ONLY { border-color:color-mix(in srgb,var(--blue) 50%,var(--line)); background:color-mix(in srgb,var(--blue) 8%,var(--surface)); }
@media(pointer:coarse) { #structmem-review-desk button { min-height: 44px; } }
</style>
<script>
(() => {
  'use strict';
  const root = document.getElementById('structmem-review-desk');
  let api;
  function makeTransport(pack) {
    async function request(path,body) {
      const headers={};
      if (pack) headers['X-StructMem-Pack']=pack;
      if (body!==undefined) headers['Content-Type']='application/json';
      if (path==='/graph/open-file') headers['X-StructMem-Local-UI']='1';
      const response=await fetch(path,{cache:'no-store',headers,
        method:body===undefined?'GET':'POST', body:body===undefined?undefined:JSON.stringify(body)});
      const json=response.headers.get('content-type')?.includes('application/json');
      const result=await (json?response.json():response.text());
      if (!response.ok && path!=='/add') throw new Error(result.error || 'Request failed.');
      return result;
    }
    return {
      packs:()=>request('/graph/packs'),
      openFile:()=>request('/graph/open-file',{}),
      context:()=>Promise.all([request('/health'),request('/graph/stats')]),
      graph:()=>request('/graph/overview'),
      memories:()=>request('/memories'),
      sample:key=>request('/review_prepayment/example'+(key==='split'?'':'?case='+encodeURIComponent(key))),
      review:(text,evidence)=>request('/review_prepayment',{text,condition_evidence:evidence}),
      wbState:()=>request('/workbench/state'),
      wbPost:(path,body)=>request(path,body),
      wbExportUrl:kind=>'/workbench/export/'+kind,
      wbPackHeader:()=>pack ? {'X-StructMem-Pack':pack} : {},
      async wbUploadRl(file, forceAxis = '') {
        const headers={'Content-Type':'application/octet-stream','X-Filename':file.name};
        if (pack) headers['X-StructMem-Pack']=pack;
        if (forceAxis) headers['X-Force-Axis']=forceAxis;
        const buf=await file.arrayBuffer();
        const res=await fetch('/workbench/import_rl',{method:'POST',cache:'no-store',headers,body:buf});
        const out=await res.json();
        if (!res.ok) throw new Error(out.error || 'Import failed.');
        return out;
      },
      post:request
    };
  }
  const byId = id => root.querySelector('#' + id);
  const create = (tag, value, className) => {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    if (className) node.className = className;
    return node;
  };
  const sourceLabels = {
    split: 'Synthetic split-liability sample',
    partial: 'Synthetic partial contract',
    safe: 'SEC supply agreement · section 7.6',
    azul: 'SEC aircraft maintenance · Exhibit 13 & §13.5 (Azul/ATR)',
    guarantee: 'Fujian public procurement · clause excerpt',
    custom: 'User-provided contract text'
  };
  const stateLabels = {transferred:'Entity Split',retained:'Liability Retained',backstopped:'Backstop Stated',agency:'Third-party Collection',insufficient:'Evidence Missing'};
  const statusLabels = {covered:'Coverage stated',none:'No backstop stated',missing:'Unverified',unclear:'Needs clarification'};
  const criterionStates = {unverified_check_needed:'Evidence needed',reviewer_confirmed:'Reviewer confirmed',
    reviewer_refuted:'Ruled out',reviewer_conflict:'Conflicting evidence'};
  const fieldLabels = {payment:'Payee',delivery:'Delivery',refund:'Refund',backstop:'Backstop'};
  const statLabels = {mechanisms:'Mechanisms',confusable_edges:'CONFUSABLE_WITH',evolves_edges:'EVOLVES_TO',personal_memories:'Memories',verification_cache:'VerifyCache'};
  const buttons = [...root.querySelectorAll('[data-case]')];
  let graphData, selected, lastWidth = 0, lastReviewResult = null;
  let network, reviewPaths = [], activePath = 'all', activeNode, lastLauncher;
  let reviewNode = null, centeredNode = null;
  const contractText = byId('prepaymentText');

  function renderStatus(health, stats) {
    const pack = health.mechanism_pack;
    byId('pack').textContent = pack ? pack.id + ' @ ' + pack.version : '';
    byId('stats').replaceChildren(...Object.entries(statLabels).flatMap(([key, label]) => {
      if (typeof stats[key] !== 'number') return [];
      const chip = create('span', '', 'chip');
      chip.append(create(key.endsWith('_edges') ? 'code' : 'span', label), create('strong', String(stats[key])));
      return [chip];
    }));
  }

  function renderFacts(review) {
    const split = review.assessment === 'transferred';
    byId('facts').replaceChildren(...Object.entries(fieldLabels).map(([key, label]) => {
      const fact = review.facts[key];
      const splitField = split && (key === 'payment' || key === 'refund');
      const card = create('article', '', splitField ? 'split' : '');
      const heading = create('h3', label, 'fact-caption');
      if (splitField) heading.append(create('span', 'Entity Split'));
      const conflicts = fact.conflicting_quotes || [];
      const value = conflicts.length ? 'Conflicting clauses' :
        key === 'backstop' ? statusLabels[fact.state] || fact.value : fact.value;
      card.append(heading, create('p', value || 'Unverified', 'fact-value'));
      if (conflicts.length) {
        card.append(...conflicts.map(quote => create('blockquote',quote)));
      } else if (fact.quote) {
        const quote = create('blockquote', fact.quote);
        if (fact.quote.length <= 138) card.append(quote);
        else {
          const disclosure = create('details');
          disclosure.append(create('summary', 'Read original clause'), quote);
          const preview = create('blockquote', fact.quote.slice(0,112)+'…');
          preview.setAttribute('aria-hidden','true');
          card.append(disclosure, preview);
        }
      }
      return card;
    }));
  }

  function svgItem(tag, attrs, value) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [name, val] of Object.entries(attrs)) node.setAttribute(name, String(val));
    if (value) node.textContent = value;
    return node;
  }

  function pathsFor(review) {
    const main = {key:'main', from:review.match.id, label:review.match.edge, to:review.match.mechanism, detail:review.match.check, type:'review'};
    const distinctions = review.confusable_paths.map((item, i) => {
      const [from, label, to] = item.path;
      const check = (review.evidence_checks || []).find(row => row.path.join('|')===item.path.join('|'));
      return {...check,key:'distinction-'+i, from, label, to, detail:item.separator_question, type:'confuse',
        evidence:check?.evidence_check, confirm_if:check?.confirm_if, prune_if:check?.prune_if};
    });
    const warnings = review.evolution_paths.map((item, i) => {
      const [from, label, to] = item.path;
      return {...item,key:'warning-'+i, from, label, to, detail:item.trigger, evidence:item.evidence_check, type:'evolve',
        confirm_if:item.confirm_if, prune_if:item.prune_if, priority:item.priority,
        next:item.next_checks.map((next, j) => {
          const [source, edge, target] = next.path.slice(-3);
          return {...next,key:'warning-'+i+'-'+j, from:source, label:edge, to:target, detail:next.trigger,
            evidence:next.required_artifact || next.evidence_note, type:'evolve', confirm_if:next.confirm_if, prune_if:next.prune_if};
        })};
    });
    return {main, distinctions, warnings};
  }

  function decisionCriteria(check) {
    if (check.criterion_checks?.length) {
      const steps = create('ol','','criterion-rows');
      for (const item of check.criterion_checks) {
        const criterion = create('li');
        criterion.append(create('strong',item.label),
          create('small',criterionStates[item.status]+' · '+item.id),
          create('p',item.required_artifact),decisionCriteria(item));
        for (const observation of item.observations)
          criterion.append(create('small',observation.status==='confirmed'?'Supporting quote':'Opposing quote'),
            create('blockquote',observation.quote));
        steps.append(criterion);
      }
      return steps;
    }
    const conditions = create('dl','','decision-criteria');
    conditions.append(create('dt','Confirm if'),create('dd',check.confirm_if),
      create('dt','Prune if'),create('dd',check.prune_if));
    return conditions;
  }

  function reviewQuotes(check) {
    if (check.criterion_checks?.length) return [];
    if (check.trigger_status==='reviewer_conflict')
      return Object.entries(check.conflict_quotes || {}).flatMap(([status, quotes]) =>
        [create('small',status==='confirmed'?'Supporting quotes':'Opposing quotes'),
          ...quotes.map(quote=>create('blockquote',quote))]);
    return (check.source_quotes || []).map(quote=>create('blockquote',quote));
  }

  function selectEdge(edge, syncPath = true) {
    selected = edge.key;
    byId('reviewGraph').querySelectorAll('[data-edge]').forEach(mark => mark.setAttribute('aria-pressed', String(mark.dataset.edge === selected)));
    const parts = [create('strong', [edge.from,edge.label,edge.to].join(' → '))];
    if (edge.detail !== edge.confirm_if) parts.push(create('p',edge.detail));
    if (edge.evidence) parts.push(create('p', edge.evidence));
    if (edge.trigger_status) parts.push(create('small',criterionStates[edge.trigger_status]));
    if (edge.acceptance_reason) parts.push(create('p',edge.acceptance_reason));
    if (edge.confirm_if && edge.prune_if) parts.push(decisionCriteria(edge));
    if (edge.clue_quotes?.length)
      parts.push(create('small','Clauses behind this request'),...edge.clue_quotes.map(quote=>create('blockquote',quote)));
    parts.push(...reviewQuotes(edge));
    byId('edgeEvidence').replaceChildren(...parts);
    if (syncPath) {
      const path = reviewPaths.find(option => option.key !== 'all' && option.edges.includes(edge));
      if (path) activePath = path.key;
      refreshOverview();
    }
  }

  function renderGraph(force) {
    if (!graphData) return;
    const width = Math.floor(byId('graphFrame').clientWidth);
    if (width < 200 || (!force && lastWidth === width)) return;
    lastWidth = width;
    const {main, distinctions, warnings} = graphData;
    const svg = byId('reviewGraph');
    const defs = svgItem('defs', {});
    for (const kind of ['review','confuse','evolve']) {
      const marker = svgItem('marker',{id:'structmem-arrow-'+kind,viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:6,markerHeight:6,orient:'auto',class:'edge-'+kind});
      marker.append(svgItem('path',{d:'M0 0 8 4 0 8Z',fill:'currentColor'}));
      defs.append(marker);
    }
    svg.replaceChildren(defs);
    const links = svgItem('g', {});
    const nodes = svgItem('g', {'pointer-events':'none'});
    svg.append(links,nodes);
    function drawNode(id, x, y, w, caption, core) {
      const h = caption ? 42 : 29;
      const group = svgItem('g',{});
      if (network?.nodes.has(id)) {
        group.setAttribute('class','map-node-button');
        group.setAttribute('pointer-events','auto');
        group.setAttribute('data-review-node',id);
        group.setAttribute('aria-pressed',String(reviewNode===id));
        activate(group,'Inspect '+id, () => selectReviewNode(id));
      }
      group.append(svgItem('rect',{x,y:y-h/2,width:w,height:h,rx:6,class:core?'svg-node core':'svg-node'}));
      group.append(svgItem('text',{x:x+w/2,y:y+(caption?0:4.5),'text-anchor':'middle',class:'node-id'},id));
      if (caption) group.append(svgItem('text',{x:x+w/2,y:y+14,'text-anchor':'middle',class:'node-caption'},caption));
      nodes.append(group);
    }
    function drawLink(edge, x, y, toX, toY, labelY) {
      const group = svgItem('g',{class:'edge-'+edge.type,'data-edge':edge.key});
      const interactive = edge.type !== 'review';
      if (interactive) {
        group.setAttribute('role','button');
        group.setAttribute('tabindex','0');
        group.setAttribute('aria-label',[edge.from,edge.label,edge.to].join(' '));
        group.setAttribute('aria-pressed',String(edge.key===selected));
        group.addEventListener('click', () => selectEdge(edge));
        group.addEventListener('keydown', event => {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectEdge(edge); }
        });
      }
      const span = toX-x;
      const elbow = x + span*.16;
      const d = y === toY ? 'M'+x+' '+y+' H'+(toX-3) :
        'M'+x+' '+y+' H'+elbow+' L'+(elbow+17)+' '+toY+' H'+(toX-3);
      const textX = x + span*(y === toY ? .5 : .57);
      const labelW = edge.label.length*6.65+11;
      group.append(svgItem('path',{d,class:'svg-edge','marker-end':'url(#structmem-arrow-'+edge.type+')'}));
      if (interactive) group.append(svgItem('path',{d,class:'edge-hit'}));
      group.append(svgItem('rect',{x:textX-labelW/2,y:labelY-12,width:labelW,height:15,rx:3,class:'edge-label-bg'}));
      group.append(svgItem('text',{x:textX,y:labelY,'text-anchor':'middle',class:'edge-label'},edge.label));
      links.append(group);
    }
    let height;
    if (width < 760) {
      const allEdges = [main,...distinctions,...warnings.flatMap(edge => [edge,...edge.next])];
      const side = width < 350 ? 12 : 18;
      const nodeWidth = width < 350 ? 96 : 112;
      allEdges.forEach((edge, i) => {
        const y = 40+i*63;
        drawNode(edge.from, side, y, nodeWidth, i===0?'Contract assessment':'',i>0 && edge.from===main.to);
        drawNode(edge.to, width-side-nodeWidth, y, nodeWidth, i===0?'Core mechanism':'',i===0);
        drawLink(edge,side+nodeWidth,y,width-side-nodeWidth,y,y-25);
      });
      height = allEdges.length*63+10;
    } else {
      const top = 28, gap = 46;
      const coreY = top+Math.max(1,distinctions.length)*gap;
      const firstX = Math.round(width*.65), secondX = width-89;
      const coreX = Math.max(270,Math.round(width*.29)), coreW = 99;
      const assessmentX = 8, assessmentW = 132, neighborW = 66;
      drawNode(main.from,assessmentX,coreY,assessmentW,'Contract assessment',false);
      drawNode(main.to,coreX,coreY,coreW,'Core mechanism',true);
      drawLink(main,assessmentX+assessmentW,coreY,coreX,coreY,coreY-6);
      distinctions.forEach((edge, i) => {
        const y = top+i*gap;
        drawNode(edge.to,firstX,y,neighborW,'',false);
        drawLink(edge,coreX+coreW,coreY,firstX,y,y-6);
      });
      let y = coreY+gap;
      for (const edge of warnings) {
        drawNode(edge.to,firstX,y,neighborW,'',false);
        drawLink(edge,coreX+coreW,coreY,firstX,y,y-6);
        edge.next.forEach((next,i) => {
          const targetY = y+i*gap;
          drawNode(next.to,secondX,targetY,72,'',false);
          drawLink(next,firstX+neighborW,y,secondX,targetY,targetY-6);
        });
        y += Math.max(1, edge.next.length)*gap;
      }
      height = warnings.length ? y-8 : coreY+30;
    }
    svg.setAttribute('viewBox','0 0 '+width+' '+height);
    svg.style.height = height + 'px';
  }

  function activate(mark, label, action) {
    mark.setAttribute('role','button');
    mark.setAttribute('tabindex','0');
    mark.setAttribute('aria-label',label);
    mark.addEventListener('click', action);
    mark.addEventListener('keydown', event => {
      if (event.key !== ' ' && event.key !== 'Enter') return;
      event.preventDefault();
      action();
    });
  }

  const relationKey = edge => JSON.stringify([edge.from,edge.label,edge.to]);

  function makeReviewPaths(data) {
    const path = (edges, kind) => ({
      key:edges.at(-1).key, edges,
      label:[edges[0].from,...edges.map(edge => edge.to)].join(' → ')+' · '+kind
    });
    const paths = [
      ...data.warnings.flatMap(edge => edge.next.length
        ? edge.next.map(next => path([edge,next],'Evolution'))
        : [path([edge],'Evolution')]),
      ...data.distinctions.map(edge => path([edge],'Distinction'))
    ];
    return [{key:'all',edges:paths.flatMap(item => item.edges),label:'All current review paths'},...paths];
  }

  function overviewPositions(width, height, radius) {
    const positions = new Map();
    const visible = availableMapNodes();
    if(centeredNode) {
      positions.set(centeredNode,[width/2,height/2]);
      const around=visible.filter(id=>id!==centeredNode);
      around.forEach((id,i)=>{
        const angle=-Math.PI/2+i*2*Math.PI/around.length;
        positions.set(id,[width/2+Math.cos(angle)*(width/2-radius-13),
          height/2+Math.sin(angle)*(height/2-radius-13)]);
      });
      return positions;
    }
    const core = graphData.main.to;
    const outgoing = network.edges.filter(edge => edge.label === 'EVOLVES_TO');
    const candidates = outgoing.filter(edge => edge.from === core);
    const pivot = candidates.find(edge => outgoing.some(next => next.from === edge.to && next.to !== core))?.to;
    const end = outgoing.find(edge => edge.from === pivot && edge.to !== core)?.to;
    const gap = radius + 5;
    if(visible.length===1) return new Map([[visible[0],[width/2,height/2]]]);
    if (network.nodes.has(core)) positions.set(core,[width*.29,height*.55]);
    if (pivot && pivot !== core) positions.set(pivot,[width*.53,height*.50]);
    if (end && !positions.has(end)) positions.set(end,[width*.77,height*.52]);
    const ring = visible.filter(id => !positions.has(id));
    const seat = (index, count, x, y) => {
      const angle = -Math.PI*.94 + index*Math.PI*2/count;
      return [width/2+Math.cos(angle)*x, height/2+Math.sin(angle)*y];
    };
    const outer = Math.min(14,ring.length);
    ring.forEach((id,index) => positions.set(id, index < outer
      ? seat(index,outer,width/2-gap,height/2-gap)
      : seat(index-outer,ring.length-outer,width*.29,height*.28)));
    return positions;
  }

  function overviewCurve(from, to, radius, bend) {
    const [ax,ay] = from, [bx,by] = to;
    const length = Math.hypot(bx-ax,by-ay) || 1;
    const offsetX = (by-ay)/length*bend, offsetY = (ax-bx)/length*bend;
    const cx = (ax+bx)/2+offsetX, cy = (ay+by)/2+offsetY;
    const distanceFrom = Math.hypot(cx-ax,cy-ay) || 1, distanceTo = Math.hypot(cx-bx,cy-by) || 1;
    const start = [ax+(cx-ax)*radius/distanceFrom,ay+(cy-ay)*radius/distanceFrom];
    const target = [bx+(cx-bx)*(radius+2)/distanceTo,by+(cy-by)*(radius+2)/distanceTo];
    return 'M'+start.join(' ')+' Q'+cx+' '+cy+' '+target.join(' ');
  }

  function activeReviewPath() {
    return reviewPaths.find(path => path.key === activePath) || reviewPaths[0];
  }

  function renderOverviewMap(svg, mini) {
    const width = mini ? 96 : Math.round(svg.clientWidth);
    if (width < 75 || !graphData || !network) return;
    const height = mini ? 56 : Math.max(385, Math.min(550,width*.77));
    const radius = mini ? 2.7 : width < 390 ? 15 : 19;
    const nodes = overviewPositions(width,height,radius);
    const route = activeReviewPath();
    const highlighted = new Set(route.edges.map(relationKey));
    const focused = new Set([graphData.main.to,...route.edges.flatMap(edge => [edge.from,edge.to])]);
    const suffix = mini ? 'mini' : 'map';
    const edges = network.edges.filter(edge => nodes.has(edge.from) && nodes.has(edge.to) && edge.from !== edge.to);
    const defs = svgItem('defs',{});
    for (const kind of ['base','warn','diff']) {
      const marker = svgItem('marker',{id:'overview-'+suffix+'-'+kind,viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:5,markerHeight:5,orient:'auto',class:'network-'+kind});
      marker.append(svgItem('path',{d:'M0 0 8 4 0 8Z',fill:'currentColor'}));
      defs.append(marker);
    }
    svg.replaceChildren(defs);
    const backdrop = svgItem('g',{}), overlay = svgItem('g',{});
    svg.append(backdrop,overlay);
    for (const edge of edges) {
      const active = highlighted.has(relationKey(edge));
      const kind = active ? edge.label === 'EVOLVES_TO' ? 'warn' : 'diff' : 'base';
      const link = svgItem('g',{class:'network-'+kind});
      const bend = (mini ? 3 : 13) * (edge.label === 'CONFUSABLE_WITH' ? -1 : 1);
      const data = {d:overviewCurve(nodes.get(edge.from),nodes.get(edge.to),radius,bend),class:'network-line'};
      if (!mini) data['marker-end'] = 'url(#overview-'+suffix+'-'+kind+')';
      link.append(svgItem('path',data));
      (active ? overlay : backdrop).append(link);
    }
    for (const [id,[x,y]] of nodes) {
      const focus = focused.has(id) ? ' is-in-case' : '';
      const current = !mini && activeNode === id ? ' is-current' : '';
      const mark = svgItem('g',{class:'network-node'+focus+current});
      mark.append(svgItem('circle',{cx:x,cy:y,r:radius}));
      if (!mini) {
        mark.append(svgItem('text',{x,y},id));
        mark.setAttribute('data-mechanism',id);
        mark.setAttribute('aria-pressed',String(activeNode === id));
        activate(mark,id+' · '+network.nodes.get(id).name,() => inspectNode(id,true));
      }
      svg.append(mark);
    }
    svg.setAttribute('viewBox','0 0 '+width+' '+height);
    if (!mini) {
      svg.style.height = height+'px';
      updateGraphSummary(nodes.size,edges.length,centeredNode?' · Centered on '+centeredNode:'');
    }
  }

  function inspectNode(id, moveFocus = false) {
    const node = network.nodes.get(id);
    if (!node) return;
    activeNode = id;
    byId('mechanismPicker').value=id;
    displayCards(id);
    renderSphereSoon();
    byId('inspectorId').textContent = id;
    byId('inspectorTitle').textContent = node.name;
    byId('inspectorSummary').textContent = node.summary;
    renderOrthogonalInspector(id);
    const route = activeReviewPath();
    const incident = route.edges.filter(edge => edge.to === id || edge.from === id);
    const relevant = incident.find(edge => edge.to === id) || incident[0];
    const role = id === graphData.main.to ? 'Core mechanism' : relevant ? 'On highlighted path' : 'In mechanism pack';
    byId('inspectorRole').textContent = node.domain_id ? [role,node.domain_id,node.domain_name].filter(Boolean).join(' · ') : role;
    byId('inspectorContext').hidden = !relevant;
    if (relevant) {
      byId('inspectorContextTitle').textContent = relevant.type === 'evolve' ? 'Trigger to verify' : 'Distinction to check';
      byId('inspectorContextText').textContent = relevant.detail;
      byId('inspectorContextEvidence').textContent = relevant.evidence || '';
    }
    byId('inspectorChecks').hidden = !node.required_evidence.length;
    byId('inspectorCheckRows').replaceChildren(...node.required_evidence.map(line => create('li',line)));
    const neighbors = new Map();
    for (const edge of network.edges.filter(edge => edge.from === id || edge.to === id)) {
      const other = edge.from === id ? edge.to : edge.from;
      const direction = edge.from === id ? '→' : '←';
      const key = direction+other;
      if (neighbors.has(key) || !network.nodes.has(other)) continue;
      const button = create('button',direction+' '+other);
      button.type = 'button';
      button.setAttribute('aria-label',direction+' '+other+' · '+network.nodes.get(other).name);
      button.addEventListener('click', () => inspectNode(other,true));
      neighbors.set(key,button);
    }
    byId('inspectorLinks').hidden = !neighbors.size;
    byId('inspectorNeighbors').replaceChildren(...neighbors.values());
    const svg = byId('mechanismMap');
    svg.querySelectorAll('[data-mechanism]').forEach(mark => {
      const selectedNode = mark.dataset.mechanism === id;
      mark.classList.toggle('is-current',selectedNode);
      mark.setAttribute('aria-pressed',String(selectedNode));
      if (selectedNode && moveFocus) mark.focus({preventScroll:true});
    });
  }

  function updateGraphSummary(nodes, edges, suffix = '') {
    byId('explorerSummary').textContent = nodes+' '+(nodes===1?'mechanism':'mechanisms')
      +' · '+edges+' directed '+(edges===1?'relationship':'relationships')+suffix;
  }

  const shortList = (arr, max = 6) => {
    const uniq = [...new Set(arr.filter(Boolean))];
    return uniq.length <= max ? uniq.join(', ') : uniq.slice(0, max).join(', ') + ' (+' + (uniq.length - max) + ' more)';
  };

  function refreshOverview() {
    if (!network || !graphData) return;
    const option = activeReviewPath();
    const hasWarnings = graphData.warnings.length > 0;
    const hasActiveWarning = option.edges.some(edge => edge.type === 'evolve');
    updateGraphLauncher();
    renderOverviewMap(byId('overviewMap'),true);
    if (byId('graphExplorer').hidden) return;
    byId('casePath').value = option.key;
    let compatWarn = '';
    if (spherical && showSphereFiber && wbProjection?.compatibility) {
      const c = wbProjection.compatibility;
      const ov = wbProjection.sphere_overlay || {};
      const hiddenNote = ov.hidden_fallback_count ? ' · ' + ov.hidden_fallback_count + ' unmatched nodes hidden from sphere (sparse view)' : '';
      if (c.level === 'L2_PARTIAL_FALLBACK') {
        const exactNote = c.exact_anchor_count ? c.exact_anchor_count + ' exact hit(s) · ' : '';
        compatWarn = '⚠ L2_PARTIAL_FALLBACK · ' + exactNote
          + 'unmapped in ' + wbProjection.rules_pack.id + ': '
          + shortList((c.unmapped_anchors || []).map(a => a.requested_anchor)) + hiddenNote;
      } else if (c.level === 'L1_TOPOLOGY_ONLY') {
        compatWarn = '⚠ L1_TOPOLOGY_ONLY · External topology graph projected without domain rule anchors' + hiddenNote;
      }
    }
    byId('mapStatus').textContent = compatWarn || (spherical ? 'Full sphere. Drag to rotate or use the arrow controls.' : hasActiveWarning ? 'Highlighted evolution edges show conditions to verify.'
      : hasWarnings ? 'Highlighted links show distinctions for this path.' : graphData.distinctions.length ? 'Highlighted links show distinctions to check.' : network.nodes.size > 26 ? 'Local view. Find a mechanism or switch to the full sphere.' : 'Select a mechanism to inspect its cases and available paths.');
    if (spherical) {
      updateGraphSummary(network.nodes.size,network.edges.length);
      renderSphereSoon();
    } else {
      renderOverviewMap(byId('mechanismMap'),false);
    }
    inspectNode(activeNode || graphData.main.to);
  }

  function openExplorer(id, launcher) {
    if (!network || !graphData) return;
    lastLauncher = launcher;
    activeNode = id || activeNode || graphData.main.to;
    byId('reviewView').hidden = true;
    byId('workbenchView').hidden = true;
    byId('graphExplorer').hidden = false;
    byId('explorerAssessment').textContent = byId('assessmentTitle').textContent;
    populatePaths();
    refreshOverview();
    if (launcher) byId('explorerTitle').focus({preventScroll:true});
  }

  function updateGraphLauncher() {
    byId('overviewTitle').textContent=reviewNode?'Open graph around '+reviewNode+' ↗':'Open full sphere ↗';
    byId('overviewLabel').textContent=reviewNode ? network.nodes.get(reviewNode)?.name || ''
      : (network?.nodes.size || 0)+' mechanisms · 3D overview';
  }

  function selectReviewNode(id) {
    const node=network?.nodes.get(id);
    reviewNode=node ? id : null;
    byId('reviewNodePanel').hidden=!node;
    byId('reviewGraph').querySelectorAll('[data-review-node]').forEach(mark=>
      mark.setAttribute('aria-pressed',String(mark.dataset.reviewNode===reviewNode)));
    if(node) {
      byId('reviewNodeId').textContent=id;
      byId('reviewNodeName').textContent=node.name;
      byId('reviewNodeSummary').textContent=node.summary;
      byId('reviewNodeChecks').hidden=!node.required_evidence.length;
      byId('reviewNodeCheckRows').replaceChildren(...node.required_evidence.map(line=>create('li',line)));
    }
    updateGraphLauncher();
  }

  function renderFollowup(review) {
    const entries = [
      ...review.past_memories.map(memory => ({title:memory.title,text:memory.raw_text,source:memory.source,kind:'memory'})),
      ...review.counterexamples.map(example => ({title:example.title,text:example.excerpt,source:example.source,kind:'contrast'}))
    ];
    byId('comparison').hidden = !entries.length;
    byId('comparisonRows').replaceChildren(...entries.map(entry => {
      const card = create('article','','finding '+entry.kind);
      const label = entry.kind === 'memory' ? 'Past case' : 'Contrast';
      card.append(create('h3',entry.title),create('p',entry.text),create('small',label+' · '+entry.source));
      return card;
    }));
    const pathChecks = new Map((review.evidence_checks || review.evolution_paths).map(path => [path.question,path]));
    byId('questionRows').replaceChildren(...review.questions.map(question => {
      const path = pathChecks.get(question);
      if (!path) return create('li',question);
      const item = create('li','','path-check');
      const header = create('header');
      const mechanisms = path.path.filter((_,index) => index % 2 === 0);
      header.append(create('code',mechanisms.join(' → ')),
        create('small',path.status==='reviewer_conflict'?'Conflicting evidence':'Trigger to verify'));
      item.append(header,create('p',path.evidence_check));
      if (path.criterion_checks?.length) {
        const details = create('details');
        details.append(create('summary','Evidence criteria'),decisionCriteria(path));
        item.append(details);
      } else if (path.confirm_if && path.prune_if) item.append(decisionCriteria(path));
      if (path.status==='reviewer_conflict') item.append(...reviewQuotes(path));
      if (path.clue) {
        const clue = create('details');
        clue.append(create('summary','Clue in contract'),
          ...(path.clue_quotes || [path.clue]).map(quote=>create('blockquote',quote)));
        if (path.missing_proof) clue.append(create('p',path.missing_proof));
        item.append(clue);
      }
      return item;
    }));
    const pruned = review.pruned_evolution_paths || [];
    byId('prunedPaths').hidden = !pruned.length;
    byId('prunedPathRows').replaceChildren(...pruned.map(path => {
      const section = create('section');
      section.append(create('h3',path.path.filter((_,i)=>i%2===0).join(' → ')),
        decisionCriteria(path),...reviewQuotes(path));
      return section;
    }));
  }

  function renderStreams(review) {
    const section = byId('streamSection');
    const streams = review.payment_streams || [];
    const warnings = review.structural_warnings || [];
    const show = warnings.length > 0 || streams.length > 1;
    section.hidden = !show;
    if (!show) return;
    byId('streamSummary').textContent = streams.length + ' stream(s) · ' + warnings.length + ' structural warning(s) persisted in Relate';
    byId('streamWarnings').replaceChildren(...warnings.map(w => {
      const box = create('div', '', 'stream-warn');
      const desc = w.question || w.message || '';
      box.append(create('strong', (w.code || w.kind || 'warning') + (desc ? ': ' : '')), create('span', desc));
      const q0 = w.quote || (Array.isArray(w.quotes) ? w.quotes[0] : '');
      if (q0) box.append(create('blockquote', q0.slice(0, 220) + (q0.length > 220 ? '…' : '')));
      return box;
    }));
    byId('streamCards').replaceChildren(...streams.map((s, idx) => {
      const card = create('article', '', 'stream-card');
      const top = create('div', '', 'stream-card-top');
      top.append(
        create('strong', (s.stream_ref || ('S' + (idx + 1))) + ' · ' + (s.label || s.stream_kind || 'Payment stream')),
        create('code', '→ ' + (s.target_mechanism || 'B37a'))
      );
      card.append(top);
      const meta = [...new Set([s.stream_assessment, s.graph_relation, ...(s.findings || [])].filter(Boolean))].join(' · ');
      if (meta) card.append(create('small', meta));
      const roles = [
        s.payment_recipient ? 'Payee: ' + s.payment_recipient : '',
        s.refund_obligor ? 'Refund obligor: ' + s.refund_obligor : '',
        s.refund_executor ? 'Executor: ' + s.refund_executor : '',
        s.security_beneficiary ? 'Security beneficiary: ' + s.security_beneficiary : ''
      ].filter(Boolean).join(' | ');
      if (roles) card.append(create('div', roles));
      if (s.quotes?.[0]) card.append(create('blockquote', s.quotes[0].slice(0, 180) + (s.quotes[0].length > 180 ? '…' : '')));
      return card;
    }));
  }

  function renderReview(review, sample) {
    lastReviewResult = review;
    byId('assessment').dataset.assessment = review.assessment;
    byId('assessmentBadge').textContent = stateLabels[review.assessment] || review.assessment;
    byId('assessmentTitle').textContent = review.match.title;
    byId('assessmentCheck').textContent = review.match.check;
    byId('caseSource').textContent = sourceLabels[sample];
    renderFacts(review);
    renderStreams(review);
    renderFollowup(review);
    selectReviewNode(null);
    centeredNode=null;
    graphData = pathsFor(review);
    activeNode = graphData.main.to;
    reviewPaths = makeReviewPaths(graphData);
    activePath = 'all';
    const distinction = graphData.distinctions.find(edge=>edge.evidence);
    byId('graphSummary').textContent = graphData.warnings.length || distinction
      ? 'Select an edge to inspect the evidence it calls for.' : 'No evolution warnings for this assessment.';
    root.querySelector('.key span:last-child').hidden = !graphData.warnings.length;
    byId('prepaymentResults').hidden = false;
    selectEdge(graphData.warnings.find(edge => edge.priority > 1) || graphData.warnings.find(edge => edge.next.length)
      || graphData.warnings[0] || distinction || graphData.distinctions[0] || graphData.main);
    renderGraph(true);
    buttons.forEach(button => button.setAttribute('aria-pressed',String(button.dataset.case===sample)));
    byId('prepaymentStatus').textContent = '';
  }

  async function runReview(sample) {
    const client=api, version=++reviewVersion;
    const status=byId('prepaymentStatus'), failure=byId('reviewError');
    failure.hidden=true;
    status.textContent='Reviewing contract…';
    buttons.forEach(button=>button.disabled=true);
    const current=()=>client===api && version===reviewVersion;
    try {
      const text=sample==='custom' ? contractText.value : await client.sample(sample);
      if(!current()) return;
      contractText.value=text;
      const review=await client.review(text,sample==='custom'?parse('contractEvidence'):undefined);
      if(current()) renderReview(review,sample);
    } catch(error) {
      if(current()) {
        failure.textContent=error.message;
        failure.hidden=false;
      }
    } finally {
      if(current()) {
        status.textContent='';
        buttons.forEach(button=>button.disabled=false);
      }
    }
  }

  const openEditor = byId('openContract');
  const editor = byId('contractEditor');
  openEditor.addEventListener('click', () => {
    editor.hidden = !editor.hidden;
    openEditor.setAttribute('aria-expanded',String(!editor.hidden));
    if (!editor.hidden) contractText.focus();
  });
  editor.addEventListener('submit',event => { event.preventDefault(); runReview('custom'); });
  buttons.forEach(button => button.addEventListener('click', () => runReview(button.dataset.case)));
  byId('clearReviewNode').addEventListener('click',()=>selectReviewNode(null));
  byId('openGraph').addEventListener('click',()=>{
    centeredNode=reviewNode;
    openExplorer(reviewNode,byId('openGraph'));
    setGraphView(!reviewNode);
    if(reviewNode) centerOnSphere(reviewNode);
  });
  byId('returnGraph').addEventListener('click', () => openExplorer(activeNode,byId('returnGraph')));
  byId('backReview').addEventListener('click', () => {
    byId('graphExplorer').hidden = true;
    byId('reviewView').hidden = false;
    renderGraph(false);
    if (lastLauncher?.isConnected) lastLauncher.focus();
    else byId('openGraph').focus();
  });
  byId('casePath').addEventListener('change', event => {
    activePath = event.currentTarget.value;
    if (activePath !== 'all') selectEdge(activeReviewPath().edges.at(-1),false);
    refreshOverview();
  });
  const value = id => byId(id).value;
  const parse = id => value(id).trim() ? JSON.parse(value(id)) : null;
  let searchVersion = 0;
  function renderEvidenceConflicts(conflicts) {
    const section=byId('evidenceConflicts');
    section.hidden=!conflicts.length;
    section.replaceChildren(...conflicts.map(conflict=>{
      const card=create('article');
      const columns=create('div','','conflict-columns');
      for (const [status,label] of [['confirmed','Supports trigger'],['refuted','Refutes trigger']]) {
        const column=create('section');
        column.append(create('h3',label));
        for (const evidence of conflict.observations.filter(item=>item.status===status)) {
          const criterion=conflict.criteria?.[evidence.criterion_id];
          if(criterion) column.append(create('small',criterion));
          column.append(create('blockquote',evidence.quote));
        }
        columns.append(column);
      }
      card.append(create('h3','Conflicting evidence · '+conflict.mechanism_ids.join(' → ')),
        create('p',conflict.trigger),columns,create('p',conflict.question));
      return card;
    }));
  }

  async function showPost(path, output, payload) {
    const client=api;
    const search=path==='/search';
    const version=search ? ++searchVersion : 0;
    const current=()=>client===api && (!search || version===searchVersion);
    if(search) renderEvidenceConflicts([]);
    try {
      const result=await client.post(path,payload());
      if (!current()) return;
      byId(output).textContent=JSON.stringify(result,null,2);
      if(search) {
        renderEvidenceConflicts(result.evidence_conflicts || []);
        byId('reviewOut').textContent=result.payment_liability_review?.status || result.route?.reason || result.error || '';
      }
      if(path==='/add') {
        const [context,memories]=await Promise.all([client.context(),client.memories()]);
        if(client===api) {renderStatus(...context);groupCards(memories);displayCards(activeNode);}
      }
    } catch(error) {
      if(current()) byId(output).textContent=error.message;
    }
  }
  byId('addForm').addEventListener('submit',event => {
    event.preventDefault();
    showPost('/add','addOut',() => ({
      title:value('title'),raw_text:value('raw'),source:value('src'),fact:value('fact'),
      trigger_condition:value('trig'),outcome_or_verdict:value('out'),changed_clause:value('clause'),
      mechanism_id:value('mid').trim() || undefined
    }));
  });
  byId('searchForm').addEventListener('submit',event => {
    event.preventDefault();
    showPost('/search','searchOut',() => ({
      query:value('q'),target_tier:value('tier'),axiom_inputs:parse('b75'),axiom_id:value('rule').trim() || undefined,
      condition_evidence:parse('conditions'),input_source:'ui://proposal-review'
    }));
  });
  if (typeof ResizeObserver === 'function') new ResizeObserver(() => renderGraph(false)).observe(byId('graphFrame'));
  if (typeof ResizeObserver === 'function') new ResizeObserver(() => {
    if (!byId('graphExplorer').hidden) renderOverviewMap(byId('mechanismMap'),false);
  }).observe(byId('mechanismMap'));
  const sphereCanvas = byId('sphereCanvas');
  const sphereContext = sphereCanvas.getContext('2d');
  const dark = matchMedia('(prefers-color-scheme: dark)');
  const spherePoints = new Map();
  const sphereDomains = [];
  const sphereColors = new Map();
  const sphereCurves = [];
  const domainColors = ['#6fb4ef','#efae64','#5ecfbb','#b6a2f7','#eb8fb7','#acd77c','#ef8d89','#a4b5cb'];
  let spherical = false, sphereFrame = 0, sphereYaw = -.18, spherePitch = .16;
  let sphereHit = [], sphereSatHit = [], sphereDrag;
  let wbProjection = null, showSphereFiber = false, focusedSatId = null;

  function setGraphView(showSphere) {
    spherical = showSphere;
    byId('toggleSphere').textContent = showSphere ? 'Show 2D graph' : 'Show sphere';
    byId('toggleSphere').setAttribute('aria-pressed',String(showSphere));
    byId('toggleSphereFiber').hidden = !showSphere;
    byId('sphereViewport').hidden = !showSphere;
    byId('mechanismMap').toggleAttribute('hidden',showSphere);
    refreshOverview();
  }

  function renderSphereSoon() {
    if (!spherical || sphereFrame) return;
    sphereFrame = requestAnimationFrame(() => { sphereFrame=0; renderSphere(); });
  }

  function spiralPoint(index, count) {
    const y = 1-2*(index+.5)/count;
    const r = Math.sqrt(1-y*y), angle = index*2.3999632297;
    return [r*Math.cos(angle),y,r*Math.sin(angle)];
  }

  function sphereUnit(point) {
    const length = Math.hypot(...point);
    return point.map(axis=>axis/length);
  }

  function layoutSphereDomains(groups) {
    const spread = Math.min(.48,1.45/Math.sqrt(groups.length));
    for (const [index,[id,group]] of groups.entries()) {
      const center = spiralPoint(index,groups.length);
      const [x,y,z] = center;
      const east = sphereUnit([-z,0,x]);
      const north = [-y*east[2],x*east[2]-z*east[0],y*east[0]];
      const color = id ? domainColors[index % domainColors.length] : '#a4b5cb';
      sphereDomains.push({id,name:group.name,center,color,count:group.nodes.length});
      for (const [i,node] of group.nodes.entries()) {
        const angle = i*2.3999632297, r = spread*Math.sqrt(i/group.nodes.length);
        spherePoints.set(node, sphereUnit(center.map((axis,j)=>
          axis+r*(east[j]*Math.cos(angle)+north[j]*Math.sin(angle)))));
        sphereColors.set(node,color);
      }
    }
  }

  function sphereArc(from,to) {
    const dot = Math.max(-1,Math.min(1,from.reduce((sum,axis,i)=>sum+axis*to[i],0)));
    const angle = Math.acos(dot);
    const tangent = to.map((axis,i)=>axis-dot*from[i]);
    const [x,,z] = from;
    const direction = Math.hypot(...tangent)>1e-8 ? sphereUnit(tangent)
      : Math.hypot(x,z)>1e-8 ? sphereUnit([-z,0,x]) : [1,0,0];
    return Array.from({length:17},(_,i)=>{
      const offset=angle*i/16;
      return from.map((axis,j)=>axis*Math.cos(offset)+direction[j]*Math.sin(offset));
    });
  }

  function resetSphere() {
    sphereYaw = -.18;
    spherePitch = .16;
    spherePoints.clear();
    sphereColors.clear();
    sphereDomains.length = 0;
    sphereCurves.length = 0;
    sphereHit = [];
    const groups = new Map();
    for (const node of network.nodes.values()) {
      const id = node.domain_id || '';
      if (!groups.has(id)) groups.set(id,{name:node.domain_name || id || 'Unassigned',nodes:[]});
      groups.get(id).nodes.push(node.id);
    }
    if (groups.size>1) {
      layoutSphereDomains([...groups].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true})));
    } else {
      [...network.nodes.keys()].forEach((id,index)=>spherePoints.set(id,spiralPoint(index,network.nodes.size)));
    }
    for (const edge of network.edges) {
      const from = spherePoints.get(edge.from), to = spherePoints.get(edge.to);
      if (from && to && edge.from!==edge.to) sphereCurves.push([edge,sphereArc(from,to)]);
    }
    byId('sphereDomains').hidden = !sphereDomains.length;
    byId('sphereDomains').replaceChildren(...sphereDomains.map(domain=>{
      const button=create('button',(domain.id || domain.name)+' · '+domain.count);
      button.type='button';
      button.title=domain.name;
      button.setAttribute('aria-label',domain.name+' · '+domain.count+' mechanisms');
      button.style.setProperty('--domain-color',domain.color);
      button.prepend(create('i'));
      button.addEventListener('click',()=>aimSphere(domain.center));
      return button;
    }));
    centerOnSphere(activeNode);
  }

  function centerOnSphere(id) {
    const point = spherePoints.get(id);
    if (point) aimSphere(point);
  }

  function aimSphere([x,y,z]) {
    sphereYaw = Math.atan2(-x,z);
    spherePitch = Math.atan2(y,Math.hypot(x,z));
    renderSphereSoon();
  }

  function renderSphere() {
    if (!spherical || !network) return;
    const width = sphereCanvas.clientWidth, height = sphereCanvas.clientHeight;
    if (!width || !height) return;
    const scale = Math.min(1.75,window.devicePixelRatio || 1);
    const pixels = [Math.round(width*scale),Math.round(height*scale)];
    if (sphereCanvas.width!==pixels[0] || sphereCanvas.height!==pixels[1]) {
      sphereCanvas.width=pixels[0];
      sphereCanvas.height=pixels[1];
    }
    const ctx=sphereContext, radius=Math.min(width,height)*.42;
    const yawCos=Math.cos(sphereYaw), yawSin=Math.sin(sphereYaw);
    const pitchCos=Math.cos(spherePitch), pitchSin=Math.sin(spherePitch);
    function project([x,y,z]) {
      const depth=z*yawCos-x*yawSin;
      return {
        x:width/2+radius*(x*yawCos+z*yawSin),
        y:height/2-radius*(y*pitchCos-depth*pitchSin),
        z:y*pitchSin+depth*pitchCos
      };
    }
    const theme = dark.matches
      ? {fill:'#17293d',grid:'#415b76',stroke:'#607f9e',node:'#96cbf3',ink:'#ebf6ff',active:'#ffb3a8',different:'#f4cd82'}
      : {fill:'#edf5fb',grid:'#b5cadd',stroke:'#7291ab',node:'#2e6592',ink:'#173149',active:'#9e293e',different:'#855409'};
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,width,height);
    ctx.beginPath(); ctx.arc(width/2,height/2,radius,0,Math.PI*2);
    ctx.fillStyle=theme.fill; ctx.fill(); ctx.strokeStyle=theme.grid; ctx.lineWidth=1; ctx.stroke();
    ctx.beginPath();
    for (let j=1;j<6;j++) {
      const lat=-Math.PI/2+j*Math.PI/6, sy=Math.sin(lat), r=Math.cos(lat);
      let previous;
      for (let i=0;i<=32;i++) {
        const a=i*Math.PI/16, q=project([Math.sin(a)*r,sy,Math.cos(a)*r]);
        if (previous && q.z+previous.z>0) {ctx.moveTo(previous.x,previous.y); ctx.lineTo(q.x,q.y);}
        previous=q;
      }
    }
    ctx.stroke();
    const points = new Map([...spherePoints].map(([id,point])=>[id,project(point)]));
    const route = activeReviewPath().edges;
    const highlighted = new Set(route.map(relationKey));
    function strokeEdges(active) {
      for (const [edge,arc] of sphereCurves) {
        if(highlighted.has(relationKey(edge))!==active) continue;
        const projected = arc.map(project);
        const color=active ? (edge.label==='EVOLVES_TO'?theme.active:theme.different) : theme.stroke;
        ctx.globalAlpha=active ? 1 : .48;
        ctx.lineWidth=active?2:1; ctx.strokeStyle=color; ctx.beginPath();
        for (let i=1;i<projected.length;i++) {
          const a=projected[i-1], b=projected[i];
          if (a.z+b.z<=0) continue;
          ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y);
        }
        ctx.stroke();
        const a=projected.at(-2), b=projected.at(-1);
        if (active && b.z>.02) {
          const angle=Math.atan2(b.y-a.y,b.x-a.x), x=b.x-5*Math.cos(angle), y=b.y-5*Math.sin(angle);
          ctx.fillStyle=color; ctx.beginPath(); ctx.moveTo(x,y);
          ctx.lineTo(x-7*Math.cos(angle-.48),y-7*Math.sin(angle-.48));
          ctx.lineTo(x-7*Math.cos(angle+.48),y-7*Math.sin(angle+.48));
          ctx.closePath(); ctx.fill();
        }
      }
    }
    strokeEdges(false); strokeEdges(true);
    const labeled = new Set([activeNode,...route.flatMap(edge=>[edge.from,edge.to])]);
    const ordered = [...points].sort((a,b)=>a[1].z-b[1].z);
    const occupied=[];
    sphereHit = [];
    for (const [id,q] of ordered) {
      const front=q.z>.02;
      ctx.globalAlpha=front?1:.22;
      ctx.fillStyle=id===activeNode?theme.active:sphereColors.get(id) || theme.node;
      ctx.beginPath(); ctx.arc(q.x,q.y,id===activeNode?5:front?3.5:2.3,0,Math.PI*2); ctx.fill();
      if (front) sphereHit.push([id,q]);
    }
    ctx.globalAlpha=1;
    ctx.textBaseline='middle'; ctx.font='600 11px system-ui';
    for (const id of labeled) {
      const q=points.get(id);
      if (!q || q.z<=.02) continue;
      const w=ctx.measureText(id).width+7;
      const position=[[q.x+7,q.y-8],[q.x-w-7,q.y-8],[q.x-w/2,q.y-24]].find(([x,y])=>
        x>=1 && y>=0 && x+w<=width-1 && y+16<=height && occupied.every(([a,b,c])=>
          x+w<a-2 || x>a+c+2 || y+17<b || y>b+17));
      if (!position) continue;
      const [x,y]=position; occupied.push([x,y,w]);
      ctx.fillStyle=theme.fill; ctx.fillRect(x,y,w,16);
      ctx.fillStyle=theme.ink; ctx.fillText(id,x+3,y+8);
    }
    for (const domain of sphereDomains) {
      const q=project(domain.center), label=domain.id || domain.name;
      if (q.z<.35) continue;
      const w=ctx.measureText(label).width+10, x=q.x-w/2, y=q.y-32;
      if (y<0 || x<1 || x+w>width-1 || occupied.some(([a,b,c])=>x+w>=a && x<=a+c && y+16>=b && y<=b+16)) continue;
      ctx.fillStyle=theme.fill; ctx.fillRect(x,y,w,16);
      ctx.fillStyle=theme.ink; ctx.fillText(label,x+5,y+8);
      ctx.fillStyle=domain.color; ctx.fillRect(x,y+15,w,1);
      occupied.push([x,y,w]);
    }
    sphereSatHit = [];
    if (showSphereFiber && wbProjection?.sphere_overlay) {
      const overlay = wbProjection.sphere_overlay;
      const stateColor = st => st==='CYCLE_ALERT' || st==='CONFIRMED' ? (dark.matches?'#ff7b89':'#b42336')
        : st==='REFUTED' ? (dark.matches?'#6de3a8':'#147047')
        : st==='CONFLICT' || st==='SCOPE_AMBIGUOUS' ? '#9b6bff'
        : (dark.matches?'#f4cd82':'#b06d0c');

      // 1. Mechanism status halos & compact badges on the base sphere (r = 1.0)
      for (const [mid, badge] of Object.entries(overlay.mechanism_badges || {})) {
        const q = points.get(mid);
        if (!q || q.z <= .02) continue;
        const ringColor = badge.severity==='high' ? stateColor('CONFIRMED')
          : badge.severity==='warn' ? stateColor('CONFLICT')
          : badge.severity==='safe' ? stateColor('REFUTED') : stateColor('OPEN');
        ctx.save();
        ctx.strokeStyle = ringColor;
        ctx.lineWidth = 2.2;
        ctx.beginPath(); ctx.arc(q.x, q.y, 9, 0, Math.PI*2); ctx.stroke();
        if (badge.tag) {
          ctx.font = '700 10px ui-monospace, monospace';
          const tw = ctx.measureText(badge.tag).width + 8;
          ctx.fillStyle = ringColor;
          ctx.fillRect(q.x + 10, q.y + 4, tw, 14);
          ctx.fillStyle = dark.matches ? '#0e1722' : '#ffffff';
          ctx.fillText(badge.tag, q.x + 14, q.y + 11);
        }
        ctx.restore();
      }

      // 2. Orbital Fiber Satellites at r = 1.18 above anchored mechanisms
      const sat3d = new Map();
      const satProj = new Map();
      for (const sat of overlay.satellites || []) {
        const base = spherePoints.get(sat.anchor_mechanism);
        if (!base) continue;
        const [bx, by, bz] = base;
        const east = Math.hypot(bx, bz) > 1e-6 ? sphereUnit([-bz, 0, bx]) : [1, 0, 0];
        const north = [-by*east[2], bx*east[2]-bz*east[0], by*east[0]];
        const angle = (sat.orbit_index / Math.max(1, sat.orbit_total)) * Math.PI * 2 + .45;
        const spread = sat.orbit_total > 1 ? .14 : .06;
        const pt = [
          bx*1.19 + spread*(east[0]*Math.cos(angle) + north[0]*Math.sin(angle)),
          by*1.19 + spread*(east[1]*Math.cos(angle) + north[1]*Math.sin(angle)),
          bz*1.19 + spread*(east[2]*Math.cos(angle) + north[2]*Math.sin(angle)),
        ];
        sat3d.set(sat.id, pt);
        satProj.set(sat.id, project(pt));
      }

      // 3. Draw radial orthogonal projection beams & orbital product rule arcs
      for (const fe of overlay.fiber_edges || []) {
        const sp = satProj.get(fe.from_satellite);
        const mp = points.get(fe.to_mechanism);
        if (!sp || !mp || (sp.z <= -.05 && mp.z <= -.05)) continue;
        ctx.save();
        ctx.strokeStyle = stateColor(fe.state);
        if (fe.kind === 'orthogonal_projection') {
          ctx.setLineDash([2, 3]);
          ctx.globalAlpha = .72;
          ctx.lineWidth = 1.25;
          ctx.beginPath(); ctx.moveTo(sp.x, sp.y); ctx.lineTo(mp.x, mp.y); ctx.stroke();
        } else {
          if (fe.state === 'REFUTED') ctx.setLineDash([4, 3]);
          ctx.globalAlpha = fe.state === 'REFUTED' ? .62 : .95;
          ctx.lineWidth = fe.state === 'CYCLE_ALERT' || fe.state === 'CONFIRMED' ? 2.4 : 1.6;
          const mx = (sp.x + mp.x)/2, my = (sp.y + mp.y)/2 - 14;
          ctx.beginPath(); ctx.moveTo(sp.x, sp.y); ctx.quadraticCurveTo(mx, my, mp.x, mp.y); ctx.stroke();
        }
        ctx.restore();
      }

      // 4. Draw orbital satellites & clickable labels (hollow dashed + '?' for L2 fallback anchors!)
      ctx.save();
      ctx.font = '700 10px ui-monospace, monospace';
      for (const sat of overlay.satellites || []) {
        const q = satProj.get(sat.id);
        if (!q || q.z <= -.05) continue;
        const isFallback = sat.anchor_match === 'fallback';
        const col = isFallback ? (dark.matches ? '#f4cd82' : '#b06d0c') : stateColor(sat.state);
        const isSel = focusedSatId === sat.id;
        ctx.globalAlpha = q.z > .02 ? (isFallback ? .85 : 1) : .4;
        ctx.beginPath();
        if (sat.kind === 'Cycle') {
          ctx.rect(q.x - 5.5, q.y - 5.5, 11, 11);
        } else {
          ctx.moveTo(q.x, q.y - 6.5); ctx.lineTo(q.x + 6.5, q.y);
          ctx.lineTo(q.x, q.y + 6.5); ctx.lineTo(q.x - 6.5, q.y); ctx.closePath();
        }
        if (isFallback) {
          ctx.fillStyle = theme.fill; ctx.fill();
          ctx.setLineDash([2.5, 2]);
          ctx.strokeStyle = col; ctx.lineWidth = 1.8; ctx.stroke();
          ctx.setLineDash([]);
        } else {
          ctx.fillStyle = col; ctx.fill();
        }
        if (isSel) {
          ctx.strokeStyle = theme.ink; ctx.lineWidth = 1.8; ctx.stroke();
        }
        const baseTag = sat.id.length > 16 ? sat.id.slice(0, 14) + '…' : sat.id;
        const tag = isFallback ? baseTag + '?' : baseTag;
        const tw = ctx.measureText(tag).width + 6;
        ctx.fillStyle = theme.fill; ctx.fillRect(q.x + 8, q.y - 8, tw, 15);
        ctx.fillStyle = col; ctx.fillText(tag, q.x + 11, q.y);
        sphereSatHit.push([sat, q]);
      }
      ctx.restore();
    }
  }

  function moveSphere(dx,dy) {
    sphereYaw+=dx;
    spherePitch=Math.max(-1.5,Math.min(1.5,spherePitch+dy));
    renderSphereSoon();
  }

  sphereCanvas.addEventListener('pointerdown',event=>{
    if(sphereDrag || !event.isPrimary || event.button!==0) return;
    sphereDrag={id:event.pointerId,x:event.clientX,y:event.clientY,moved:false};
    sphereCanvas.setPointerCapture(event.pointerId);
  });
  sphereCanvas.addEventListener('pointermove',event=>{
    if(sphereDrag?.id!==event.pointerId) return;
    const dx=event.clientX-sphereDrag.x, dy=event.clientY-sphereDrag.y;
    if(!sphereDrag.moved && Math.abs(dx)+Math.abs(dy)<=3) return;
    moveSphere(dx*.012,dy*.012);
    sphereDrag={id:event.pointerId,x:event.clientX,y:event.clientY,moved:true};
  });
  sphereCanvas.addEventListener('pointerup',event=>{
    if(sphereDrag?.id!==event.pointerId) return;
    if (!sphereDrag.moved) {
      const box=sphereCanvas.getBoundingClientRect(), x=event.clientX-box.left, y=event.clientY-box.top;
      const satHit=sphereSatHit.slice().reverse().find(([,point])=>Math.hypot(point.x-x,point.y-y)<12);
      if (satHit) {
        focusedSatId=satHit[0].id;
        inspectNode(satHit[0].anchor_mechanism);
        renderSphereSoon();
      } else {
        const hit=sphereHit.slice().reverse().find(([,point])=>Math.hypot(point.x-x,point.y-y)<10);
        if(hit) { focusedSatId=null; inspectNode(hit[0]); }
      }
    }
    sphereDrag=null;
  });
  sphereCanvas.addEventListener('lostpointercapture',()=>{sphereDrag=null;});
  sphereCanvas.addEventListener('pointercancel',()=>{sphereDrag=null;});
  root.querySelectorAll('[data-sphere-turn]').forEach(button=>button.addEventListener('click',()=>{
    const [x,y]=button.dataset.sphereTurn.split(',').map(Number);
    moveSphere(x*.44,y*.32);
  }));
  byId('toggleSphere').addEventListener('click',()=>setGraphView(!spherical));
  dark.addEventListener('change',renderSphereSoon);
  if(typeof ResizeObserver==='function') new ResizeObserver(renderSphereSoon).observe(sphereCanvas);

  const packChoice = byId('packChoice'), filePicker = byId('browseGraphFile');
  let packVersion = 0, reviewVersion = 0, currentPack, currentKey, cards = new Map();

  function groupCards(rows) {
    cards = new Map();
    for (const item of rows) {
      if (!cards.has(item.mechanism_id)) cards.set(item.mechanism_id,[]);
      cards.get(item.mechanism_id).push(item);
    }
  }

  function displayCards(id) {
    const cases = cards.get(id) || [];
    byId('inspectorCards').hidden = !cases.length;
    byId('inspectorCardRows').replaceChildren(...cases.map(item => {
      const group = create('details','','memory-card');
      group.open = cases.length === 1;
      group.append(create('summary',item.title || item.id));
      if (item.raw_text) group.append(create('p',item.raw_text));
      if (item.source) group.append(create('small',item.source));
      return group;
    }));
  }

  function availableMapNodes() {
    if (!centeredNode && network.nodes.size <= 26) return [...network.nodes.keys()];
    const selectedRoute = activeReviewPath().edges;
    const anchor=centeredNode || activeNode;
    const focus = new Set([anchor,activeNode,...selectedRoute.flatMap(edge=>[edge.from,edge.to])]);
    for (const edge of network.edges) {
      if (focus.size >= 24) break;
      if (edge.from === anchor) focus.add(edge.to);
      if (edge.to === anchor) focus.add(edge.from);
    }
    return [...focus].filter(id=>network.nodes.has(id));
  }

  function showPackPaths(id) {
    const outgoing = network.edges.filter(edge => edge.from===id);
    const makeEdge = (edge,key) => ({
      ...edge,key,type:edge.label==='EVOLVES_TO'?'evolve':'confuse',
      detail:edge.label==='EVOLVES_TO'?edge.trigger:edge.distinction
    });
    graphData = {
      main:{to:id},
      distinctions:outgoing.filter(edge=>edge.label==='CONFUSABLE_WITH').map((edge,i)=>makeEdge(edge,'distinction-'+i)),
      warnings:outgoing.filter(edge=>edge.label==='EVOLVES_TO').map((edge,i)=>({
        ...makeEdge(edge,'warning-'+i),
        next:network.edges.filter(next=>next.label==='EVOLVES_TO' && next.from===edge.to && next.to!==id)
          .map((next,j)=>makeEdge(next,'warning-'+i+'-'+j))
      }))
    };
    reviewPaths=makeReviewPaths(graphData);
    activePath='all';
    populatePaths();
    refreshOverview();
  }

  function populatePaths() {
    byId('casePath').replaceChildren(...reviewPaths.map(path => {
      const option=create('option',path.label);
      option.value=path.key;
      return option;
    }));
    byId('casePath').closest('label').hidden=reviewPaths.length<2;
  }

  function clearPackView() {
    lastLauncher=null;
    lastReviewResult=null;
    centeredNode=null;
    selectReviewNode(null);
    byId('prepaymentResults').hidden=true;
    byId('streamSection').hidden=true;
    byId('reviewError').hidden=true;
    byId('contractEditor').hidden=true;
    byId('openContract').setAttribute('aria-expanded','false');
    byId('prepaymentStatus').textContent='';
    byId('assessmentTitle').textContent='';
    for(const id of ['contractEditor','addForm','searchForm']) byId(id).reset();
    for(const id of ['addOut','searchOut','reviewOut','inspectorCardRows']) byId(id).replaceChildren();
    renderEvidenceConflicts([]);
    buttons.forEach(button=>{
      button.removeAttribute('aria-pressed');
      button.disabled=false;
    });
  }

  async function loadPack(name) {
    const version=++packVersion;
    const client=makeTransport(name);
    const state=byId('packStatus');
    state.textContent='Opening mechanism pack…';
    packChoice.disabled=true;
    filePicker.disabled=true;
    const workspace=root.querySelector('main');
    workspace.inert=true;
    try {
      const [[health,stats],graph,memories] = await Promise.all([client.context(),client.graph(),client.memories()]);
      if (version!==packVersion) return;
      api=client;
      currentPack=health.mechanism_pack;
      currentKey=name;
      clearPackView();
      renderStatus(health,stats);
      network={nodes:new Map(graph.nodes.map(node=>[node.id,node])),edges:graph.edges};
      byId('openGraph').disabled=!network.nodes.size;
      groupCards(memories);
      const first=[...network.nodes.keys()].find(id=>cards.has(id)) || network.nodes.keys().next().value;
      const canReview=network.nodes.has('B37a');
      byId('contractWorkflow').hidden=!canReview;
      byId('backReview').textContent=canReview?'Contract and memory tools':'Memory and graph tools';
      activeNode=first;
      graphData={main:{to:first},distinctions:[],warnings:[]};
      reviewPaths=makeReviewPaths(graphData);
      activePath='all';
      byId('mechanismPicker').replaceChildren(...graph.nodes.map(node=>{
        const option=create('option',node.id+' · '+node.name); option.value=node.id; return option;
      }));
      setGraphView(false);
      const stayInWorkbench = !byId('workbenchView').hidden;
      if (canReview && currentPack.id==='project-decisions' && currentKey===currentPack.id && !stayInWorkbench) await runReview('split');
      if (version!==packVersion) return;
      if (stayInWorkbench) {
        resetSphere();
        await refreshWorkbench();
      } else {
        openExplorer(null);
        resetSphere();
        if (showSphereFiber) await refreshWorkbench();
      }
      state.textContent='';
    } catch(error) {
      if(version!==packVersion) return;
      state.textContent=error.message;
      if(currentKey) packChoice.value=currentKey;
    } finally {
      if(version===packVersion) {
        packChoice.disabled=false;
        filePicker.disabled=false;
        workspace.inert=false;
      }
    }
  }

  packChoice.addEventListener('change',()=>loadPack(packChoice.value));
  function addPackOption(pack) {
    const key=pack.key || pack.id;
    if (![...packChoice.options].some(option=>option.value===key)) {
      const label=pack.id+' @ '+pack.version;
      const option=create('option',pack.filename ? pack.filename+' · '+label : label);
      option.value=key;
      packChoice.append(option);
    }
    byId('packControl').hidden=packChoice.options.length<2;
    return key;
  }
  filePicker.addEventListener('click',()=>{
    triggerRlImport('');
  });
  byId('mechanismPicker').addEventListener('change',event=>{
    inspectNode(event.currentTarget.value);
    if(spherical) centerOnSphere(activeNode);
    else if(network.nodes.size>26) refreshOverview();
  });
  byId('showNodePaths').addEventListener('click',()=>{if(activeNode) showPackPaths(activeNode);});

  function renderOrthogonalInspector(mechId) {
    const box = byId('inspectorOrthogonal');
    const rows = byId('inspectorOrthoRows');
    if (!wbProjection) { box.hidden = true; return; }
    const matched = (wbProjection.cells || []).filter(c => c.rule_from === mechId || c.rule_to === mechId);
    const sats = (wbProjection.sphere_overlay?.satellites || []).filter(s => s.anchor_mechanism === mechId || s.id === focusedSatId);
    const compat = wbProjection.compatibility;
    const ov = wbProjection.sphere_overlay || {};
    const isMismatch = compat && (compat.level === 'L2_PARTIAL_FALLBACK' || compat.level === 'L1_TOPOLOGY_ONLY');
    if (!matched.length && !sats.length && !isMismatch) { box.hidden = true; return; }
    box.hidden = false;
    const items = [];
    if (isMismatch) {
      const warn = create('div', '', 'wb-compat c-' + compat.level);
      const missingText = shortList((compat.unmapped_anchors || []).map(a => a.requested_anchor), 6);
      const exactNote = compat.exact_anchor_count ? compat.exact_anchor_count + ' exact hit(s) · ' : '';
      const hiddenNote = ov.hidden_fallback_count ? ' · ' + ov.hidden_fallback_count + ' unmatched nodes hidden from sphere' : '';
      const msg = compat.level === 'L2_PARTIAL_FALLBACK'
        ? '⚠ ' + compat.level + ' · ' + exactNote + 'Anchor(s) not in ' + wbProjection.rules_pack.id + ': ' + missingText + hiddenNote
        : '⚠ ' + compat.level + ' · External topology-only graph (no business rule anchors matched)' + hiddenNote;
      warn.append(create('strong', msg));
      items.push(warn);
    }
    if (focusedSatId) {
      const sat = (wbProjection.sphere_overlay?.satellites || []).find(s => s.id === focusedSatId);
      if (sat) {
        const suffix = sat.anchor_match === 'fallback' && sat.requested_anchor ? ' [fallback: ' + sat.requested_anchor + ' ∉ pack]' : '';
        const hdr = create('div', 'Selected fiber: ' + sat.label + ' [' + sat.state + ']' + suffix);
        hdr.style.fontWeight = '700';
        items.push(hdr);
      }
    }
    const exactOrCycle = matched.filter(c => c.anchor_match === 'exact' || c.unit_kind === 'Cycle');
    const fallbackCells = matched.filter(c => c.anchor_match !== 'exact' && c.unit_kind !== 'Cycle');
    const displayCells = [...exactOrCycle, ...fallbackCells.slice(0, 6)];
    for (const c of displayCells) {
      const line = create('div');
      const pill = create('span', c.state, 'wb-pill s-' + c.state);
      line.append(create('code', c.unit_id + ' ⊗ ' + c.rule_from + '→' + c.rule_to + ' '), pill);
      if (c.anchor_match === 'fallback') {
        const fb = create('span', 'fallback: ' + (c.requested_anchor || 'unmapped') + ' ∉ pack', 'wb-pill s-SCOPE_AMBIGUOUS');
        fb.style.marginLeft = '4px';
        line.append(fb);
      }
      if (c.reason) line.append(create('div', c.reason));
      items.push(line);
    }
    if (fallbackCells.length > 6) {
      items.push(create('small', '+' + (fallbackCells.length - 6) + ' additional unmapped fallback row(s) omitted (sparse view — see Workbench).'));
    }
    rows.replaceChildren(...items);
  }

  function setSphereFiber(on) {
    showSphereFiber = Boolean(on);
    const btn = byId('toggleSphereFiber');
    btn.setAttribute('aria-pressed', String(showSphereFiber));
    btn.textContent = showSphereFiber ? 'Orthogonal fiber: ON' : 'Orthogonal fiber: OFF';
    if (activeNode) renderOrthogonalInspector(activeNode);
    renderSphereSoon();
  }

  function renderFlowSvg(proj) {
    const svg = byId('wbFlowSvg');
    const nodes = proj.flow.nodes || [];
    const edges = proj.flow.edges || [];
    const w = 660, h = 300;
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    const defs = svgItem('defs', {});
    for (const [id, col] of [['wb-arr','#547ba3'],['wb-arr-cyc','#d13c50'],['wb-arr-off','#9aa6b2']]) {
      const m = svgItem('marker', {id, viewBox:'0 0 8 8', refX:7, refY:4, markerWidth:6, markerHeight:6, orient:'auto'});
      m.append(svgItem('path', {d:'M0 0 8 4 0 8Z', fill:col}));
      defs.append(m);
    }
    svg.replaceChildren(defs);
    if (!nodes.length) {
      svg.append(svgItem('text', {x:w/2, y:h/2, 'text-anchor':'middle', fill:'currentColor', opacity:.55}, 'No nodes yet — add Entity / Stream / State nodes below.'));
      return;
    }
    const cyclePairs = new Set();
    for (const cyc of proj.topology.cycles || []) {
      for (let i = 0; i + 1 < cyc.nodes.length; i++) cyclePairs.add(cyc.nodes[i] + '->' + cyc.nodes[i+1]);
    }
    const pos = new Map();
    const entities = nodes.filter(n => n.kind === 'Entity');
    const bottomNodes = nodes.filter(n => n.kind !== 'Entity');
    const hasBottom = bottomNodes.length > 0;

    // Place Entity nodes on an open non-collinear ellipse so edges never slice through intermediate boxes
    if (entities.length === 1) {
      pos.set(entities[0].id, [w/2, hasBottom ? 112 : h/2]);
    } else if (entities.length === 2) {
      pos.set(entities[0].id, [w*0.28, hasBottom ? 112 : h/2]);
      pos.set(entities[1].id, [w*0.72, hasBottom ? 112 : h/2]);
    } else if (entities.length > 2) {
      const cx = w / 2, cy = hasBottom ? 116 : h / 2;
      const rx = Math.min(245, 130 + entities.length * 22);
      const ry = hasBottom ? 70 : 96;
      entities.forEach((n, i) => {
        const ang = Math.PI + (i / entities.length) * Math.PI * 2;
        pos.set(n.id, [cx + rx * Math.cos(ang), cy + ry * Math.sin(ang)]);
      });
    }
    if (hasBottom) {
      const y = entities.length ? 264 : h / 2;
      bottomNodes.forEach((n, i) => {
        const x = bottomNodes.length === 1 ? w / 2 : 95 + i * ((w - 190) / (bottomNodes.length - 1));
        pos.set(n.id, [x, y]);
      });
    }

    // Draw subtle dashed stream-to-entity anchor threads so Stream pills visually bind to their route
    const threadLayer = svgItem('g', {opacity:.28});
    svg.append(threadLayer);
    for (const s of bottomNodes.filter(n => n.kind === 'Stream')) {
      const sp = pos.get(s.id);
      if (!sp) continue;
      const touched = new Set();
      for (const e of edges) {
        if (e.enabled && e.stream_id === s.id) { touched.add(e.from); touched.add(e.to); }
      }
      for (const eid of touched) {
        const ep = pos.get(eid);
        if (!ep) continue;
        threadLayer.append(svgItem('line', {x1:sp[0], y1:sp[1]-14, x2:ep[0], y2:ep[1]+14, stroke:'#4a83bd', 'stroke-width':1.1, 'stroke-dasharray':'3 4'}));
      }
    }

    // Group parallel edges with identical (from, to, type, enabled) so labels like PAYS (C1, C2, C3) stay crisp
    const grouped = [];
    const groupMap = new Map();
    for (const e of edges) {
      const gk = [e.from, e.to, e.type, e.enabled ? '1' : '0'].join('|');
      let g = groupMap.get(gk);
      if (!g) {
        g = {from:e.from, to:e.to, type:e.type, enabled:e.enabled, streams:[]};
        groupMap.set(gk, g);
        grouped.push(g);
      }
      if (e.stream_id && !g.streams.includes(e.stream_id)) g.streams.push(e.stream_id);
    }

    const edgeLayer = svgItem('g', {});
    const labelLayer = svgItem('g', {});
    const nodeLayer = svgItem('g', {});
    svg.append(edgeLayer, nodeLayer, labelLayer);

    const pairSeen = new Map();
    const hasReverse = new Set(grouped.map(g => g.from + '->' + g.to));
    for (const e of grouped) {
      const a = pos.get(e.from), b = pos.get(e.to);
      if (!a || !b) continue;
      const pairKey = e.from + '->' + e.to;
      const idx = pairSeen.get(pairKey) || 0;
      pairSeen.set(pairKey, idx + 1);
      const isCyc = e.enabled && cyclePairs.has(pairKey);
      const dx = b[0]-a[0], dy = b[1]-a[1], len = Math.hypot(dx,dy) || 1;
      const nx = -dy/len, ny = dx/len;
      const baseBend = hasReverse.has(e.to + '->' + e.from) ? 26 : 12;
      const curve = idx === 0 ? baseBend : baseBend + (idx % 2 ? 1 : -1) * 28 * Math.ceil(idx / 2);
      const mx = (a[0]+b[0])/2 + nx*curve, my = (a[1]+b[1])/2 + ny*curve;
      const pad = 38;
      const sx = a[0] + dx/len*Math.min(pad, len*0.28), sy = a[1] + dy/len*Math.min(20, len*0.28);
      const tx = b[0] - dx/len*Math.min(pad, len*0.28), ty = b[1] - dy/len*Math.min(20, len*0.28);
      const stroke = !e.enabled ? '#9aa6b2' : isCyc ? '#d13c50' : '#4a7299';
      const pAttrs = {d:'M'+sx+' '+sy+' Q'+mx+' '+my+' '+tx+' '+ty, fill:'none', stroke, 'stroke-width':isCyc?2.6:1.8,
        'marker-end':'url(#'+(!e.enabled?'wb-arr-off':isCyc?'wb-arr-cyc':'wb-arr')+')'};
      if (!e.enabled) pAttrs['stroke-dasharray'] = '5 4';
      edgeLayer.append(svgItem('path', pAttrs));
      const lbl = e.streams.length ? e.type + ' (' + e.streams.join(', ') + ')' : e.type;
      const lx = (sx + 2*mx + tx) / 4, ly = (sy + 2*my + ty) / 4;
      const bw = Math.max(46, lbl.length * 5.6 + 10);
      labelLayer.append(svgItem('rect', {x:lx - bw/2, y:ly - 9, width:bw, height:15, rx:4, fill:dark.matches?'#182231':'#ffffff', opacity:.92, stroke, 'stroke-width':.6}));
      labelLayer.append(svgItem('text', {x:lx, y:ly + 2, 'text-anchor':'middle', 'font-size':'9.5', 'font-weight':'650', fill:stroke}, lbl));
    }
    for (const n of nodes) {
      const [x, y] = pos.get(n.id);
      const fill = n.kind==='Stream' ? '#145aa2' : n.kind==='State' ? '#7b4bb7' : '#1f6e5c';
      nodeLayer.append(svgItem('rect', {x:x-36, y:y-15, width:72, height:30, rx:n.kind==='Stream'?14:7, fill, opacity:.96}));
      nodeLayer.append(svgItem('text', {x, y:y+4, 'text-anchor':'middle', 'font-size':'11', 'font-weight':'700', fill:'#ffffff'}, n.id.slice(0,11)));
    }
  }

  let boundsRevision = 0;
  function clearBounds(event) {
    ++boundsRevision;
    byId('wbBoundsResult').textContent = '';
    if (event?.target !== byId('wbBoundsComplete')) byId('wbBoundsComplete').checked = false;
  }

  function filterBoundsEdges() {
    const stream = value('wbBoundsStream');
    for (const o of byId('wbBoundsEdges').options) {
      o.hidden = o.disabled = Boolean(stream && o.dataset.stream && o.dataset.stream !== stream);
    }
  }

  function renderBounds(nodeOpts, edges) {
    clearBounds();
    const active = edges.filter(e => e.enabled);
    for (const id of ['wbBoundsStart', 'wbBoundsTarget']) {
      byId(id).replaceChildren(...nodeOpts.map(o => o.cloneNode(true)));
    }
    if (active.length) {
      byId('wbBoundsStart').value = active[0].from;
      byId('wbBoundsTarget').value = active[0].to;
    }
    byId('wbBoundsSteps').value = active[0]?.type || '';
    const types = new Set(edges.map(e => e.type));
    byId('wbBoundsTypes').replaceChildren(...Array.from(types, t => new Option(t, t)));
    const streams = new Set(active.map(e => e.stream_id).filter(Boolean));
    byId('wbBoundsStream').replaceChildren(new Option('Any single stream', ''), ...Array.from(streams, s => new Option(s, s)));
    byId('wbBoundsEdges').replaceChildren(...active.map(e => {
      const o = new Option([e.id, e.from + ' → ' + e.to, e.type, e.stream_id].filter(Boolean).join(' · '), e.id);
      o.dataset.stream = e.stream_id || '';
      return o;
    }));
    byId('wbBoundsCheck').disabled = !nodeOpts.length;
  }

  function renderWorkbench(proj) {
    wbProjection = proj;
    byId('wbRulesLabel').textContent = 'Axis Y: ' + proj.rules_pack.id + ' @ ' + proj.rules_pack.version;
    byId('wbDesc').textContent = proj.flow.description || 'Live state-transition graph projected orthogonally onto ' + proj.rules_pack.id + '.';
    const s = proj.summary;
    const chips = [
      ['Units', s.unit_count], ['Rules (Axis Y)', s.rule_count], ['Product Cells', s.cell_count],
      ['Cycles (*2..6)', s.cycle_count], ['Refuted', s.refuted_cells], ['Open', s.open_cells],
      ['Confirmed', s.confirmed_cells], ['Ambiguous', s.ambiguous_cells], ['Transitions', s.transition_count]
    ];
    byId('wbSummaryBar').replaceChildren(...chips.map(([k, v]) => {
      const c = create('span', '', 'chip'); c.append(create('span', k), create('strong', String(v))); return c;
    }));
    const compat = proj.compatibility;
    const compatBox = byId('wbCompatBanner');
    if (compat) {
      compatBox.hidden = false;
      compatBox.className = 'wb-compat c-' + compat.level;
      const lines = [];
      const top = create('div');
      const exactTag = compat.exact_anchor_count ? ' · ' + compat.exact_anchor_count + ' exact hit(s)' : '';
      const hiddenTag = proj.sphere_overlay?.hidden_fallback_count
        ? ' · ' + proj.sphere_overlay.hidden_fallback_count + ' unmapped hidden on 3D sphere'
        : '';
      top.append(create('strong', compat.level + ' '), create('span', '· Axis X role: ' + compat.manifest_role + ' ⊗ Axis Y: ' + proj.rules_pack.id + exactTag + hiddenTag));
      lines.push(top);
      if (compat.unmapped_anchors?.length) {
        const names = shortList(compat.unmapped_anchors.map(a => a.requested_anchor), 6);
        const props = (compat.proposed_mappings || []).slice(0, 2).map(p =>
          p.unit_id + ' → ' + p.candidates.map(c => c.mechanism_id + ' (' + c.score + ')').join(' / ')
        ).join(' ; ');
        lines.push(create('div', 'Unmapped anchors: ' + names + (props ? ' · Unverified proposals: ' + props : '')));
      }
      if (compat.unrecognized_edge_types?.length || compat.unrecognized_labels?.length) {
        lines.push(create('div', 'Preserved custom schema (no silent drop): labels='
          + JSON.stringify(compat.unrecognized_labels) + ', edges=' + JSON.stringify(compat.unrecognized_edge_types)));
      }
      if (compat.cycle_breaking_edges?.length) {
        const cuts = compat.cycle_breaking_edges.slice(0, 3).map(e => e.from + ' -[' + e.type + ']-> ' + e.to + ' (breaks ' + e.breaks_cycles + ')').join(' ; ');
        lines.push(create('div', 'L1 Min-cut cycle breakers: ' + cuts));
      }
      if (compat.unmapped_text_spans?.length) {
        lines.push(create('div', 'Unrecognized text-signal spans (' + compat.unmapped_text_spans.length + '): ' + compat.unmapped_text_spans[0].quote));
      }
      compatBox.replaceChildren(...lines);
    } else {
      compatBox.hidden = true;
    }

    // Apply schema-driven UI field labels, [Bracket] placeholders & custom relation datalist from :GraphManifest ui_schema
    const uiSchema = proj.ui_schema || {};
    if (uiSchema.node_id_placeholder) byId('wbNodeId').placeholder = uiSchema.node_id_placeholder;
    if (uiSchema.node_field_1) byId('wbLblNode1').textContent = uiSchema.node_field_1;
    if (uiSchema.node_field_1_placeholder) byId('wbNodeAmount').placeholder = uiSchema.node_field_1_placeholder;
    if (uiSchema.node_field_2) byId('wbLblNode2').textContent = uiSchema.node_field_2;
    if (uiSchema.node_field_2_placeholder) byId('wbNodePeriod').placeholder = uiSchema.node_field_2_placeholder;
    if (uiSchema.relation_placeholder) byId('wbEdgeType').placeholder = uiSchema.relation_placeholder;
    if (uiSchema.doc_label) byId('wbLblEdgeDoc').textContent = uiSchema.doc_label;
    if (uiSchema.doc_placeholder) byId('wbEdgeDoc').placeholder = uiSchema.doc_placeholder;
    if (uiSchema.stream_label) byId('wbLblEdgeStream').textContent = uiSchema.stream_label;
    if (uiSchema.stream_placeholder) byId('wbEdgeStream').placeholder = uiSchema.stream_placeholder;
    if (uiSchema.quote_label) byId('wbLblEdgeQuote').textContent = uiSchema.quote_label;
    if (uiSchema.quote_placeholder) byId('wbEdgeQuote').placeholder = uiSchema.quote_placeholder;
    const relList = uiSchema.relation_types || ['PAYS','SUBCONTRACTS_TO','SWEEPS_CASH_TO','CONTROLS','OWES_REFUND','TRANSITIONS_TO'];
    byId('wbEdgeTypeList').replaceChildren(...relList.map(r => { const o = create('option'); o.value = r; return o; }));
    const edgeTypeInput = byId('wbEdgeType');
    const graphRole = proj.flow?.graph_role || 'state_flow';
    if (graphRole === 'generic_external_graph' || graphRole === 'transposed_rules_to_flow') {
      if (!edgeTypeInput.value || edgeTypeInput.value === 'PAYS') edgeTypeInput.value = '';
    }
    renderFlowSvg(proj);
    const cycBox = byId('wbCycleAlert');
    const cycles = proj.topology.cycles || [];
    cycBox.hidden = !cycles.length;
    if (cycles.length) {
      cycBox.textContent = 'Relate Cypher *2..6 detected ' + cycles.length + ' cycle(s): '
        + cycles.map(c => c.nodes.join(' → ') + (c.cross_document ? ' [cross-document]' : '')).join(' ; ');
    }

    // Populate node & rule selectors
    const nodes = proj.flow.nodes || [];
    const nodeOpts = nodes.map(n => { const o = create('option', n.id + ' (' + n.kind + ')'); o.value = n.id; return o; });
    byId('wbEdgeFrom').replaceChildren(...nodeOpts.map(o => o.cloneNode(true)));
    byId('wbEdgeTo').replaceChildren(...nodeOpts.map(o => o.cloneNode(true)));
    if (nodes.length > 1) byId('wbEdgeTo').selectedIndex = 1;
    renderBounds(nodeOpts, proj.flow.edges || []);

    const mechOpts = [...(network?.nodes.values() || [])].map(m => { const o = create('option', m.id + ' · ' + m.name); o.value = m.id; return o; });
    byId('wbNodeAnchor').replaceChildren(...mechOpts);
    if (network?.nodes.has('B37a')) byId('wbNodeAnchor').value = 'B37a';

    const evSelect = byId('wbEvUnit');
    const localGroup = document.createElement('optgroup');
    localGroup.label = 'Local Unit (Orthogonal Isolation)';
    for (const u of proj.units || []) {
      const o = create('option', u.unit_id + ' · ' + u.label);
      o.value = 'unit:' + u.unit_id;
      localGroup.append(o);
    }
    const entityGroup = document.createElement('optgroup');
    entityGroup.label = 'Shared Entity (Graph Topology Broadcast)';
    for (const [eid, targets] of Object.entries(proj.entity_reachability || {})) {
      if (!targets.length) continue;
      const o = create('option', 'Entity ' + eid + ' (broadcasts → ' + targets.join(', ') + ')');
      o.value = 'entity:' + eid;
      entityGroup.append(o);
    }
    const ambOpt = create('option', '(Unscoped / Ambiguous quote)');
    ambOpt.value = '';
    evSelect.replaceChildren(localGroup, ...(entityGroup.children.length ? [entityGroup] : []), ambOpt);
    byId('wbEvRule').replaceChildren(...(proj.rules || []).map(r => {
      const o = create('option', r.from_id + ' → ' + r.to_id + ' (' + r.condition_id + ')');
      o.value = r.condition_id; return o;
    }));

    // Render edges with counterfactual ON/OFF switches
    byId('wbEdgeList').replaceChildren(...(proj.flow.edges || []).map(e => {
      const row = create('div', '', 'wb-item' + (e.enabled ? '' : ' is-off'));
      const left = create('div');
      left.append(create('code', e.from + ' -[' + e.type + ']-> ' + e.to),
        create('small', [e.doc_id, e.stream_id ? 'stream:' + e.stream_id : '', e.quote].filter(Boolean).join(' · ')));
      const btns = create('div', '', 'wb-actions');
      const tog = create('button', e.enabled ? 'Enabled (Click to Cut)' : 'Disabled (Restore)');
      tog.type = 'button';
      tog.addEventListener('click', () => runWbAction('/workbench/edge', {action:'toggle', id:e.id}));
      const del = create('button', '✕');
      del.type = 'button';
      del.title = 'Delete edge';
      del.addEventListener('click', () => runWbAction('/workbench/edge', {action:'delete', id:e.id}));
      btns.append(tog, del);
      row.append(left, btns);
      return row;
    }));

    // Render Orthogonal Product Matrix (prioritize exact matches, cycles & active states for huge sparse graphs)
    const allCells = proj.cells || [];
    const prioritizedCells = allCells.length > 48
      ? [
          ...allCells.filter(c => c.anchor_match === 'exact' || c.unit_kind === 'Cycle' || c.state !== 'OPEN'),
          ...allCells.filter(c => c.anchor_match !== 'exact' && c.unit_kind !== 'Cycle' && c.state === 'OPEN'),
        ]
      : allCells;
    const visibleCells = prioritizedCells.slice(0, 48);
    const matrixRows = visibleCells.map(cell => {
      const tr = create('tr');
      const tdU = create('td'); tdU.append(create('strong', cell.unit_id), create('div', cell.unit_kind));
      const tdR = create('td'); tdR.append(create('code', cell.rule_from + ' → ' + cell.rule_to), create('div', cell.condition_id));
      const tdS = create('td'); tdS.append(create('span', cell.state, 'wb-pill s-' + cell.state));
      if (cell.propagated_from?.length) tdS.append(create('div', '⇐ broadcast: ' + cell.propagated_from.join(', '), 'wb-bcast'));
      if (cell.anchor_match === 'fallback') tdS.append(create('div', 'fallback: ' + (cell.requested_anchor || 'unmapped'), 'wb-bcast'));
      const tdV = create('td'); tdV.append(create('div', cell.reason || cell.verdict));
      const td3 = create('td');
      const btn = create('button', '3D ↗');
      btn.type = 'button';
      btn.title = 'Focus this orthogonal product cell on the 3D sphere';
      btn.addEventListener('click', () => projectOntoSphere(cell.rule_to, cell.unit_id));
      td3.append(btn);
      tr.append(tdU, tdR, tdS, tdV, td3);
      return tr;
    });
    if (allCells.length > visibleCells.length) {
      const trMore = create('tr');
      const tdMore = create('td', 'Showing top ' + visibleCells.length + ' of ' + allCells.length + ' cells (exact hits, cycles & active transitions prioritized).');
      tdMore.colSpan = 5;
      trMore.append(tdMore);
      matrixRows.push(trMore);
    }
    byId('wbMatrixBody').replaceChildren(...matrixRows);

    // Render Composite Product Transitions
    const pts = proj.product_transitions || [];
    byId('wbTransList').replaceChildren(...(pts.length ? pts.map(pt => {
      const row = create('div', '', 'wb-item');
      row.append(create('code', pt.from_node + '  ⟹  ' + pt.to_node),
        create('small', pt.kind + ' · ' + pt.rule_edge + (pt.quote ? ' · ' + pt.quote : '')));
      return row;
    }) : [create('div', 'No transitions yet — apply per-unit evidence or close a cycle to emit PRODUCT_TRANSITION edges.', 'wb-item')]));

    // Render applied evidence items
    const evs = proj.flow.evidence || [];
    byId('wbEvList').replaceChildren(...evs.map(ev => {
      const row = create('div', '', 'wb-item');
      const left = create('div');
      left.append(create('code', (ev.unit_id || 'UNSCOPED') + ' · ' + ev.condition_id + ' [' + ev.status + ']'),
        create('small', ev.quote));
      const del = create('button', 'Remove');
      del.type = 'button';
      del.addEventListener('click', () => runWbAction('/workbench/evidence', {action:'delete', id:ev.id}));
      row.append(left, del);
      return row;
    }));

    if (activeNode) renderOrthogonalInspector(activeNode);
    renderSphereSoon();
  }

  async function refreshWorkbench() {
    if (!api) return;
    const proj = await api.wbState();
    renderWorkbench(proj);
  }

  async function runWbAction(path, payload) {
    const st = byId('wbStatus');
    st.textContent = 'Updating Relate graph…';
    try {
      const proj = await api.wbPost(path, payload);
      renderWorkbench(proj);
      st.textContent = '';
    } catch (err) {
      st.textContent = err.message;
    }
  }

  async function openWorkbench() {
    byId('reviewView').hidden = true;
    byId('graphExplorer').hidden = true;
    byId('workbenchView').hidden = false;
    await refreshWorkbench();
    byId('wbTitle').focus({preventScroll:true});
  }

  function projectOntoSphere(mechId, satId = null) {
    focusedSatId = satId;
    const target = (mechId && network?.nodes.has(mechId)) ? mechId : (activeNode || graphData?.main?.to);
    openExplorer(target, byId('wbProjectSphere'));
    setSphereFiber(true);
    setGraphView(true);
    if (target) {
      inspectNode(target);
      centerOnSphere(target);
    }
  }

  async function downloadRl(kind, filename) {
    const st = byId('wbStatus');
    st.textContent = 'Exporting ' + filename + '…';
    try {
      const res = await fetch(api.wbExportUrl(kind), {cache:'no-store', headers:api.wbPackHeader()});
      if (!res.ok) throw new Error('Export failed.');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.append(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
      st.textContent = 'Exported ' + filename + ' (' + blob.size + ' bytes)';
    } catch (err) {
      st.textContent = err.message;
    }
  }

  byId('openWorkbenchFromGraph').addEventListener('click', openWorkbench);
  byId('openWorkbenchFromReview').addEventListener('click', openWorkbench);
  byId('sendReviewToWorkbench').addEventListener('click', async () => {
    if (!lastReviewResult) return openWorkbench();
    const st = byId('wbStatus');
    byId('reviewView').hidden = true;
    byId('graphExplorer').hidden = true;
    byId('workbenchView').hidden = false;
    st.textContent = 'Converting contract review into flow.rl…';
    try {
      const proj = await api.wbPost('/workbench/from_review', {review:lastReviewResult, text:contractText.value || ''});
      renderWorkbench(proj);
      st.textContent = 'Loaded contract review into live flow.rl — click Project onto 3D Sphere ↗ to view fiber bundle.';
    } catch (err) {
      st.textContent = err.message;
    }
    byId('wbTitle').focus({preventScroll:true});
  });
  byId('inspectorJumpWorkbench').addEventListener('click', openWorkbench);
  byId('wbBackGraph').addEventListener('click', () => openExplorer(activeNode, byId('wbBackGraph')));
  byId('wbBackReview').addEventListener('click', () => {
    byId('workbenchView').hidden = true;
    byId('graphExplorer').hidden = true;
    byId('reviewView').hidden = false;
    renderGraph(false);
  });
  byId('wbProjectSphere').addEventListener('click', () => {
    const sats = wbProjection?.sphere_overlay?.satellites || [];
    const bestSat = sats.find(s => s.anchor_match === 'exact') || sats[0];
    const bestCell = (wbProjection?.cells || []).find(c => c.anchor_match === 'exact' || c.unit_kind === 'Cycle') || wbProjection?.cells?.[0];
    const firstMech = bestSat?.anchor_mechanism || bestCell?.rule_to || activeNode;
    projectOntoSphere(firstMech, bestSat?.id || bestCell?.unit_id || null);
  });
  byId('toggleSphereFiber').addEventListener('click', async () => {
    if (!showSphereFiber && !wbProjection) await refreshWorkbench();
    setSphereFiber(!showSphereFiber);
  });
  root.querySelectorAll('[data-wb-preset]').forEach(btn =>
    btn.addEventListener('click', () => runWbAction('/workbench/preset', {preset:btn.dataset.wbPreset})));
  byId('wbBoundsStream').addEventListener('change', filterBoundsEdges);
  byId('wbBoundsForm').addEventListener('input', clearBounds);
  byId('wbBoundsForm').addEventListener('change', clearBounds);
  byId('wbBoundsForm').addEventListener('submit', async e => {
    e.preventDefault();
    const revision = ++boundsRevision;
    const result = byId('wbBoundsResult');
    result.textContent = 'Checking…';
    try {
      const r = await api.wbPost('/workbench/path_bounds', {
        start:value('wbBoundsStart'), target:value('wbBoundsTarget'),
        steps:value('wbBoundsSteps').split(',').map(s => s.trim()),
        uncertain_edge_ids:[...byId('wbBoundsEdges').selectedOptions].filter(o => !o.disabled).map(o => o.value),
        stream_id:value('wbBoundsStream'), complete:byId('wbBoundsComplete').checked
      });
      if (revision !== boundsRevision) return;
      result.textContent = [
        r.status + ' · lower ' + r.lower + ' · upper ' + r.upper, r.reason,
        r.witness.length && 'Witness edges · ' + r.witness.join(' → '),
        r.residual_edge_ids.length && 'Review edges · ' + r.residual_edge_ids.join(', ')
      ].filter(Boolean).join('\n');
    } catch (err) {
      if (revision === boundsRevision) result.textContent = err.message;
    }
  });
  byId('wbNodeForm').addEventListener('submit', e => {
    e.preventDefault();
    const err = byId('wbNodeError');
    const nid = value('wbNodeId').trim();
    if (!nid) {
      err.textContent = 'Please enter a Node ID.';
      byId('wbNodeId').focus();
      return;
    }
    err.textContent = '';
    runWbAction('/workbench/node', {
      id:nid, kind:value('wbNodeKind'), label:value('wbNodeLabel') || nid,
      amount:value('wbNodeAmount'), period:value('wbNodePeriod'), anchor_mechanism:value('wbNodeAnchor')
    });
    e.currentTarget.reset();
  });
  byId('wbEdgeForm').addEventListener('submit', e => {
    e.preventDefault();
    const err = byId('wbEdgeError');
    const rel = value('wbEdgeType').trim();
    if (!rel || (rel.startsWith('[') && rel.endsWith(']'))) {
      err.textContent = 'Please enter or select a relation type (e.g. PAYS, CALLS, EVOLVES_TO).';
      byId('wbEdgeType').focus();
      return;
    }
    err.textContent = '';
    runWbAction('/workbench/edge', {
      from:value('wbEdgeFrom'), to:value('wbEdgeTo'), type:rel,
      doc_id:value('wbEdgeDoc'), stream_id:value('wbEdgeStream'), quote:value('wbEdgeQuote')
    });
    byId('wbEdgeQuote').value = '';
  });
  byId('wbEdgeType').addEventListener('input', () => { byId('wbEdgeError').textContent = ''; });
  byId('wbNodeId').addEventListener('input', () => { byId('wbNodeError').textContent = ''; });
  byId('wbEvidenceForm').addEventListener('submit', e => {
    e.preventDefault();
    if (!value('wbEvQuote').trim()) {
      byId('wbStatus').textContent = 'Please enter an evidence quote before applying a transition.';
      byId('wbEvQuote').focus();
      return;
    }
    const rawTarget = value('wbEvUnit');
    let uid = '', scopeMode = 'unscoped';
    if (rawTarget.startsWith('entity:')) {
      uid = rawTarget.slice(7);
      scopeMode = 'entity_broadcast';
    } else if (rawTarget.startsWith('unit:')) {
      uid = rawTarget.slice(5);
      scopeMode = 'explicit';
    }
    runWbAction('/workbench/evidence', {
      unit_id:uid, condition_id:value('wbEvRule'), status:value('wbEvStatus'),
      quote:value('wbEvQuote'), scope_mode:scopeMode
    });
    byId('wbEvQuote').value = '';
  });
  byId('wbQuickConfirmC2').addEventListener('click', () => {
    const cid = wbProjection?.rules?.[0]?.condition_id || 'nominal_counterparty_controls_nothing';
    runWbAction('/workbench/evidence', {
      unit_id:'C2', condition_id:cid, status:'confirmed', scope_mode:'explicit',
      quote:'For C2, intermediary E holds exclusive signing authority over the payout account and Subsidiary B has no refund control.'
    });
  });
  byId('wbQuickBroadcastD1').addEventListener('click', () => {
    const cid = wbProjection?.rules?.[0]?.condition_id || 'nominal_counterparty_controls_nothing';
    runWbAction('/workbench/evidence', {
      unit_id:'D1', condition_id:cid, status:'confirmed', scope_mode:'entity_broadcast',
      quote:'Branch D1 payout accounts are controlled exclusively outside Subsidiary B, blocking refund authority on all streams to D1.'
    });
  });
  byId('wbQuickBroadcastE').addEventListener('click', () => {
    const cid = wbProjection?.rules?.[0]?.condition_id || 'nominal_counterparty_controls_nothing';
    runWbAction('/workbench/evidence', {
      unit_id:'E', condition_id:cid, status:'confirmed', scope_mode:'entity_broadcast',
      quote:'Intermediary E dispatch subsidiary bank account is frozen and exclusively controlled outside Subsidiary B across all batches.'
    });
  });
  byId('wbQuickAmbig').addEventListener('click', () => {
    const cid = wbProjection?.rules?.[0]?.condition_id || 'nominal_counterparty_controls_nothing';
    runWbAction('/workbench/evidence', {
      unit_id:'', condition_id:cid, status:'refuted', scope_mode:'ambiguous',
      quote:'Signed authorization covers either C1 or C2 without naming which tranche.'
    });
  });
  byId('wbClearEv').addEventListener('click', () => runWbAction('/workbench/evidence', {action:'clear'}));
  byId('wbExportFlow').addEventListener('click', () => downloadRl('flow.rl', 'structmem-flow.rl'));
  byId('wbExportRules').addEventListener('click', () => downloadRl('rules.rl', 'structmem-rules-' + (currentPack?.id || 'pack') + '.rl'));
  byId('wbExportProduct').addEventListener('click', () => downloadRl('product.rl', 'structmem-orthogonal-product.rl'));
  let pendingImportAxis = '';
  const triggerRlImport = (axis = '') => {
    pendingImportAxis = axis;
    byId('wbImportInput').click();
  };
  byId('wbImportBtn').addEventListener('click', () => triggerRlImport(''));
  byId('wbTransposeXBtn').addEventListener('click', () => triggerRlImport('x'));
  byId('wbTransposeYBtn').addEventListener('click', () => triggerRlImport('y'));
  byId('wbImportInput').addEventListener('change', async e => {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    const forceAxis = pendingImportAxis;
    pendingImportAxis = '';
    if (!file) return;
    const st = byId('wbStatus');
    const pst = byId('packStatus');
    st.textContent = (forceAxis ? 'Transposing ' : 'Importing ') + file.name + '…';
    pst.textContent = st.textContent;
    try {
      const res = await api.wbUploadRl(file, forceAxis);
      if (res.registered_pack) {
        const key = addPackOption(res.registered_pack);
        packChoice.value = key;
        await loadPack(key);
        const tag = res.import?.transposed ? 'Transposed onto Axis Y (shadow rules.rl): ' : 'Loaded Axis Y rules.rl: ';
        const msg = tag + file.name + ' (' + res.import.mechanism_count + ' mechanisms)';
        st.textContent = msg;
        pst.textContent = msg;
      } else {
        byId('reviewView').hidden = true;
        byId('graphExplorer').hidden = true;
        byId('workbenchView').hidden = false;
        renderWorkbench(res.projection);
        const tag = res.import?.transposed ? 'Transposed onto Axis X: ' : 'Imported ' + res.import.imported_role + ' from ';
        const msg = tag + file.name + ' (' + res.import.node_count + ' nodes, ' + res.import.edge_count + ' edges)';
        st.textContent = msg;
        pst.textContent = '';
      }
    } catch (err) {
      st.textContent = err.message;
      pst.textContent = err.message;
    }
  });

  makeTransport().packs().then(info=>{
    info.packs.forEach(addPackOption);
    filePicker.hidden=false;
    packChoice.value=info.default;
    return loadPack(info.default);
  }).catch(error=>{byId('packStatus').textContent=error.message;});

})();
</script>

</body>
</html>"""


def graph_overview(service: StructMemService) -> dict:
    store = service.store
    nodes = store.list_mechanisms()
    domains = {
        row["id"]: {key: row[key] for key in ("domain_id", "domain_name") if row[key]}
        for row in store._rows(
            "MATCH (m:Mechanism) RETURN m.id AS id, m.domain_id AS domain_id, m.domain_name AS domain_name"
        )
        if row["domain_id"]
    }
    for node in nodes:
        node.update(domains.get(node["id"], {}))
    edges = store._rows(
        """
        MATCH (a:Mechanism)-[r]->(b:Mechanism)
        WHERE type(r) IN ['CONFUSABLE_WITH', 'EVOLVES_TO']
        RETURN a.id AS source, b.id AS target, type(r) AS label,
               r.trigger AS trigger, r.evidence_note AS evidence,
               r.separator_question AS distinction
        ORDER BY a.id, type(r), b.id
        """
    )
    return {"nodes": nodes, "edges": [{"from": edge.pop("source"), "to": edge.pop("target"), **edge} for edge in edges]}


def contract_example(path: str) -> bytes | None:
    samples = Path(ROOT) / "data"
    if path == "/review_prepayment/example":
        return (samples / "demo_prepayment_en_split.txt").read_bytes()
    if path == "/review_prepayment/example?case=partial":
        return (samples / "demo_prepayment_en_partial.txt").read_bytes()
    if path == "/review_prepayment/example?case=safe":
        return (samples / "real_cases" / "en-sec-miltenyi-bellicum.txt").read_bytes()
    if path == "/review_prepayment/example?case=azul":
        return (samples / "real_cases" / "ablation" / "real-ablation-05-azul-atr-blank-lc-negative.full.txt").read_bytes()
    if path == "/review_prepayment/example?case=guarantee":
        # Verbatim public clauses, limited to the text needed for this review.
        source = (samples / "real_cases" / "fujian-350001-fjxfzb-gk-2026017.txt").read_text(encoding="utf-8")
        clauses = (
            "乙方（全称）：福建天健生物科技有限公司",
            "4.5 甲方应当根据合同约定及时向乙方支付合同价款，不得以内部人员变更、履行内部付款流程等为由，拒绝或迟延支付",
            "4.2 甲方有权要求乙方按时提交各阶段有关安排计划，并有权定期核对乙方提供货物数量、规格、质量等内容",
            "金额80%的预付款保证金",
        )
        if not all(clause in source for clause in clauses):
            raise ValueError("The public guarantee sample no longer matches the original clauses.")
        return "\n\n".join(clauses).encode("utf-8")
    return None


def choose_graph_file() -> Path | None:
    import tkinter
    from tkinter import filedialog

    window = tkinter.Tk()
    try:
        window.withdraw()
        window.attributes("-topmost", True)
        picked = filedialog.askopenfilename(
            parent=window,
            title="Open a Neo4j Relate graph",
            filetypes=[("Relate graph", "*.rl")],
        )
        return Path(picked).resolve() if picked else None
    finally:
        window.destroy()


def verify_graph_file(path: Path) -> None:
    import relate

    if path.suffix.lower() != ".rl" or not path.is_file():
        raise ValueError("Choose an existing .rl file.")
    # The regular service can seed an empty file. Check the selection read-only
    # before handing it to that service so browsing never converts another file.
    with closing(relate.connect(str(path), read_only=True)) as database:
        rows = database.execute("MATCH (m:Mechanism) RETURN count(m) AS n").fetchall()
        if not rows or not rows[0]["n"]:
            raise ValueError("The file does not contain a StructMem mechanism graph.")


def make_handler(
    service: StructMemService,
    extra_services: tuple[StructMemService, ...] = (),
    *,
    open_existing: Callable[[Path], StructMemService] | None = None,
    workbench: StateFlowWorkbench | None = None,
):
    default_service = service
    services = {service.store.pack["id"]: service for service in (default_service, *extra_services)}
    if len(services) != 1 + len(extra_services):
        raise ValueError("Registered stores must have distinct pack IDs.")
    filenames: dict[str, str] = {}
    wb = workbench if workbench is not None else StateFlowWorkbench()
    uploaded_rule_dir: Path | None = None

    def ensure_upload_dir() -> Path:
        nonlocal uploaded_rule_dir
        if uploaded_rule_dir is None:
            uploaded_rule_dir = Path(tempfile.mkdtemp(prefix="structmem-uploaded-rl-"))
            atexit.register(shutil.rmtree, uploaded_rule_dir, True)
        return uploaded_rule_dir

    def pack_entry(key: str) -> dict:
        return {**services[key].store.pack, "key": key, **({"filename": filenames[key]} if key in filenames else {})}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra_headers: dict[str, str] | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Vary", PACK_HEADER)
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, response):
            return self._send(code, json.dumps(response, ensure_ascii=False).encode("utf-8"))

        def _service(self) -> StructMemService | None:
            pack = self.headers.get(PACK_HEADER)
            if pack is None:
                return default_service
            service = services.get(pack)
            if service is None:
                self._json(404, {"error": "Unknown mechanism pack."})
            return service

        def _open_file(self):
            if open_existing is None:
                return self._json(404, {"error": "The system file picker is unavailable."})
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if (not ip_address(self.client_address[0]).is_loopback
                    or not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host, re.I)
                    or (origin is not None and origin != f"http://{host}")
                    or self.headers.get(PICKER_HEADER) != "1"):
                return self._json(403, {"error": "Open a file from the local StructMem page."})
            try:
                path = choose_graph_file()
            except Exception:
                return self._json(503, {"error": "The host could not open a system file picker."})
            if path is None:
                return self._json(200, {"pack": None})
            try:
                for key, registered in services.items():
                    current = registered.store.db_path
                    if current != ":memory:" and Path(current).resolve() == path:
                        return self._json(200, {"pack": pack_entry(key)})
                verify_graph_file(path)
                opened = open_existing(path)
            except Exception:
                return self._json(422, {"error": "Could not open this file as a StructMem .rl graph."})
            key = f"opened-{len(filenames) + 1}"
            while key in services:
                key += "-file"
            services[key] = opened
            filenames[key] = path.name
            return self._json(200, {"pack": pack_entry(key)})

        def do_GET(self):
            if self.path == "/":
                return self._send(200, HTML_UI.encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/graph/packs":
                return self._json(200, {
                    "default": default_service.store.pack["id"],
                    "packs": [pack_entry(key) for key in services],
                    "file_picker": open_existing is not None,
                })
            service = self._service()
            if service is None:
                return
            if self.path.startswith("/review_prepayment/example"):
                try:
                    example = contract_example(self.path)
                except (OSError, ValueError):
                    return self._json(404, {"error": "The contract example is unavailable."})
                if example is not None:
                    return self._send(200, example, "text/plain; charset=utf-8")
            if self.path == "/health":
                return self._send(
                    200,
                    json.dumps({"status": "ok", "db_path": service.store.db_path, "user_id": service.store.user_id,
                                "mechanism_pack": service.store.pack}).encode("utf-8"),
                )
            if self.path == "/graph/stats":
                return self._send(200, json.dumps(service.store.stats(), ensure_ascii=False).encode("utf-8"))
            if self.path == "/graph/overview":
                return self._json(200, graph_overview(service))
            if self.path == "/memories":
                return self._send(200, json.dumps(service.store.list_memories(), ensure_ascii=False).encode("utf-8"))
            if self.path == "/workbench/state":
                return self._json(200, wb.project_onto_rules(service.store))
            if self.path == "/workbench/export/flow.rl":
                data = wb.export_flow_rl_bytes()
                return self._send(200, data, "application/octet-stream", {
                    "Content-Disposition": 'attachment; filename="structmem-flow.rl"',
                })
            if self.path == "/workbench/export/rules.rl":
                data = wb.export_rules_rl_bytes(service.store)
                safe_pack = re.sub(r"[^A-Za-z0-9._\-]", "_", service.store.pack.get("id", "rules"))
                return self._send(200, data, "application/octet-stream", {
                    "Content-Disposition": f'attachment; filename="structmem-rules-{safe_pack}.rl"',
                })
            if self.path == "/workbench/export/product.rl":
                data = wb.export_product_rl_bytes(service.store)
                return self._send(200, data, "application/octet-stream", {
                    "Content-Disposition": 'attachment; filename="structmem-orthogonal-product.rl"',
                })
            return self._send(404, json.dumps({"error": "not_found"}).encode("utf-8"))

        def do_POST(self):
            if self.path == "/graph/open-file":
                return self._open_file()
            service = self._service()
            if service is None:
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._json(400, {"error": "Invalid Content-Length."})
            if length < 0:
                return self._json(400, {"error": "Invalid Content-Length."})
            if self.path == "/workbench/import_rl":
                if length == 0 or length > 20 * 1024 * 1024:
                    return self._json(400, {"error": "Uploaded .rl must be between 1 byte and 20 MB."})
                raw_payload = self.rfile.read(length)
                ctype = (self.headers.get("Content-Type") or "").lower()
                filename = Path(self.headers.get("X-Filename") or "uploaded.rl").name
                force_axis = (self.headers.get("X-Force-Axis") or "").strip().lower()
                if "application/json" in ctype:
                    try:
                        parsed = json.loads(raw_payload.decode("utf-8"))
                        filename = Path(str(parsed.get("filename") or filename)).name
                        force_axis = str(parsed.get("force_axis") or force_axis).strip().lower()
                        raw_bytes = base64.b64decode(str(parsed.get("base64") or ""), validate=True)
                    except Exception as exc:
                        return self._json(400, {"error": f"Invalid base64 .rl payload: {exc}"})
                else:
                    raw_bytes = raw_payload
                registered_pack = None
                if force_axis == "y":
                    try:
                        rules_bytes, meta = StateFlowWorkbench.transpose_to_rules_rl_bytes(raw_bytes, filename=filename)
                    except ValueError as exc:
                        return self._json(422, {"error": str(exc)})
                    info = {
                        "imported_role": "mechanism_rules",
                        "filename": filename,
                        "mechanism_count": meta["mechanism_count"],
                        "transposed": meta.get("transposed", True),
                    }
                    raw_bytes = rules_bytes
                else:
                    try:
                        info = wb.import_rl_bytes(raw_bytes, filename=filename, force_axis=(force_axis or None))
                    except ValueError as exc:
                        return self._json(422, {"error": str(exc)})
                if info["imported_role"] == "mechanism_rules":
                    key = f"uploaded-{len(filenames) + 1}"
                    while key in services:
                        key += "-rl"
                    dest = ensure_upload_dir() / f"{key}.rl"
                    dest.write_bytes(raw_bytes)
                    try:
                        verify_graph_file(dest)
                        opened = open_existing(dest) if open_existing is not None else StructMemService(db_path=str(dest), mechanism_pack=None)
                        services[key] = opened
                        filenames[key] = ("dual-" + filename) if info.get("transposed") else filename
                        registered_pack = pack_entry(key)
                        service = opened
                    except Exception as exc:
                        return self._json(422, {"error": f"Uploaded mechanism pack could not be opened: {exc}"})
                return self._json(200, {
                    "import": info,
                    "registered_pack": registered_pack,
                    "projection": wb.project_onto_rules(service.store),
                })
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except (ValueError, RecursionError) as e:
                return self._send(400, json.dumps({"error": f"invalid_json: {e}"}).encode("utf-8"))

            if self.path == "/review_prepayment":
                text = body.get("text") if isinstance(body, dict) else None
                if not isinstance(text, str) or not text.strip():
                    return self._send(400, b'{"error":"Enter contract text to review."}')
                evidence = body.get("condition_evidence")
                if evidence is not None and not isinstance(evidence, dict):
                    return self._json(400, {"error": "Condition evidence must be a JSON object."})
                try:
                    res = english_review(review_prepayment(service.store, text, condition_evidence=evidence))
                except ValueError as exc:
                    return self._send(422, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"))
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if not isinstance(body, dict):
                return self._json(400, {"error": "The JSON body must be an object."})

            if self.path == "/add":
                res = service.add(body)
                code = 200 if res["status"] in ("stored", "duplicate", "pending_candidate") else 422
                return self._send(code, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/search":
                hops = body.get("max_next_hops")
                try:
                    max_next_hops = 3 if hops is None else int(hops)
                    if isinstance(hops, bool) or (isinstance(hops, float) and hops != max_next_hops) or max_next_hops < 0:
                        raise ValueError
                except (TypeError, ValueError, OverflowError):
                    return self._json(400, {"error": "max_next_hops must be a non-negative integer."})
                axiom_inputs = body.get("axiom_inputs")
                if axiom_inputs is not None and not isinstance(axiom_inputs, dict):
                    return self._json(400, {"error": "axiom_inputs must be a JSON object."})
                res = service.search(
                    query=str(body.get("query") or ""),
                    mechanism_id=body.get("mechanism_id"),
                    axiom_inputs=axiom_inputs,
                    input_source=str(body.get("input_source") or "http://search"),
                    target_tier=str(body.get("target_tier") or "strong"),
                    max_next_hops=max_next_hops,
                    condition_evidence=body.get("condition_evidence"),
                    axiom_id=body.get("axiom_id"),
                )
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/verify":
                slots = body.get("slots")
                if slots is not None and not isinstance(slots, dict):
                    return self._json(400, {"error": "slots must be a JSON object."})
                res = service.verify(
                    rule_id=str(body.get("rule_id") or "B75"),
                    slots=slots,
                    input_source=str(body.get("input_source") or "http://verify"),
                )
                return self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"))

            if self.path == "/workbench/path_bounds":
                try:
                    return self._json(200, wb.path_bounds(**body))
                except (ValueError, TypeError) as exc:
                    return self._json(400, {"error": str(exc)})

            if self.path == "/workbench/preset":
                try:
                    wb.load_preset(str(body.get("preset") or "multistream"))
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
                return self._json(200, wb.project_onto_rules(service.store))

            if self.path == "/workbench/node":
                try:
                    if body.get("action") == "delete":
                        wb.delete_node(str(body.get("id") or ""))
                    else:
                        wb.upsert_node(body)
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
                return self._json(200, wb.project_onto_rules(service.store))

            if self.path == "/workbench/edge":
                try:
                    action = body.get("action")
                    if action == "delete":
                        wb.delete_edge(str(body.get("id") or ""))
                    elif action == "toggle":
                        wb.toggle_edge(str(body.get("id") or ""), body.get("enabled"))
                    else:
                        wb.upsert_edge(body)
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
                return self._json(200, wb.project_onto_rules(service.store))

            if self.path == "/workbench/evidence":
                try:
                    action = body.get("action")
                    if action == "delete":
                        wb.delete_evidence(str(body.get("id") or ""))
                    elif action == "clear":
                        wb.clear_evidence()
                    else:
                        wb.add_evidence(body)
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
                return self._json(200, wb.project_onto_rules(service.store))

            if self.path == "/workbench/from_review":
                text = body.get("text")
                review_obj = body.get("review")
                if not isinstance(review_obj, dict):
                    if not isinstance(text, str) or not text.strip():
                        return self._json(400, {"error": "Provide contract text or a review object."})
                    evidence = body.get("condition_evidence")
                    if evidence is not None and not isinstance(evidence, dict):
                        return self._json(400, {"error": "Condition evidence must be a JSON object."})
                    try:
                        review_obj = english_review(review_prepayment(service.store, text, condition_evidence=evidence))
                    except ValueError as exc:
                        return self._json(422, {"error": str(exc)})
                wb.load_from_contract_review(review_obj, str(text or ""))
                return self._json(200, wb.project_onto_rules(service.store))

            if self.path == "/workbench/from_documents":
                docs = body.get("documents")
                if not isinstance(docs, list) or not docs:
                    return self._json(400, {"error": "Provide a non-empty 'documents' list of {doc_id, text}."})
                wb.load_from_documents(docs, name=str(body.get("name") or "Multi-Document Extracted flow.rl"))
                return self._json(200, wb.project_onto_rules(service.store))

            return self._send(404, json.dumps({"error": "not_found"}).encode("utf-8"))

        def log_message(self, fmt, *args):
            pass

    return Handler


def main() -> None:
    load_dotenv(os.path.join(ROOT, ".env"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default=os.environ.get("RELATE_DB_PATH"))
    ap.add_argument("--user", default="local-user")
    ap.add_argument("--pack", help="Seed package name or JSON path. Brand-new default store uses project-decisions.")
    ap.add_argument("--demo-packs", action="store_true", help="Serve both bundled demo packs with an in-page selector.")
    ap.add_argument("--demo-seed", action="store_true", help="Preload clearly labeled synthetic demo memories")
    ap.add_argument("--lean", action="store_true", help="Run Lean for numeric audit requests with no cached witness")
    args = ap.parse_args()

    llm = OpenAICompatClient(cache_dir=os.path.join(ROOT, ".cache"))
    db_name = "user_memory" if args.pack == "public-demo" else Path(args.pack or "project_decisions").stem
    db_path = args.db or os.path.join(ROOT, db_name + ".rl")
    pack = args.pack or ("project-decisions" if not os.path.exists(db_path) else None)

    with ExitStack() as stack:
        def open_store(path: str, seed: str | None) -> StructMemService:
            service = StructMemService(
                db_path=path, user_id=args.user, include_synthetic_demo=args.demo_seed or args.demo_packs,
                llm=llm, run_lean=args.lean, mechanism_pack=seed,
            )
            stack.callback(service.close)
            return service

        svc = open_store(db_path, pack)
        extra = []
        if args.demo_packs:
            if svc.store.pack["id"] not in DEMO_PACKS:
                ap.error("--demo-packs requires project-decisions or analogy-smokescreen as the primary pack.")
            for name in DEMO_PACKS:
                if name != svc.store.pack["id"]:
                    other = db_path if db_path == ":memory:" else str(Path(db_path).with_name(f"demo-{name}.rl"))
                    extra.append(open_store(other, name))

        # Relate connections are thread-affine. Open and serve each store on this thread.
        srv = stack.enter_context(HTTPServer(
            (args.host, args.port),
            make_handler(svc, tuple(extra), open_existing=lambda path: open_store(str(path), None)),
        ))
        print(f"StructMem on Relate listening at http://{args.host}:{srv.server_port} "
              f"(pack={svc.store.pack['id']}, demo-packs={args.demo_packs}, llm={llm.enabled})", flush=True)
        srv.serve_forever()


if __name__ == "__main__":
    main()
