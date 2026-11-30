/* FinEase front end: hash router + views. All numbers come from the API. */
(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const view = $("#view");
  const POPULAR = ["INFY", "TCS", "HINDUNILVR", "ASIANPAINT", "MARUTI", "TITAN", "SUNPHARMA", "ITC"];
  const SECTORS = ["FMCG", "IT Services", "Pharma", "Auto", "Cement", "Metals"];
  let charts = [];

  // ---------------------------------------------------------------- helpers
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const isNum = (v) => typeof v === "number" && isFinite(v);
  function fmt(v, unit, dp) {
    if (!isNum(v)) return "N/A";
    if (unit === "₹ Cr") return "₹" + v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) + " Cr";
    if (unit === "₹") return "₹" + v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    if (unit === "%") return v.toFixed(dp ?? 1) + "%";
    if (unit === "x") return v.toFixed(dp ?? 2) + "x";
    if (unit === "days") return v.toFixed(dp ?? 0);
    return v.toLocaleString("en-IN", { maximumFractionDigits: dp ?? 2 });
  }
  const signed = (v, unit) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), unit);
  const initials = (name) => (name || "?").replace(/ltd|limited|\./gi, "").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const lightClass = (e) => ({ "🟢": "green", "🟡": "amber", "🔴": "red" }[e] || "na");

  async function api(path, opts) {
    const res = await fetch(path, opts);
    let body = null;
    try { body = await res.json(); } catch (_) { /* non-JSON */ }
    if (!res.ok) throw new Error((body && body.detail) || `Request failed (${res.status})`);
    return body;
  }

  // history lives in this browser only
  const HKEY = "finease.history.v1";
  function history() { try { return JSON.parse(localStorage.getItem(HKEY) || "[]"); } catch (_) { return []; } }
  function remember(r) {
    try {
      const lights = r.scorecard.filter((t) => t.value !== null);
      const rec = {
        id: r.id, symbol: r.symbol, company: r.company, latest: r.latest, t: Date.now(),
        ebitda_margin: r.series.ebitda_margin.at(-1), roe: r.series.roe.at(-1),
        de: (r.kpis.find((k) => k.label === "Debt / equity") || {}).value ?? null,
        g: lights.filter((t) => t.emoji === "🟢").length, y: lights.filter((t) => t.emoji === "🟡").length,
        r: lights.filter((t) => t.emoji === "🔴").length,
      };
      const h = history().filter((x) => x.id !== rec.id);
      h.unshift(rec);
      localStorage.setItem(HKEY, JSON.stringify(h.slice(0, 30)));
    } catch (_) { /* storage unavailable: history is optional */ }
  }
  function forget(id) { try { localStorage.setItem(HKEY, JSON.stringify(history().filter((x) => x.id !== id))); } catch (_) {} }

  function setTitle(t, sub) { $("#page-title").textContent = t; $("#page-sub").textContent = sub || ""; document.title = `${t} · FinEase`; }
  function setNav(route) { document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === route)); }
  function destroyCharts() {
    charts.forEach((c) => c.destroy()); charts = [];
    observers.forEach((o) => o.disconnect()); observers = [];
  }

  // Create a chart only when it scrolls into view, so its draw-in animation is actually seen.
  function lazyChart(canvas, config) {
    if (!canvas) return;
    if (REDUCE || !("IntersectionObserver" in window)) { charts.push(new Chart(canvas, config)); return; }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        io.disconnect();
        if (canvas.isConnected) charts.push(new Chart(canvas, config));
      }
    }, { threshold: 0.25 });
    io.observe(canvas);
    observers.push(io);
  }

  // Bars grow from the axis, one after another.
  const stagger = (step, perDataset = 0) => REDUCE ? false : {
    duration: 800, easing: "easeOutQuart",
    delay: (c) => (c.type === "data" && c.mode === "default" ? c.dataIndex * step + c.datasetIndex * perDataset : 0),
  };

  // Lines trace from left to right, point by point.
  function traceLine(points, total = 1400) {
    if (REDUCE) return {};
    const step = total / Math.max(points, 1);
    const prevY = (c) => c.index === 0
      ? c.chart.scales.y.getPixelForValue(c.raw ?? 0)
      : c.chart.getDatasetMeta(c.datasetIndex).data[c.index - 1].getProps(["y"], true).y;
    return {
      animations: {
        x: { type: "number", easing: "linear", duration: step, from: NaN,
             delay: (c) => { if (c.type !== "data" || c.xStarted) return 0; c.xStarted = true; return c.index * step; } },
        y: { type: "number", easing: "linear", duration: step, from: prevY,
             delay: (c) => { if (c.type !== "data" || c.yStarted) return 0; c.yStarted = true; return c.index * step; } },
      },
    };
  }

  // KPI numbers roll up from zero to their value the first time they appear.
  function countUp(root) {
    root.querySelectorAll("[data-count]").forEach((el, i) => {
      const target = parseFloat(el.dataset.count), unit = el.dataset.unit || "", dp = el.dataset.dp ? +el.dataset.dp : undefined;
      if (!isFinite(target)) return;
      if (REDUCE) { el.textContent = fmt(target, unit, dp); return; }
      const dur = 1100, delay = i * 70; let start = null;
      el.classList.add("counting");
      const ease = (t) => 1 - Math.pow(1 - t, 3);
      const tick = (now) => {
        if (start === null) start = now + delay;
        const t = Math.min(Math.max((now - start) / dur, 0), 1);
        el.textContent = fmt(target * ease(t), unit, dp);
        if (t < 1 && el.isConnected) requestAnimationFrame(tick);
        else { el.textContent = fmt(target, unit, dp); el.classList.remove("counting"); }
      };
      el.textContent = fmt(0, unit, dp);
      requestAnimationFrame(tick);
    });
  }
  const go = (hash) => { location.hash = hash; };
  function sectorOptions(selected) {
    return `<option value="">No sector comparison</option>` + SECTORS.map((s) => `<option ${s === selected ? "selected" : ""}>${s}</option>`).join("");
  }

  const REDUCE = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let observers = [];
  Chart.defaults.animation = REDUCE ? false : { duration: 900, easing: "easeOutQuart" };
  Chart.defaults.color = "rgba(255,255,255,.6)";
  Chart.defaults.borderColor = "rgba(255,255,255,.08)";
  Chart.defaults.font.family = "'Inter Tight', Inter, system-ui, sans-serif";

  // ---------------------------------------------------------------- router
  async function route() {
    destroyCharts();
    const [path, query] = (location.hash.slice(1) || "/dashboard").split("?");
    const params = new URLSearchParams(query || "");
    const parts = path.split("/").filter(Boolean);
    window.scrollTo(0, 0);
    if (parts[0] === "report" && parts[1]) return renderReport(decodeURIComponent(parts[1]), params.get("sector") || "");
    if (parts[0] === "analyse") return renderAnalyse();
    if (parts[0] === "peers") return renderPeers(params.get("symbols") || "");
    return renderDashboard();
  }
  window.addEventListener("hashchange", route);
  $("#top-search").addEventListener("submit", (e) => {
    e.preventDefault();
    const s = $("#top-search-input").value.trim().toUpperCase();
    if (s) { $("#top-search-input").value = ""; go(`#/report/${encodeURIComponent(s)}`); }
  });

  // ---------------------------------------------------------------- analyse form (shared)
  function analyseForm(id) {
    return `
      <form class="row" id="${id}">
        <input class="input" name="symbol" placeholder="NSE symbol, e.g. ASIANPAINT" style="flex:1;min-width:200px;text-transform:uppercase" required autocomplete="off">
        <select class="input" name="sector">${sectorOptions("")}</select>
        <button class="btn primary" type="submit">Analyse
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
      </form>
      <div class="row" style="margin-top:12px"><span class="faint">Popular:</span>
        <div class="chips">${POPULAR.map((s) => `<a class="chip" href="#/report/${s}">${s}</a>`).join("")}</div></div>`;
  }
  function bindAnalyseForm(id) {
    $(`#${id}`).addEventListener("submit", (e) => {
      e.preventDefault();
      const f = e.target, s = f.symbol.value.trim().toUpperCase(), sec = f.sector.value;
      if (s) go(`#/report/${encodeURIComponent(s)}${sec ? "?sector=" + encodeURIComponent(sec) : ""}`);
    });
  }

  // ---------------------------------------------------------------- dashboard
  function renderDashboard() {
    setNav("dashboard"); setTitle("Dashboard", "Your recent ratio analyses");
    const h = history();
    const reds = h.reduce((a, x) => a + (x.r || 0), 0);
    view.innerHTML = `
      <div class="card">
        <h2>Analyse a company <span class="pill blue">Live screener data</span></h2>
        <p class="hint">Enter a symbol. FinEase fetches five years of statements, computes the ratios, and writes a number-checked analysis.</p>
        ${analyseForm("dash-form")}
      </div>
      <div class="grid g3 section-gap">
        <div class="kpi"><div class="label">Companies analysed (this browser)</div><div class="value num" data-count="${h.length}" data-dp="0">${h.length}</div></div>
        <div class="kpi"><div class="label">Last analysis</div><div class="value" style="font-size:18px">${h[0] ? esc(h[0].company) : "—"}</div>
          <div class="delta muted">${h[0] ? new Date(h[0].t).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}</div></div>
        <div class="kpi"><div class="label">Red scorecard flags across them</div><div class="value num ${reds ? "neg" : ""}" data-count="${reds}" data-dp="0">${reds}</div></div>
      </div>
      <div class="card section-gap">
        <div class="card-head"><div><h2>Recent analyses</h2><p class="hint" style="margin:0">Stored in this browser only. Values are the latest year at the time of analysis.</p></div>
          ${h.length >= 2 ? `<a class="btn" href="#/peers?symbols=${h.filter((x) => !x.id.startsWith("upload-")).slice(0, 4).map((x) => x.symbol).join(",")}">Compare these</a>` : ""}</div>
        ${h.length ? `<div class="table-wrap"><table>
          <thead><tr><th>Company</th><th>Year</th><th>EBITDA margin</th><th>ROE</th><th>Debt / equity</th><th>Scorecard</th><th></th></tr></thead>
          <tbody>${h.map((x) => `<tr>
            <td><a href="#/report/${encodeURIComponent(x.id)}">${esc(x.company)}</a> <span class="faint">${esc(x.symbol.startsWith("upload-") ? "upload" : x.symbol)}</span></td>
            <td>${esc(x.latest)}</td><td class="num">${fmt(x.ebitda_margin, "%")}</td><td class="num">${fmt(x.roe, "%")}</td>
            <td class="num">${fmt(x.de, "x")}</td>
            <td><span class="pill green">${x.g}</span> <span class="pill amber">${x.y}</span> <span class="pill red">${x.r}</span></td>
            <td><button class="chip" data-forget="${esc(x.id)}">Remove</button></td></tr>`).join("")}</tbody></table></div>`
          : `<div class="empty"><div class="big">📊</div>No analyses yet. Try one of the popular companies above.</div>`}
      </div>`;
    bindAnalyseForm("dash-form");
    countUp(view);
    view.querySelectorAll("[data-forget]").forEach((b) => b.addEventListener("click", () => { forget(b.dataset.forget); renderDashboard(); }));
  }

  // ---------------------------------------------------------------- analyse page
  function renderAnalyse() {
    setNav("analyse"); setTitle("Analyse company", "Listed company, annual report PDF or CSV");
    view.innerHTML = `
      <div class="grid g2">
        <div class="card">
          <h2>Listed company (NSE / BSE)</h2>
          <p class="hint">Uses screener.in consolidated statements (standalone if there are none), last five years.</p>
          ${analyseForm("an-form")}
        </div>
        <div class="card">
          <h2>Upload an annual report</h2>
          <p class="hint">The company's annual report PDF. FinEase finds the Balance Sheet, Profit &amp; Loss and Cash Flow
            (consolidated, else standalone), reads both years, and checks they tie out. Add two or three reports
            (e.g. FY26 + FY24 + FY22) for a longer history. A CSV (one row per year) also works.</p>
          <label class="drop" id="drop"><input type="file" accept=".pdf,.csv" id="csv" multiple hidden>
            <div style="font-size:26px">⬆</div><div><b>Drop annual report PDFs here</b> or click to choose</div><div class="faint">Up to 4 PDFs, 60 MB each · or one CSV</div></label>
          <div id="up-status" class="section-gap"></div>
        </div>
      </div>
      <div class="card section-gap">
        <h2>What you get</h2>
        <div class="grid g3" style="margin-top:10px">
          <div class="item"><div class="t">Ratios, five years</div><div class="d">Profitability, leverage, working capital, cash flow, using the same formulas as the Excel model.</div></div>
          <div class="item"><div class="t">Scorecard and profit bridge</div><div class="d">Green / amber / red ratings and a line-by-line walk from last year's net profit to this year's.</div></div>
          <div class="item"><div class="t">Written analysis</div><div class="d">Gemini explains the ratios; every number it writes is checked against the computed data.</div></div>
        </div>
      </div>`;
    bindAnalyseForm("an-form");
    const drop = $("#drop"), input = $("#csv");
    const send = async (list) => {
      const files = Array.from(list || []);
      if (!files.length) return;
      const pdf = files.some((f) => f.name.toLowerCase().endsWith(".pdf"));
      $("#up-status").innerHTML = `<div class="loading-block"><span class="spinner"></span>${pdf ? "Finding the financial statements in" : "Reading"} ${esc(files.map((f) => f.name).join(", "))}…</div>`;
      const fd = new FormData(); files.forEach((f) => fd.append("files", f));
      try { const r = await api("/api/upload", { method: "POST", body: fd }); go(`#/report/${r.id}`); }
      catch (e) { $("#up-status").innerHTML = `<div class="error">${esc(e.message)}</div>`; }
    };
    input.addEventListener("change", () => send(input.files));
    ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("over")));
    drop.addEventListener("drop", (e) => { e.preventDefault(); send(e.dataTransfer.files); });
  }

  // ---------------------------------------------------------------- report
  async function renderReport(id, sector) {
    setNav("analyse"); setTitle(id.startsWith("upload-") ? "Uploaded data" : id, "Fetching from screener.in…");
    view.innerHTML = `
      <div class="card"><div class="loading-block"><span class="spinner"></span>Fetching five years of statements and computing ratios. This usually takes 5–15 seconds.</div></div>
      <div class="kpis section-gap">${'<div class="skeleton" style="height:86px"></div>'.repeat(6)}</div>
      <div class="grid g2 section-gap"><div class="skeleton" style="height:320px"></div><div class="skeleton" style="height:320px"></div></div>`;
    let r;
    try {
      r = await api(`/api/report/${encodeURIComponent(id)}${sector ? "?sector=" + encodeURIComponent(sector) : ""}`);
    } catch (e) {
      setTitle(id, "");
      view.innerHTML = `<div class="error"><b>Could not analyse ${esc(id)}.</b><br>${esc(e.message)}</div>
        <div class="card section-gap"><h2>Try another company</h2>${analyseForm("err-form")}</div>`;
      bindAnalyseForm("err-form");
      return;
    }
    if (location.hash.indexOf(`/report/${encodeURIComponent(id)}`) === -1 && location.hash.indexOf(`/report/${id}`) === -1) return;
    remember(r);
    setTitle(r.company, `${r.periods[0]}–${r.latest} · ₹ crore · ${r.source || ""}`);
    const yrs = r.periods;
    const sym = r.symbol.startsWith("upload-") ? ((r.source || "").startsWith("annual report") ? "Uploaded annual report" : "Uploaded CSV") : `NSE: ${r.symbol}`;

    view.innerHTML = `
      <div class="card">
        <div class="card-head" style="margin:0;flex-wrap:wrap">
          <div class="company"><div class="avatar">${esc(initials(r.company))}</div>
            <div><h2>${esc(r.company)}</h2><div class="muted">${esc(sym)} · ${esc(r.source || "")}
              ${r.source_url ? ` · <a href="${esc(r.source_url)}" target="_blank" rel="noopener">source</a>` : ""}</div></div></div>
          <div class="row">
            ${isNum(r.market.price) ? `<div style="text-align:right;margin-right:8px"><div style="font-size:20px;font-weight:700">₹${r.market.price.toLocaleString("en-IN")}</div>
              <div class="faint" style="font-size:12px">Mkt cap ${fmt(r.market.market_cap_cr, "₹ Cr")}</div></div>` : ""}
            <a class="btn primary" href="/api/excel/${encodeURIComponent(r.id)}">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12m0 0 5-5m-5 5-5-5M4 21h16"/></svg>Excel model</a>
            ${r.symbol.startsWith("upload-") ? "" : `<a class="btn" href="#/peers?symbols=${encodeURIComponent(r.symbol)}">Compare with peers</a>`}
          </div>
        </div>
      </div>

      ${r.notes.length ? `<div class="notes section-gap"><b>Data notes</b><ul style="margin:6px 0 0;padding-left:18px">${r.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></div>` : ""}

      <div class="kpis section-gap">${r.kpis.map((k) => {
        const d = k.delta;
        const good = d && (k.label === "Debt / equity" ? d.value < 0 : d.value > 0);
        return `<div class="kpi"><div class="label">${esc(k.label)}</div><div class="value num"${isNum(k.value) ? ` data-count="${k.value}" data-unit="${esc(k.unit)}"` : ""}>${fmt(k.value, k.unit)}</div>
          <div class="delta num fx-in ${d ? (d.value === 0 ? "muted" : good ? "pos" : "neg") : "muted"}">${d ? signed(d.value, d.unit === "pp" ? "" : d.unit) + (d.unit === "pp" ? " pp" : "") + " vs " + esc(r.previous) : "&nbsp;"}</div></div>`;
      }).join("")}</div>

      <div class="grid g2 section-gap">
        <div class="card"><h2>Revenue, EBITDA and net profit</h2><p class="hint">₹ crore${isNum(r.revenue_cagr_pct) ? ` · revenue CAGR ${fmt(r.revenue_cagr_pct, "%")} over ${yrs.length - 1} years` : ""}</p>
          <div class="chart-box"><canvas id="c-pl"></canvas></div></div>
        <div class="card"><h2>Margins and returns</h2><p class="hint">%, latest year ${esc(r.latest)}</p>
          <div class="chart-box"><canvas id="c-ret"></canvas></div></div>
      </div>

      <div class="card section-gap">
        <div class="card-head"><div><h2>Health scorecard · ${esc(r.latest)}</h2>
          <p class="hint" style="margin:0">Generic thresholds for non-financial companies. Use the sector comparison below for sector context.</p></div></div>
        <div class="score">${r.scorecard.map((t) => `<div class="light ${lightClass(t.emoji)}">
          <div class="m">${esc(t.metric)}</div><div class="v num">${t.value === null ? "N/A" : esc(t.value)}</div><div class="n">${esc(t.note)}</div></div>`).join("")}</div>
      </div>

      <div class="card section-gap">
        <div class="card-head"><div><h2>Ratio table</h2><p class="hint" style="margin:0">Same definitions as the Excel model's Ratios sheet. Hover a row label for its formula.</p></div></div>
        <div class="tabs" id="rt-tabs">${r.ratio_table.map((c, i) => `<span class="tab ${i ? "" : "active"}" data-i="${i}">${esc(c.label)}</span>`).join("")}</div>
        <div class="table-wrap" id="rt-body"></div>
        ${r.unavailable.length ? `<p class="faint" style="margin:10px 0 0;font-size:12.5px">Not available from the source data: ${esc(r.unavailable.join(", "))}.</p>` : ""}
      </div>

      <div class="grid g-main-side section-gap">
        <div class="card"><h2>What changed net profit · ${esc(r.previous || "")} → ${esc(r.latest)}</h2>
          <p class="hint">Each bar is a line item's effect on net profit (₹ crore). Green raised profit, red lowered it.</p>
          ${r.bridge ? `<div class="chart-box"><canvas id="c-bridge"></canvas></div>` : `<div class="empty">Not enough line items for a profit bridge.</div>`}</div>
        <div class="card"><h2>DuPont: what drives ROE</h2><p class="hint">Net margin × asset turnover × equity multiplier (average balances)</p>
          ${dupontHtml(r)}</div>
      </div>

      <div class="grid g2 section-gap">
        <div class="card"><h2>Findings</h2><p class="hint">Computed from the ratios; no LLM involved.</p>
          <div class="items">${r.findings.length ? r.findings.map((f) => `<div class="item"><div class="t">${f.severity} ${esc(f.finding)}</div>
            <div class="d">${esc(f.detail)}</div><div class="c">Check: ${esc(f.check)}</div></div>`).join("") : `<div class="muted">No ratio moved enough to flag.</div>`}</div></div>
        <div class="card"><h2>Contradictions and next steps</h2><p class="hint">Where the numbers pull in different directions, and what to check.</p>
          <div class="items">
            ${r.contradictions.map((c) => `<div class="item" style="border-color:rgba(245,158,11,.35)"><div class="t">${esc(c.flag)}</div>
              <div class="d">${esc(c.finding)}</div><div class="c">${esc(c.what_it_means)}</div></div>`).join("")}
            ${r.actions.map((a, i) => `<div class="item"><div class="t"><span class="pill">${i + 1}</span></div><div class="d">${esc(a)}</div></div>`).join("")}
          </div></div>
      </div>

      <div class="card section-gap" id="bench-card">
        <div class="card-head" style="flex-wrap:wrap"><div><h2>Sector comparison</h2>
          <p class="hint" style="margin:0">Verdicts are computed in Python; Gemini only explains them. Ranges are FinEase's indicative bands, not an official benchmark.</p></div>
          <select class="input" id="sector-sel">${sectorOptions(sector)}</select></div>
        <div id="bench-body"></div>
      </div>

      <div class="card section-gap">
        <div class="card-head"><div><h2>Written ratio analysis <span class="pill blue">Gemini</span></h2>
          <p class="hint" style="margin:0">Every number in the text is checked against the computed data.</p></div>
          <button class="btn" id="re-narr" title="Ask again">Regenerate</button></div>
        <div id="narr" class="prose"></div>
      </div>`;

    countUp(view);

    // ratio table tabs
    const showCat = (i) => {
      const c = r.ratio_table[i];
      $("#rt-body").innerHTML = `<table><thead><tr><th>Ratio</th>${yrs.map((p) => `<th>${esc(p)}</th>`).join("")}</tr></thead><tbody>
        ${c.rows.map((row) => `<tr><td title="${esc(row.formula)}">${esc(row.label)}<span class="formula">${esc(row.formula)}</span></td>
          ${row.values.map((v) => `<td class="num">${fmt(v, row.unit === "%" ? "%" : row.unit === "₹ Cr" ? "₹ Cr" : row.unit === "x" ? "x" : row.unit === "days" ? "days" : row.unit === "₹" ? "₹" : "", 2)}</td>`).join("")}</tr>`).join("")}
      </tbody></table>`;
      document.querySelectorAll("#rt-tabs .tab").forEach((t) => t.classList.toggle("active", +t.dataset.i === i));
    };
    document.querySelectorAll("#rt-tabs .tab").forEach((t) => t.addEventListener("click", () => showCat(+t.dataset.i)));
    if (r.ratio_table.length) showCat(0);

    drawPL(r); drawReturns(r); if (r.bridge) drawBridge(r.bridge);

    // sector comparison
    const loadBench = async (sec) => {
      const body = $("#bench-body");
      if (!sec) { body.innerHTML = `<div class="muted">Choose a sector to compare net margin, ROE and debt / equity with indicative ranges.</div>`; return; }
      body.innerHTML = `<div class="loading-block"><span class="spinner"></span>Comparing…</div>`;
      try {
        const rr = await api(`/api/report/${encodeURIComponent(r.id)}?sector=${encodeURIComponent(sec)}`);
        const b = rr.benchmark;
        if (!b || b.error) { body.innerHTML = `<div class="error">${esc((b && b.error) || "No benchmark")}</div>`; return; }
        body.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Ratio</th><th>${esc(r.company)} (${esc(b.period)})</th><th>Indicative range</th><th>Verdict</th></tr></thead><tbody>
          ${b.rows.map((x) => `<tr><td>${esc(x.ratio)}</td><td class="num">${fmt(x.value, x.unit)}</td><td class="num">${x.low}–${x.high}${x.unit === "%" ? "%" : "x"}</td>
            <td><span class="pill ${x.favourable === null ? "" : x.favourable ? "green" : "red"}">${esc(x.verdict)}${x.favourable === null ? "" : x.favourable ? " · favourable" : " · unfavourable"}</span></td></tr>`).join("")}
          </tbody></table></div><div id="bench-narr" class="prose section-gap"></div>`;
        narrate(`/api/benchmark-narrative/${encodeURIComponent(r.id)}?sector=${encodeURIComponent(sec)}`, $("#bench-narr"), "Writing the sector commentary…");
      } catch (e) { body.innerHTML = `<div class="error">${esc(e.message)}</div>`; }
    };
    $("#sector-sel").addEventListener("change", (e) => {
      const sec = e.target.value;
      window.history.replaceState(null, "", `#/report/${encodeURIComponent(r.id)}${sec ? "?sector=" + encodeURIComponent(sec) : ""}`);
      loadBench(sec);
    });
    loadBench(sector);

    const narrUrl = `/api/narrative/${encodeURIComponent(r.id)}`;
    narrate(narrUrl, $("#narr"), "Gemini is writing the ratio analysis. Usually 30–90 seconds; the numbers above are already final.");
    $("#re-narr").addEventListener("click", () => narrate(narrUrl, $("#narr"), "Asking Gemini again…"));
  }

  async function narrate(url, el, waitMsg) {
    el.innerHTML = `<div class="loading-block"><span class="spinner"></span>${esc(waitMsg)}</div>`;
    try {
      const res = await api(url);
      if (!el.isConnected) return;
      if (!res.text) { el.innerHTML = `<div class="error">${esc(res.error || "The written analysis is unavailable.")} The numbers on this page are unaffected.</div>`; return; }
      const g = res.grounding || { matched: 0, checked: 0, unmatched: [] };
      el.innerHTML = DOMPurify.sanitize(marked.parse(res.text)) +
        `<div class="check">Number check: <b>${g.matched} of ${g.checked}</b> figures match the computed data.` +
        (g.unmatched.length ? ` <span style="color:#fcd34d">Not found in the data: ${esc(g.unmatched.slice(0, 5).join(", "))}. Treat these with caution.</span>` : "") + `</div>`;
    } catch (e) {
      if (el.isConnected) el.innerHTML = `<div class="error">${esc(e.message)}</div>`;
    }
  }

  function dupontHtml(r) {
    const ps = Object.keys(r.dupont || {}).filter((p) => r.dupont[p]);
    if (!ps.length) return `<div class="muted">Not enough balance-sheet data for a DuPont split.</div>`;
    return `<table><thead><tr><th></th>${ps.map((p) => `<th>${esc(p)}</th>`).join("")}</tr></thead><tbody>
      <tr><td>Net margin</td>${ps.map((p) => `<td class="num">${fmt(r.dupont[p].net_margin_pct, "%", 2)}</td>`).join("")}</tr>
      <tr><td>× Asset turnover</td>${ps.map((p) => `<td class="num">${fmt(r.dupont[p].asset_turnover, "x")}</td>`).join("")}</tr>
      <tr><td>× Equity multiplier</td>${ps.map((p) => `<td class="num">${fmt(r.dupont[p].equity_multiplier, "x")}</td>`).join("")}</tr>
      <tr><td><b>= ROE</b></td>${ps.map((p) => `<td class="num"><b>${fmt(r.dupont[p].roe_pct, "%", 2)}</b></td>`).join("")}</tr>
    </tbody></table>`;
  }

  // ---------------------------------------------------------------- charts
  const money = (v) => "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  function drawPL(r) {
    const s = r.series;
    lazyChart($("#c-pl"), {
      type: "bar",
      data: { labels: s.periods, datasets: [
        { label: "Revenue", data: s.revenue, backgroundColor: "rgba(31,120,209,.85)", borderRadius: 6 },
        { label: "EBITDA", data: s.ebitda, backgroundColor: "rgba(60,190,175,.85)", borderRadius: 6 },
        { label: "Net profit", data: s.net_profit, backgroundColor: "rgba(140,203,230,.85)", borderRadius: 6 }] },
      options: { maintainAspectRatio: false, animation: stagger(140, 60), plugins: { legend: { position: "bottom" },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.raw === null ? "N/A" : money(c.raw) + " Cr"}` } } },
        scales: { y: { ticks: { callback: (v) => money(v) } }, x: { grid: { display: false } } } },
    });
  }
  function drawReturns(r) {
    const s = r.series;
    const ds = [["EBITDA margin", s.ebitda_margin, "#3f95dc"], ["Net margin", s.net_margin, "#5fd0c0"],
      ["ROE", s.roe, "#4ade80"], ["ROCE", s.roce, "#ff9a5c"]].filter((d) => d[1].some(isNum));
    lazyChart($("#c-ret"), {
      type: "line",
      data: { labels: s.periods, datasets: ds.map(([l, d, c]) => ({ label: l, data: d, borderColor: c, backgroundColor: c, tension: .3, pointRadius: 3, spanGaps: true })) },
      options: { maintainAspectRatio: false, ...traceLine(s.periods.length), plugins: { legend: { position: "bottom" },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.raw === null ? "N/A" : c.raw.toFixed(2) + "%"}` } } },
        scales: { y: { ticks: { callback: (v) => v + "%" } }, x: { grid: { display: false } } } },
    });
  }
  function drawBridge(b) {
    const labels = [`Net profit ${b.period.split(" → ")[0]}`], data = [], colors = [];
    data.push([0, b.starting_pat]); colors.push("rgba(31,120,209,.9)");
    let run = b.starting_pat;
    b.components.forEach((c) => {
      labels.push(c.item.replace(" (incl. exceptional items)", "")); data.push([run, run + c.impact_on_pat]);
      colors.push(c.impact_on_pat >= 0 ? "rgba(34,197,94,.8)" : "rgba(239,68,68,.8)"); run += c.impact_on_pat;
    });
    labels.push(`Net profit ${b.period.split(" → ")[1]}`); data.push([0, b.ending_pat]); colors.push("rgba(31,120,209,.9)");
    lazyChart($("#c-bridge"), {
      type: "bar",
      data: { labels, datasets: [{ data, backgroundColor: colors, borderRadius: 3, borderSkipped: false }] },
      options: { maintainAspectRatio: false, animation: stagger(160), plugins: { legend: { display: false },
        tooltip: { callbacks: { label: (c) => {
          const i = c.dataIndex;
          if (i === 0) return `₹${b.starting_pat.toLocaleString("en-IN")} Cr`;
          if (i === labels.length - 1) return `₹${b.ending_pat.toLocaleString("en-IN")} Cr`;
          const v = b.components[i - 1].impact_on_pat; return `${v >= 0 ? "+" : "−"}₹${Math.abs(v).toLocaleString("en-IN")} Cr`;
        } } } },
        scales: { y: { ticks: { callback: (v) => money(v) } }, x: { grid: { display: false }, ticks: { maxRotation: 50, minRotation: 30, autoSkip: false, font: { size: 11 } } } } },
    });
  }

  // ---------------------------------------------------------------- peers
  function renderPeers(initial) {
    setNav("peers"); setTitle("Peer comparison", "2–4 companies, latest year, live data");
    let syms = initial.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean).slice(0, 4);
    view.innerHTML = `
      <div class="card">
        <h2>Choose companies</h2>
        <p class="hint">Add 2 to 4 NSE symbols from the same industry. Each is fetched live, so this takes a few seconds per company.</p>
        <form class="row" id="peer-form">
          <input class="input" id="peer-input" placeholder="Add symbol, e.g. TCS" style="flex:1;min-width:180px;text-transform:uppercase" autocomplete="off">
          <button class="btn" type="submit">Add</button>
          <button class="btn primary" type="button" id="peer-go">Compare</button>
        </form>
        <div class="chips section-gap" id="peer-chips"></div>
        <div class="row section-gap"><span class="faint">Try:</span>
          <a class="chip" href="#/peers?symbols=TCS,INFY,WIPRO,HCLTECH">IT services</a>
          <a class="chip" href="#/peers?symbols=HINDUNILVR,ITC,NESTLEIND,BRITANNIA">FMCG</a>
          <a class="chip" href="#/peers?symbols=MARUTI,M%26M,BAJAJ-AUTO,HEROMOTOCO">Auto</a>
          <a class="chip" href="#/peers?symbols=SUNPHARMA,CIPLA,DRREDDY,DIVISLAB">Pharma</a></div>
      </div>
      <div id="peer-out" class="section-gap"></div>`;
    const chips = () => {
      $("#peer-chips").innerHTML = syms.length ? syms.map((s) => `<span class="chip" data-rm="${esc(s)}">${esc(s)}<span class="x">✕</span></span>`).join("")
        : `<span class="faint">No companies added yet.</span>`;
      view.querySelectorAll("[data-rm]").forEach((c) => c.addEventListener("click", () => { syms = syms.filter((x) => x !== c.dataset.rm); chips(); }));
    };
    chips();
    $("#peer-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const s = $("#peer-input").value.trim().toUpperCase();
      if (s && !syms.includes(s) && syms.length < 4) syms.push(s);
      $("#peer-input").value = ""; chips();
    });
    $("#peer-go").addEventListener("click", () => {
      if (syms.length < 2) { $("#peer-out").innerHTML = `<div class="error">Add at least two companies.</div>`; return; }
      go(`#/peers?symbols=${syms.map(encodeURIComponent).join(",")}`);
    });
    if (syms.length >= 2) comparePeers(syms);
  }

  async function comparePeers(syms) {
    const out = $("#peer-out");
    out.innerHTML = `<div class="card"><div class="loading-block"><span class="spinner"></span>Fetching ${syms.length} companies from screener.in…</div></div>`;
    let d;
    try { d = await api(`/api/peers?symbols=${syms.map(encodeURIComponent).join(",")}`); }
    catch (e) { out.innerHTML = `<div class="error">${esc(e.message)}</div>`; return; }
    const ok = d.rows.filter((r) => r.values), bad = d.rows.filter((r) => r.error);
    out.innerHTML = `
      ${bad.length ? `<div class="error" style="margin-bottom:16px">${bad.map((b) => `${esc(b.symbol)}: ${esc(b.error)}`).join("<br>")}</div>` : ""}
      ${d.note ? `<div class="notes" style="margin-bottom:16px">${esc(d.note)}</div>` : ""}
      ${ok.some((r) => r.is_financial) ? `<div class="notes" style="margin-bottom:16px">One or more companies is a bank / NBFC: margin and working-capital ratios are not comparable.</div>` : ""}
      <div class="card"><h2>Latest-year ratios</h2><p class="hint">Green = best in the group for that ratio. Click a company for its full report.</p>
        <div class="table-wrap"><table><thead><tr><th>Ratio</th>${ok.map((r) => `<th><a href="#/report/${encodeURIComponent(r.symbol)}">${esc(r.symbol)}</a><div class="faint" style="font-weight:400">${esc(r.period)}</div></th>`).join("")}</tr></thead>
        <tbody>${d.columns.map((c) => `<tr><td>${esc(c.label)}${c.higher_is_better === false ? ' <span class="faint">(lower is better)</span>' : ""}</td>
          ${ok.map((r) => `<td class="num ${c.best === r.symbol ? "best" : ""}">${fmt(r.values[c.key], c.unit, c.unit === "₹ Cr" ? 0 : undefined)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>
      <div class="card section-gap"><div class="card-head" style="flex-wrap:wrap"><div><h2>Visual comparison</h2></div>
        <select class="input" id="peer-metric">${d.columns.map((c) => `<option value="${c.key}">${esc(c.label)}</option>`).join("")}</select></div>
        <div class="chart-box small"><canvas id="c-peer"></canvas></div></div>`;
    let chart;
    const draw = (key) => {
      const col = d.columns.find((c) => c.key === key);
      if (chart) chart.destroy();
      chart = new Chart($("#c-peer"), {
        type: "bar",
        data: { labels: ok.map((r) => r.symbol), datasets: [{ label: col.label, data: ok.map((r) => r.values[key]),
          backgroundColor: ok.map((r) => (col.best === r.symbol ? "rgba(74,222,128,.85)" : "rgba(31,120,209,.85)")), borderRadius: 8 }] },
        options: { maintainAspectRatio: false, animation: stagger(150), plugins: { legend: { display: false },
          tooltip: { callbacks: { label: (c) => fmt(c.raw, col.unit) } } }, scales: { x: { grid: { display: false } } } },
      });
      charts.push(chart);
    };
    $("#peer-metric").value = "roe";
    $("#peer-metric").addEventListener("change", (e) => draw(e.target.value));
    draw("roe");
  }

  route();
})();
