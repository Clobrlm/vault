"""Clobr Vault v2.0.0 — Dark Minimalist Local Desktop UI."""
from __future__ import annotations

VAULT_DESKTOP_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Clobr Vault v2.0 &middot; Smart File &amp; Photo Organizer</title>
  <style>
    :root, html[data-theme="dark"] {
      --bg-canvas: #0A0C10;
      --bg-surface: #11141B;
      --bg-elevated: #171B24;
      --bg-input: #0D1016;
      --border-subtle: rgba(255,255,255,0.08);
      --border-strong: rgba(59,130,246,0.45);
      --text-primary: #ECEFF4;
      --text-secondary: #9AA4B2;
      --text-muted: #697586;
      --accent-primary: #3B82F6;
      --status-ok: #22C55E;
      --status-warn: #F59E0B;
      --status-err: #EF4444;
    }
    html[data-theme="light"] {
      --bg-canvas: #F5F4EF;
      --bg-surface: #FFFFFF;
      --bg-elevated: #F9F8F4;
      --bg-input: #EFECE4;
      --border-subtle: rgba(24,24,23,0.11);
      --border-strong: rgba(37,99,235,0.45);
      --text-primary: #191918;
      --text-secondary: #4A4843;
      --text-muted: #78756E;
      --accent-primary: #2563EB;
      --status-ok: #16A34A;
      --status-warn: #D97706;
      --status-err: #DC2626;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg-canvas);
      color: var(--text-primary);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, system-ui, sans-serif;
      font-size: 13.5px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }
    .tnum, code, td, th { font-variant-numeric: tabular-nums lining-nums; }
    header.topbar {
      height: 52px;
      padding: 0 20px;
      background: var(--bg-surface);
      border-bottom: 1px solid var(--border-subtle);
      display: flex;
      align-items: center;
      justify-content: space-between;
      position: sticky;
      top: 0;
      z-index: 50;
      gap: 12px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 9px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .dot-ok {
      width: 8px;
      height: 8px;
      border-radius: 99px;
      background: var(--status-ok);
    }
    .tabs { display: flex; gap: 4px; flex-wrap: wrap; }
    .tab-btn {
      height: 32px;
      padding: 0 13px;
      border-radius: 6px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-secondary);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    .tab-btn:hover { color: var(--text-primary); background: var(--bg-elevated); }
    .tab-btn.active {
      color: var(--text-primary);
      background: var(--bg-elevated);
      border-color: var(--border-subtle);
    }
    .top-right { display: flex; align-items: center; gap: 8px; }
    .lat-pill {
      font-size: 11.2px;
      color: var(--text-secondary);
      padding: 3px 8px;
      border-radius: 5px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-input);
    }
    .shell { max-width: 1220px; margin: 0 auto; padding: 20px 20px 64px; }
    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      padding: 16px 18px;
      margin-bottom: 16px;
    }
    .card h2 { margin: 0 0 6px; font-size: 15.5px; font-weight: 650; }
    .sub { color: var(--text-secondary); font-size: 12.5px; margin-bottom: 14px; }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .kpi {
      background: var(--bg-elevated);
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      padding: 13px 15px;
    }
    .kpi-lbl { font-size: 11.3px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-val { font-size: 22px; font-weight: 700; margin-top: 4px; }
    .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 10px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-bottom: 12px; }
    label.lbl { display: block; font-size: 11.8px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 600; }
    .inp, select.inp {
      height: 34px;
      padding: 0 10px;
      border-radius: 6px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-input);
      color: var(--text-primary);
      font-size: 13px;
      width: 100%;
    }
    .inp:focus { outline: none; border-color: var(--accent-primary); }
    .btn {
      height: 34px;
      padding: 0 13px;
      border-radius: 6px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-elevated);
      color: var(--text-primary);
      font-size: 12.6px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }
    .btn:hover { border-color: var(--text-muted); }
    .btn.pri { background: var(--accent-primary); border-color: var(--accent-primary); color: #FFFFFF; }
    .btn.ok { background: var(--status-ok); border-color: var(--status-ok); color: #06130B; }
    .btn.warn { border-color: var(--status-warn); color: var(--status-warn); }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .chk-row { display: flex; gap: 16px; flex-wrap: wrap; margin: 10px 0 14px; font-size: 12.6px; color: var(--text-secondary); }
    .chk-row label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border-subtle); }
    th { color: var(--text-secondary); font-weight: 600; font-size: 11.5px; text-transform: uppercase; }
    .bar-track { height: 7px; background: var(--bg-input); border-radius: 4px; overflow: hidden; width: 130px; }
    .bar-fill { height: 100%; background: var(--accent-primary); }
    .badge {
      display: inline-block;
      padding: 2px 7px;
      border-radius: 4px;
      font-size: 11px;
      font-weight: 600;
      border: 1px solid var(--border-subtle);
      background: var(--bg-elevated);
    }
    .badge.err { color: var(--status-err); }
    .badge.ok { color: var(--status-ok); }
    .badge.warn { color: var(--status-warn); }
    .panel { display: none; }
    .panel.active { display: block; }
    .status-line { font-size: 12.5px; color: var(--text-secondary); margin-top: 8px; }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span class="dot-ok"></span>
      <span>CLOBR VAULT</span>
      <span style="font-size:11.5px;color:var(--text-secondary);font-weight:500">v2.0 &middot; Local Mac &amp; PC Organizer</span>
    </div>
    <nav class="tabs" id="nav-tabs">
      <button type="button" class="tab-btn active" data-tab="smart">Smart Sort &amp; Clean</button>
      <button type="button" class="tab-btn" data-tab="search">Search &amp; OCR</button>
      <button type="button" class="tab-btn" data-tab="overview">Vault Overview</button>
      <button type="button" class="tab-btn" data-tab="backup">USB-C Snapshot</button>
    </nav>
    <div class="top-right">
      <span class="lat-pill tnum" id="lat-badge">Local 127.0.0.1</span>
      <button type="button" class="btn" id="btn-theme" style="height:30px;padding:0 10px">Theme</button>
      <button type="button" class="btn" id="btn-quit" style="height:30px;padding:0 10px">Quit</button>
    </div>
  </header>

  <main class="shell">
    <section id="panel-smart" class="panel active">
      <div class="card">
        <h2>Smart Drive &amp; Photo Organizer (Manageable Folder-Size Packer)</h2>
        <div class="sub">
          Scans messy folders or external drives, quarantines corrupt/0-byte/truncated media &amp; OS junk,
          eliminates exact SHA-256 + perceptual photo duplicates, indexes documents &amp; offline Apple Vision OCR,
          and packs clean originals into manageable size-capped folders.
        </div>

        <div class="grid-2">
          <div>
            <label class="lbl" for="sm-src">Messy Source Folder (Photos, Downloads, SD/USB Drive)</label>
            <div style="display:flex;gap:6px">
              <input id="sm-src" class="inp" placeholder="/Users/you/Downloads or External Drive"/>
              <button type="button" class="btn" id="btn-pick-src">Browse...</button>
            </div>
          </div>
          <div>
            <label class="lbl" for="sm-dst">Clean Output Destination Folder</label>
            <div style="display:flex;gap:6px">
              <input id="sm-dst" class="inp" placeholder="/Users/you/Vault/Organized"/>
              <button type="button" class="btn" id="btn-pick-dst">Browse...</button>
            </div>
          </div>
        </div>

        <div class="grid-2">
          <div>
            <label class="lbl" for="sm-budget">Max Folder Size Budget (Auto-Splits Folder_001, Folder_002...)</label>
            <select id="sm-budget" class="inp">
              <option value="10">10 GB per folder (Cloud / Fat32-friendly chunks)</option>
              <option value="25" selected>25 GB per folder (Recommended manageable archive)</option>
              <option value="50">50 GB per folder (Large photo/video libraries)</option>
              <option value="100">100 GB per folder (External SSD archive)</option>
              <option value="0">Unlimited (Single organized root tree)</option>
            </select>
          </div>
          <div>
            <label class="lbl" for="sm-layout">Clean Folder Hierarchy</label>
            <select id="sm-layout" class="inp">
              <option value="category_date" selected>Category / Capture Year-Month (Photos/2026-08)</option>
              <option value="date_category">Capture Year-Month / Category (2026-08/Photos)</option>
              <option value="category_flat">Category Only (Photos, Videos, Documents...)</option>
            </select>
          </div>
        </div>

        <div class="chk-row">
          <label><input type="checkbox" id="sm-move"/> Move files &amp; isolate bad/duplicates into <code>_Quarantine_*</code> (uncheck for Safe Copy)</label>
          <label><input type="checkbox" id="sm-percep" checked/> Perceptual Photo Dedup (keep highest-res EXIF master)</label>
          <label><input type="checkbox" id="sm-ocr" checked/> Offline Document &amp; Apple Vision OCR FTS5 Index</label>
        </div>

        <div class="row">
          <button type="button" class="btn pri" id="btn-plan">1. Analyze &amp; Preview Plan (Dry Run)</button>
          <button type="button" class="btn ok" id="btn-exec">2. Execute Smart Sort</button>
          <button type="button" class="btn warn" id="btn-undo">Undo Last Run</button>
          <span class="status-line" id="sm-status">Ready — run a Dry-Run Preview first to inspect space savings.</span>
        </div>
      </div>

      <div id="sm-results" style="display:none">
        <div class="kpi-grid">
          <div class="kpi"><div class="kpi-lbl">Clean Originals Kept</div><div class="kpi-val tnum" id="k-clean">0</div></div>
          <div class="kpi"><div class="kpi-lbl">Duplicates Eliminated</div><div class="kpi-val tnum" id="k-dups" style="color:var(--status-ok)">0</div></div>
          <div class="kpi"><div class="kpi-lbl">Bad / Corrupt Files Caught</div><div class="kpi-val tnum" id="k-bad" style="color:var(--status-warn)">0</div></div>
          <div class="kpi"><div class="kpi-lbl">Manageable Folders</div><div class="kpi-val tnum" id="k-vols">0</div></div>
        </div>

        <div class="card">
          <h2>Planned Manageable Folder Volumes</h2>
          <table>
            <thead><tr><th>Volume Folder</th><th>Clean Files</th><th>Packed Size</th><th>Budget Fill</th></tr></thead>
            <tbody id="tb-vols"></tbody>
          </table>
        </div>

        <div class="grid-2">
          <div class="card">
            <h2>Bad &amp; Corrupt Files Eliminated</h2>
            <table>
              <thead><tr><th>File</th><th>Issue Detected</th><th>Size</th></tr></thead>
              <tbody id="tb-bad"></tbody>
            </table>
          </div>
          <div class="card">
            <h2>Duplicates Eliminated</h2>
            <table>
              <thead><tr><th>Duplicate</th><th>Match Type</th><th>Size Saved</th></tr></thead>
              <tbody id="tb-dups"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>

    <section id="panel-search" class="panel">
      <div class="card">
        <h2>Instant FTS5 Filename &amp; Inside-Document / Vision OCR Search</h2>
        <div class="row">
          <input id="srch-q" class="inp" style="max-width:420px" placeholder="Search filenames, PDFs, Word/Excel docs, or OCR text..."/>
          <select id="srch-pil" class="inp" style="max-width:170px">
            <option value="All">All Categories</option>
            <option value="Photos">Photos</option>
            <option value="Videos">Videos</option>
            <option value="Documents">Documents</option>
            <option value="Audio">Audio</option>
            <option value="Archives">Archives</option>
            <option value="Code">Code</option>
          </select>
          <button type="button" class="btn pri" id="btn-srch">Search</button>
        </div>
        <table>
          <thead><tr><th>File</th><th>Category</th><th>Relative Path / OCR Match</th><th>Size</th></tr></thead>
          <tbody id="tb-srch"></tbody>
        </table>
      </div>
    </section>

    <section id="panel-overview" class="panel">
      <div class="card">
        <h2>Active Vault Root</h2>
        <div class="row">
          <input id="ov-root" class="inp" style="max-width:480px"/>
          <button type="button" class="btn" id="btn-pick-root">Browse...</button>
          <button type="button" class="btn pri" id="btn-set-root">Switch Vault Root</button>
        </div>
        <div class="kpi-grid" style="margin-top:14px">
          <div class="kpi"><div class="kpi-lbl">Indexed Unique Files</div><div class="kpi-val tnum" id="ov-files">0</div></div>
          <div class="kpi"><div class="kpi-lbl">Total Vault Size</div><div class="kpi-val tnum" id="ov-size">0 MB</div></div>
          <div class="kpi"><div class="kpi-lbl">Removable USB Drives</div><div class="kpi-val tnum" id="ov-drives">0</div></div>
        </div>
      </div>
    </section>

    <section id="panel-backup" class="panel">
      <div class="card">
        <h2>Air-Gapped USB-C Verified Snapshot Export</h2>
        <div class="sub">Exports your clean deduplicated Vault with a cryptographic SHA-256 verification manifest.</div>
        <div class="row">
          <input id="bk-dir" class="inp" style="max-width:460px" placeholder="/Volumes/My_USB_SSD/ClobrVault_Backup"/>
          <button type="button" class="btn" id="btn-pick-bk">Browse...</button>
          <button type="button" class="btn pri" id="btn-export-bk">Export Verified Snapshot</button>
        </div>
        <div class="status-line" id="bk-status"></div>
      </div>
    </section>
  </main>

  <script>
    function esc(s) {
      return String(s == null ? "" : s).replace(/[&<>"']/g, function(c) {
        return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
      });
    }
    function fmtBytes(b) {
      var n = Number(b || 0);
      if (n >= 1073741824) return (n / 1073741824).toFixed(2) + " GB";
      if (n >= 1048576) return (n / 1048576).toFixed(2) + " MB";
      if (n >= 1024) return (n / 1024).toFixed(1) + " KB";
      return n + " B";
    }
    async function apiCall(url, opts) {
      var r = await fetch(url, opts || {});
      var ms = r.headers.get("X-Response-Time-Ms");
      if (ms) document.getElementById("lat-badge").textContent = ms + " ms";
      return await r.json();
    }
    async function pickInto(inpId, title) {
      var d = await apiCall("/api/vault/pick-folder", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({prompt: title})
      });
      if (d && d.ok && d.path) document.getElementById(inpId).value = d.path;
    }
    async function refreshOverview() {
      var d = await apiCall("/api/vault/overview");
      if (!d) return;
      document.getElementById("ov-root").value = d.vault_root || "";
      var dstEl = document.getElementById("sm-dst");
      if (!dstEl.value && d.vault_root) dstEl.value = d.vault_root;
      document.getElementById("ov-files").textContent = d.total_files || 0;
      document.getElementById("ov-size").textContent = fmtBytes(d.total_bytes || 0);
      document.getElementById("ov-drives").textContent = (d.removable_drives || []).length;
    }
    async function runSmartOrganize(dryRun) {
      var src = document.getElementById("sm-src").value.trim();
      var dst = document.getElementById("sm-dst").value.trim();
      var st = document.getElementById("sm-status");
      if (!src) { st.textContent = "Select a messy source folder first."; return; }
      st.textContent = dryRun ? "Scanning & analyzing file integrity, EXIF & SHA-256..." : "Organizing clean folders & indexing OCR...";
      var ep = dryRun ? "/api/vault/smart-organize/plan" : "/api/vault/smart-organize/execute";
      var res = await apiCall(ep, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          source_dirs: [src],
          output_dir: dst,
          max_folder_gb: parseFloat(document.getElementById("sm-budget").value || "25"),
          layout: document.getElementById("sm-layout").value,
          move_files: document.getElementById("sm-move").checked,
          perceptual_dedup: document.getElementById("sm-percep").checked,
          enable_ocr: document.getElementById("sm-ocr").checked
        })
      });
      if (!res || !res.ok) {
        st.textContent = "Error: " + ((res && res.error) || "Failed");
        return;
      }
      document.getElementById("sm-results").style.display = "block";
      document.getElementById("k-clean").textContent = res.clean_files_count + " (" + fmtBytes(res.clean_bytes) + ")";
      document.getElementById("k-dups").textContent = res.duplicates_eliminated + " (" + fmtBytes(res.duplicate_bytes_saved) + ")";
      document.getElementById("k-bad").textContent = res.bad_files_eliminated;
      document.getElementById("k-vols").textContent = (res.volumes || []).length;

      var vHtml = "";
      (res.volumes || []).forEach(function(v) {
        vHtml += "<tr><td><code>" + esc(v.folder) + "</code></td><td class='tnum'>" + v.file_count +
          "</td><td class='tnum'>" + fmtBytes(v.size_bytes) + "</td><td><div class='bar-track'><div class='bar-fill' style='width:" +
          Math.min(100, v.fill_pct || 0) + "%'></div></div></td></tr>";
      });
      document.getElementById("tb-vols").innerHTML = vHtml || "<tr><td colspan='4'>No clean files found.</td></tr>";

      var bHtml = "";
      (res.bad_files_sample || []).forEach(function(b) {
        bHtml += "<tr><td>" + esc(b.filename) + "</td><td><span class='badge err'>" + esc(b.reason) +
          "</span></td><td class='tnum'>" + fmtBytes(b.size_bytes) + "</td></tr>";
      });
      document.getElementById("tb-bad").innerHTML = bHtml || "<tr><td colspan='3'>0 corrupt or bad files detected.</td></tr>";

      var dHtml = "";
      (res.duplicates_sample || []).forEach(function(d) {
        dHtml += "<tr><td>" + esc(d.filename) + "</td><td><span class='badge ok'>" + esc(d.kind) +
          "</span></td><td class='tnum'>" + fmtBytes(d.size_bytes) + "</td></tr>";
      });
      document.getElementById("tb-dups").innerHTML = dHtml || "<tr><td colspan='3'>0 duplicate files detected.</td></tr>";

      if (dryRun) {
        st.textContent = "Dry-Run Complete: " + fmtBytes(res.total_bytes_reclaimed) + " reclaimable across " + res.total_scanned + " scanned files.";
      } else {
        st.textContent = "Completed Run " + res.run_id + " -> " + res.output_dir + " (OCR indexed: " + (res.ocr_indexed || 0) + ").";
        await apiCall("/api/vault/set-root", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({vault_root: res.output_dir})
        });
        refreshOverview();
      }
    }
    async function undoLastRun() {
      var dst = document.getElementById("sm-dst").value.trim();
      var st = document.getElementById("sm-status");
      var res = await apiCall("/api/vault/smart-organize/undo", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({output_dir: dst})
      });
      if (!res || !res.ok) {
        st.textContent = "Undo note: " + ((res && res.error) || "Nothing to undo");
      } else {
        st.textContent = "Undone Run " + res.run_id + " (restored " + res.restored_moved_files + ", removed " + res.removed_copied_files + " copies).";
      }
    }
    async function doSearch() {
      var q = document.getElementById("srch-q").value.trim();
      var p = document.getElementById("srch-pil").value;
      var d = await apiCall("/api/vault/search?q=" + encodeURIComponent(q) + "&pillar=" + encodeURIComponent(p));
      var html = "";
      ((d && d.items) || []).forEach(function(it) {
        var sub = esc(it.rel_path || "");
        if (it.ocr_snippet) sub += "<br/><span style='color:var(--accent-primary);font-size:11.5px'>OCR/Text: " + esc(it.ocr_snippet) + "</span>";
        html += "<tr><td><b>" + esc(it.filename) + "</b></td><td><span class='badge'>" + esc(it.pillar) +
          "</span></td><td>" + sub + "</td><td class='tnum'>" + fmtBytes(it.size_bytes) + "</td></tr>";
      });
      document.getElementById("tb-srch").innerHTML = html || "<tr><td colspan='4'>No matching files.</td></tr>";
    }

    document.getElementById("nav-tabs").addEventListener("click", function(ev) {
      var b = ev.target.closest("[data-tab]");
      if (!b) return;
      var k = b.getAttribute("data-tab");
      document.querySelectorAll(".tab-btn").forEach(function(el) { el.classList.toggle("active", el === b); });
      document.querySelectorAll(".panel").forEach(function(el) { el.classList.toggle("active", el.id === "panel-" + k); });
      if (k === "search") doSearch();
      if (k === "overview") refreshOverview();
    });
    document.getElementById("btn-theme").addEventListener("click", function() {
      var cur = document.documentElement.getAttribute("data-theme") || "dark";
      document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
    });
    document.getElementById("btn-quit").addEventListener("click", function() {
      fetch("/api/vault/shutdown", {method: "POST"}).catch(function(){});
    });
    document.getElementById("btn-pick-src").addEventListener("click", function() { pickInto("sm-src", "Select Messy Source Folder"); });
    document.getElementById("btn-pick-dst").addEventListener("click", function() { pickInto("sm-dst", "Select Clean Output Folder"); });
    document.getElementById("btn-pick-root").addEventListener("click", function() { pickInto("ov-root", "Select Vault Root"); });
    document.getElementById("btn-pick-bk").addEventListener("click", function() { pickInto("bk-dir", "Select USB-C Backup Folder"); });
    document.getElementById("btn-plan").addEventListener("click", function() { runSmartOrganize(true); });
    document.getElementById("btn-exec").addEventListener("click", function() { runSmartOrganize(false); });
    document.getElementById("btn-undo").addEventListener("click", undoLastRun);
    document.getElementById("btn-srch").addEventListener("click", doSearch);
    document.getElementById("srch-q").addEventListener("keydown", function(e) { if (e.key === "Enter") doSearch(); });
    document.getElementById("btn-set-root").addEventListener("click", async function() {
      var v = document.getElementById("ov-root").value.trim();
      if (v) {
        await apiCall("/api/vault/set-root", {
          method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({vault_root: v})
        });
        refreshOverview();
      }
    });
    document.getElementById("btn-export-bk").addEventListener("click", async function() {
      var v = document.getElementById("bk-dir").value.trim();
      var d = await apiCall("/api/vault/export-snapshot", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({target_dir: v})
      });
      document.getElementById("bk-status").textContent = (d && d.ok)
        ? ("Exported " + d.files_copied + " verified files -> " + d.manifest_path)
        : ("Error: " + ((d && d.error) || "Export failed"));
    });

    var _VCID = Math.random().toString(36).slice(2);
    fetch("/api/vault/heartbeat?cid=" + _VCID, {method: "POST"}).catch(function(){});
    setInterval(function() { fetch("/api/vault/heartbeat?cid=" + _VCID, {method: "POST"}).catch(function(){}); }, 4000);
    window.addEventListener("pagehide", function() {
      if (navigator.sendBeacon) navigator.sendBeacon("/api/vault/client-close?cid=" + _VCID, "");
    });
    refreshOverview();
  </script>
</body>
</html>
"""


def render_vault_desktop_html() -> str:
    return VAULT_DESKTOP_HTML
