(() => {
  "use strict";

  const fmtUtc = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
  const fmtSgt = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Singapore",
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });

  let isLocalServer = false;
  let currentEnvelope = null;
  let cachedPacketMd = "";

  function nowUtcSgtFields() {
    const now = new Date();
    const isoUtc = now.toISOString().replace(/\.\d{3}Z$/, "Z");
    // Format SGT explicitly using Asia/Singapore (UTC+8), never browser local timezone
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Singapore",
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).formatToParts(now).reduce((acc, p) => { acc[p.type] = p.value; return acc; }, {});
    const displaySgt = `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second} SGT (UTC+8)`;
    return { updated_utc: isoUtc, updated_sgt: displaySgt };
  }

  function openFallbackCopyModal(text, title) {
    document.getElementById("packetModalTitle").textContent = title || "Copy Text (Press Ctrl+C)";
    const ta = document.getElementById("packetPreview");
    ta.value = text;
    document.getElementById("packetModal").classList.remove("hidden");
    ta.focus();
    ta.select();
  }

  function legacyExecCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-9999px";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_) {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  async function copyTextReliable(text, fallbackTitle) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_) {}
    }
    if (legacyExecCopy(text)) return true;
    openFallbackCopyModal(text, fallbackTitle || "Copy Text (Press Ctrl+C)");
    return false;
  }

  async function prefetchPacket() {
    try {
      const url = isLocalServer ? "/api/packet?format=md" : `data/packet.md?t=${Date.now()}`;
      const res = await fetch(url, { cache: "no-store" });
      if (res.ok) cachedPacketMd = await res.text();
    } catch (_) {}
  }

  function updateClocks() {
    const now = new Date();
    document.getElementById("clockUtc").textContent = `${fmtUtc.format(now)} UTC`;
    document.getElementById("clockSgt").textContent = `${fmtSgt.format(now)} SGT (UTC+8)`;
  }

  function showToast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    setTimeout(() => el.classList.add("hidden"), 2600);
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function tierClass(tier) {
    if (tier === "NORMAL") return "badge-ok";
    if (tier === "EARLY WARNING") return "badge-warn";
    return "badge-err";
  }

  function statusClass(status) {
    if (status === "GREEN") return "badge-ok";
    if (status === "AMBER") return "badge-warn";
    if (status === "RED") return "badge-err";
    return "badge-neutral";
  }

  function prioClass(prio) {
    if (prio === "CRITICAL") return "badge-err";
    if (prio === "HIGH") return "badge-warn";
    return "badge-accent";
  }

  function renderSvgChart(containerId, seriesList, opts = {}) {
    const wrap = document.getElementById(containerId);
    const valid = seriesList.filter((s) => Array.isArray(s.data) && s.data.length >= 2);
    if (!valid.length) {
      wrap.innerHTML = `<div class="muted mono" style="padding:55px 12px;text-align:center;">No historical chart data available</div>`;
      return;
    }

    const W = 560, H = 155;
    const padL = 46, padR = 14, padT = 12, padB = 22;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const allVals = valid.flatMap((s) => s.data.map((p) => p.v));
    (opts.refs || []).forEach((r) => allVals.push(r.val));
    let minV = Math.min(...allVals);
    let maxV = Math.max(...allVals);
    if (maxV - minV < 1e-6) { maxV += 1; minV -= 1; }
    const padY = (maxV - minV) * 0.08;
    minV -= padY; maxV += padY;

    const xScale = (i, n) => padL + (n <= 1 ? 0 : (i / (n - 1)) * plotW);
    const yScale = (v) => padT + plotH - ((v - minV) / (maxV - minV)) * plotH;

    let svg = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">`;

    // Y grid ticks
    for (let t = 0; t <= 3; t++) {
      const val = minV + ((maxV - minV) * t) / 3;
      const y = yScale(val);
      const lbl = opts.yFmt ? opts.yFmt(val) : val.toFixed(1);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#1c2537" stroke-width="1"/>`;
      svg += `<text x="${padL - 5}" y="${y + 3}" text-anchor="end" fill="#7084a3" font-size="9" font-family="monospace">${esc(lbl)}</text>`;
    }

    // Threshold reference lines
    (opts.refs || []).forEach((r) => {
      const y = yScale(r.val);
      svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${r.color}" stroke-dasharray="4,3" stroke-width="1"/>`;
      svg += `<text x="${W - padR - 2}" y="${y - 3}" text-anchor="end" fill="${r.color}" font-size="8.5" font-family="monospace">${esc(r.label)}</text>`;
    });

    // Data lines
    valid.forEach((s) => {
      const pts = s.data.map((p, i) => `${xScale(i, s.data.length).toFixed(1)},${yScale(p.v).toFixed(1)}`).join(" ");
      svg += `<polyline fill="none" stroke="${s.color}" stroke-width="${s.width || 1.8}" points="${pts}"/>`;
    });

    // X labels (first / mid / last dates)
    const refData = valid[0].data;
    const idxs = [0, Math.floor((refData.length - 1) / 2), refData.length - 1];
    idxs.forEach((i) => {
      const x = xScale(i, refData.length);
      const anchor = i === 0 ? "start" : i === refData.length - 1 ? "end" : "middle";
      svg += `<text x="${x}" y="${H - 5}" text-anchor="${anchor}" fill="#7084a3" font-size="9" font-family="monospace">${esc(refData[i].d)}</text>`;
    });

    // Compact legend
    let lx = padL + 4;
    valid.forEach((s) => {
      svg += `<rect x="${lx}" y="4" width="8" height="2.5" fill="${s.color}"/>`;
      svg += `<text x="${lx + 11}" y="9" fill="#c7d6ec" font-size="8.5" font-family="monospace">${esc(s.label)}</text>`;
      lx += s.label.length * 5.6 + 24;
    });

    svg += `</svg>`;
    wrap.innerHTML = svg;
  }

  function renderCharts(charts) {
    if (!charts) return;
    const hy = charts.hy_oas || [];
    document.getElementById("chartHyVal").textContent = hy.length ? `Latest: ${hy[hy.length - 1].v.toFixed(2)}%` : "—";
    renderSvgChart(
      "chartHy",
      [{ label: "HY OAS %", data: hy, color: "#38bdf8" }],
      {
        yFmt: (v) => `${v.toFixed(1)}%`,
        refs: [
          { val: 4.0, label: "4% Watch", color: "#f59e0b" },
          { val: 5.0, label: "5% Stress", color: "#ef4444" },
          ...(Math.max(...hy.map((x) => x.v), 0) >= 6.0 ? [{ val: 7.0, label: "7% Crisis", color: "#dc2626" }] : []),
        ],
      }
    );

    const ndx = charts.ndx_dd || [];
    const qqqe = charts.qqqe_dd || [];
    const rsp = charts.rsp_dd || [];
    document.getElementById("chartEqVal").textContent = ndx.length
      ? `NDX ${ndx[ndx.length - 1].v.toFixed(1)}% | RSP ${rsp.length ? rsp[rsp.length - 1].v.toFixed(1) : "—"}%`
      : "—";
    renderSvgChart(
      "chartEq",
      [
        { label: "^NDX DD", data: ndx, color: "#ef4444" },
        { label: "QQQE DD", data: qqqe, color: "#f59e0b" },
        { label: "RSP DD", data: rsp, color: "#22c55e" },
      ],
      {
        yFmt: (v) => `${v.toFixed(0)}%`,
        refs: [
          { val: -10, label: "-10%", color: "#f59e0b" },
          { val: -20, label: "-20%", color: "#ef4444" },
        ],
      }
    );

    const stab = charts.stablecoins_usd_b || [];
    document.getElementById("chartStabVal").textContent = stab.length ? `$${stab[stab.length - 1].v.toFixed(1)}B` : "—";
    renderSvgChart(
      "chartStab",
      [{ label: "Stablecoins $B", data: stab, color: "#22c55e" }],
      { yFmt: (v) => `$${v.toFixed(0)}B` }
    );

    const corr = charts.btc_qqq_corr || [];
    const btcP = charts.btc_price || [];
    document.getElementById("chartBtcVal").textContent =
      `Corr ${corr.length ? corr[corr.length - 1].v.toFixed(2) : "—"} | BTC ${btcP.length ? "$" + Math.round(btcP[btcP.length - 1].v).toLocaleString() : "—"}`;
    renderSvgChart(
      "chartBtc",
      [{ label: "BTC–QQQ 30d Corr", data: corr, color: "#a78bfa" }],
      {
        yFmt: (v) => v.toFixed(2),
        refs: [
          { val: 0.35, label: "+0.35", color: "#f59e0b" },
          { val: 0.60, label: "+0.60 Lockstep", color: "#ef4444" },
        ],
      }
    );
  }

  function renderAudit(containerId, track) {
    const el = document.getElementById(containerId);
    const ul = (items) => `<ul>${(items || []).map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`;
    el.innerHTML = `
      <div><h3>Supporting Evidence</h3>${ul(track.supporting_evidence)}</div>
      <div><h3>Contradictory / Offsetting</h3>${ul(track.contradictory_evidence)}</div>
      ${track.missing_or_delayed && track.missing_or_delayed.length ? `<div><h3>Missing / Delayed / Proxy</h3>${ul(track.missing_or_delayed)}</div>` : ""}
      <div><h3>What Would Change This Tier</h3>${ul(track.what_would_change)}</div>
    `;
  }

  function renderEnvelope(env) {
    currentEnvelope = env;
    document.getElementById("modeBadge").textContent = env.mode || "UNKNOWN";
    document.getElementById("packMeta").textContent = `Pack #${env.pack_no ?? "—"}`;
    document.getElementById("dataTimeMeta").textContent = `Snapshot: ${env.timestamp_display_utc} | ${env.timestamp_sgt}`;

    const isStatic = env.mode === "STATIC_SNAPSHOT";
    document.getElementById("staticBanner").classList.toggle("hidden", !isStatic);
    document.getElementById("btnRefresh").disabled = false;
    document.getElementById("btnEditManual").disabled = false;
    document.getElementById("btnGithubRebuild").classList.toggle("hidden", isLocalServer);

    // Feed health pills
    const order = ["FRED", "YAHOO", "DEFILLAMA", "OKX", "DERIBIT", "MEMPOOL"];
    const fh = env.feeds_health || {};
    document.getElementById("feedPills").innerHTML = order
      .map((name) => {
        const st = fh[name] || "OFF";
        const cls = st === "ONLINE" ? "badge-ok" : (st === "FALLBACK" || st === "STALE" || st === "PARTIAL" ? "badge-warn" : "badge-err");
        return `<span class="badge ${cls}">${esc(name)}: ${esc(st)}</span>`;
      })
      .join("");

    // Staleness / error banner (>6h old or feed errors)
    const staleEl = document.getElementById("staleBanner");
    const ageH = (Date.now() - Date.parse(env.timestamp_utc)) / 3600000;
    const errs = Object.entries(env.feed_errors || {});
    if (ageH > 6 || errs.length > 0) {
      const msgs = [];
      if (ageH > 6) msgs.push(`Snapshot is ${ageH.toFixed(1)}h old (UTC reference).`);
      errs.forEach(([k, v]) => msgs.push(`${k}: ${v}`));
      staleEl.textContent = `Data Health Notice — ${msgs.join(" | ")}`;
      staleEl.classList.remove("hidden");
    } else {
      staleEl.classList.add("hidden");
    }

    // Hero cards
    const ai = env.ai_credit, btc = env.btc;
    const aiBadge = document.getElementById("aiTierBadge");
    aiBadge.textContent = ai.tier;
    aiBadge.className = `badge mono ${tierClass(ai.tier)}`;
    document.getElementById("aiCounts").textContent = `Conf: ${ai.confidence} • ${ai.red_count}R / ${ai.amber_count}A / ${ai.green_count}G`;
    document.getElementById("aiSummary").textContent = (ai.supporting_evidence || [""])[0];

    const btcBadge = document.getElementById("btcTierBadge");
    btcBadge.textContent = btc.tier;
    btcBadge.className = `badge mono ${tierClass(btc.tier)}`;
    document.getElementById("btcCounts").textContent = `Conf: ${btc.confidence} • ${btc.red_count}R / ${btc.amber_count}A / ${btc.green_count}G`;
    document.getElementById("btcSummary").textContent = (btc.supporting_evidence || [""])[0];

    document.getElementById("overallDiagnosis").textContent = env.overall_diagnosis;
    document.getElementById("overallBottom").textContent = env.bottom_line?.why_risk_check || "";
    const p2 = document.getElementById("phase2Badge");
    p2.textContent = `PHASE 2: ${env.phase2_decoupling ? "ACTIVE" : "INACTIVE"}`;
    p2.className = `badge mono ${env.phase2_decoupling ? "badge-accent" : "badge-neutral"}`;

    // Matrix table
    const tbody = document.getElementById("matrixBody");
    tbody.innerHTML = (env.indicators || [])
      .map((ind, idx) => {
        const cls = idx === 5 ? "divider" : "";
        const trackTag = ind.track === "AI_CREDIT" ? `<span style="color:#7dd3fc">AI/CRED</span>` : `<span style="color:#c4b5fd">BTC</span>`;
        const ovr = ind.is_override ? ` <span class="badge badge-warn">OVR</span>` : "";
        return `<tr class="${cls}">
          <td class="muted">${ind.id}</td>
          <td>${trackTag}</td>
          <td><span class="badge ${prioClass(ind.priority)}">${esc(ind.priority.slice(0, 4))}</span></td>
          <td>${esc(ind.name)}${ovr}</td>
          <td>${esc(ind.reading)}</td>
          <td class="muted">${esc(ind.velocity_note)}</td>
          <td><span class="badge ${statusClass(ind.status)}">${esc(ind.status)}</span></td>
          <td class="muted">${esc(ind.freshness)} • ${esc(ind.source)}</td>
        </tr>`;
      })
      .join("");

    // Evidence audits
    document.getElementById("aiConfPill").textContent = `CONF: ${ai.confidence}`;
    document.getElementById("btcConfPill").textContent = `CONF: ${btc.confidence}`;
    renderAudit("aiAuditBody", ai);
    renderAudit("btcAuditBody", btc);

    // Alerts
    const alerts = env.alerts || [];
    document.getElementById("alertCount").textContent = `${alerts.length} alerts`;
    document.getElementById("alertsBody").innerHTML = alerts.length
      ? alerts.slice(0, 10).map((a) => `
        <div class="alert-item sev-${esc(a.severity)}">
          <strong>[${esc(a.severity)}] ${esc(a.type)}</strong>
          <span class="muted"> • ${esc(a.timestamp_sgt)}</span><br/>
          ${esc(a.message)}
        </div>`).join("")
      : `<div class="muted">No state-transition alerts logged yet.</div>`;
  }

  function renderValidation(val) {
    const meta = document.getElementById("valMeta");
    const body = document.getElementById("valBody");
    if (!val || !val.episodes || !val.episodes.length) {
      meta.textContent = "Not generated";
      body.innerHTML = `<div class="muted mono">Run <code>python run.py --validate</code> to generate historical validation.</div>`;
      return;
    }
    meta.textContent = `${val.weeks_evaluated} wks • False-signal: ${val.false_signal_rate_pct}%`;
    const rows = val.episodes.map((e) => `
      <tr>
        <td>${esc(e.episode)}</td>
        <td>${esc(e.peak_ai_tier)}</td>
        <td>${esc(e.peak_btc_subtier)}</td>
        <td>${esc(e.peak_hy_oas)}</td>
        <td>${e.worst_ndx_dd_pct}%</td>
        <td>${e.worst_btc_dd_pct}%</td>
      </tr>`).join("");
    const lims = (val.limitations || []).map((l) => `<li>${esc(l)}</li>`).join("");
    body.innerHTML = `
      <table class="matrix-table mono">
        <thead><tr><th>Episode</th><th>Peak AI</th><th>BTC Sub</th><th>Peak HY OAS</th><th>NDX DD</th><th>BTC DD</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <ul class="muted" style="margin:8px 0 0;padding-left:16px;font-size:10px;line-height:1.4;">${lims}</ul>
    `;
  }

  async function tryFetchJson(urls) {
    for (const url of urls) {
      try {
        const res = await fetch(url, { cache: "no-store" });
        if (res.ok) return { url, data: await res.json() };
      } catch (_) {}
    }
    throw new Error("Unable to load dashboard data.");
  }

  async function boot() {
    updateClocks();
    setInterval(updateClocks, 1000);

    try {
      const latestRes = await tryFetchJson(["/api/latest", "data/latest.json"]);
      isLocalServer = latestRes.url === "/api/latest";
      renderEnvelope(latestRes.data);

      const chartsRes = await tryFetchJson(isLocalServer ? ["/api/charts", "data/charts.json"] : ["data/charts.json"]);
      renderCharts(chartsRes.data);

      const valRes = await tryFetchJson(isLocalServer ? ["/api/validation", "data/validation.json"] : ["data/validation.json"]);
      renderValidation(valRes.data);

      await prefetchPacket();
    } catch (err) {
      document.getElementById("overallDiagnosis").textContent = "Failed to load data";
      document.getElementById("overallBottom").textContent = String(err);
    }
  }

  function populateManualForm(m) {
    const src = m || {};
    document.getElementById("etfEnabled").checked = Boolean(src.etf_weekly_flows?.enabled);
    document.getElementById("etfFlows").value = (src.etf_weekly_flows?.weekly_net_usd_m || []).join(", ");
    document.getElementById("etfNote").value = src.etf_weekly_flows?.note || "";
    document.getElementById("aiEnabled").checked = Boolean(src.ai_infra?.enabled);
    document.getElementById("aiStatus").value = src.ai_infra?.status || "GREEN";
    document.getElementById("aiNote").value = src.ai_infra?.note || "";
    document.getElementById("trEnabled").checked = Boolean(src.btc_treasury?.enabled);
    document.getElementById("trStatus").value = src.btc_treasury?.status || "GREEN";
    document.getElementById("trNote").value = src.btc_treasury?.note || "";
    document.getElementById("mnEnabled").checked = Boolean(src.miners?.enabled);
    document.getElementById("mnStatus").value = src.miners?.status || "GREEN";
    document.getElementById("mnNote").value = src.miners?.note || "";
    document.getElementById("grEnabled").checked = Boolean(src.macro_growth_weakening?.enabled);
    document.getElementById("grWeak").checked = Boolean(src.macro_growth_weakening?.weakening);
    document.getElementById("grNote").value = src.macro_growth_weakening?.note || "";
  }

  // Copy AI Packet (uses pre-fetched text so clipboard runs synchronously inside user gesture)
  const btnCopyPacket = document.getElementById("btnCopyPacket");
  btnCopyPacket.addEventListener("click", async () => {
    let text = cachedPacketMd;
    if (!text) {
      try {
        const url = isLocalServer ? "/api/packet?format=md" : `data/packet.md?t=${Date.now()}`;
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error("Packet unavailable");
        text = await res.text();
        cachedPacketMd = text;
      } catch (err) {
        showToast(`Copy failed: ${err.message}`);
        return;
      }
    }
    const copied = await copyTextReliable(text, "Copy AI Packet (Press Ctrl+C)");
    if (copied) {
      btnCopyPacket.textContent = "Copied ✓";
      showToast("AI Packet copied (UTC + SGT)");
      setTimeout(() => { btnCopyPacket.textContent = "Copy AI Packet"; }, 2000);
    } else {
      showToast("Clipboard blocked — press Ctrl+C in popup");
    }
  });

  // Refresh (live re-fetch on local server, latest snapshot reload on GitHub Pages)
  document.getElementById("btnRefresh").addEventListener("click", async () => {
    const btn = document.getElementById("btnRefresh");
    btn.disabled = true;
    btn.textContent = "Refreshing...";
    try {
      if (isLocalServer) {
        const res = await fetch("/api/refresh", { method: "POST" });
        const data = await res.json();
        renderEnvelope(data);
        const cRes = await fetch("/api/charts", { cache: "no-store" });
        renderCharts(await cRes.json());
        await prefetchPacket();
        showToast("Live feeds refreshed");
      } else {
        const bust = Date.now();
        const [lRes, cRes, vRes] = await Promise.all([
          fetch(`data/latest.json?t=${bust}`, { cache: "no-store" }),
          fetch(`data/charts.json?t=${bust}`, { cache: "no-store" }),
          fetch(`data/validation.json?t=${bust}`, { cache: "no-store" }),
        ]);
        if (!lRes.ok) throw new Error(`HTTP ${lRes.status}`);
        const latest = await lRes.json();
        renderEnvelope(latest);
        if (cRes.ok) renderCharts(await cRes.json());
        if (vRes.ok) renderValidation(await vRes.json());
        await prefetchPacket();
        showToast(`Checked latest GitHub Pages snapshot (Pack #${latest.pack_no ?? "—"})`);
      }
    } catch (err) {
      showToast(`Refresh failed: ${err.message}`);
    } finally {
      btn.textContent = "Refresh";
      btn.disabled = false;
    }
  });

  // Manual Inputs Modal (save locally, or copy JSON + open GitHub Editor on Pages)
  const modal = document.getElementById("manualModal");
  document.getElementById("btnEditManual").addEventListener("click", async () => {
    if (isLocalServer) {
      const m = (await (await fetch("/api/manual", { cache: "no-store" })).json()) || {};
      populateManualForm(m);
      document.getElementById("manualStaticNote").classList.add("hidden");
      document.getElementById("btnOpenGithubManual").classList.add("hidden");
      document.getElementById("btnManualSubmit").textContent = "Save & Re-Score";
    } else {
      populateManualForm(currentEnvelope?.manual_inputs || {});
      document.getElementById("manualStaticNote").classList.remove("hidden");
      document.getElementById("btnOpenGithubManual").classList.remove("hidden");
      document.getElementById("btnManualSubmit").textContent = "Copy Updated JSON";
    }
    modal.classList.remove("hidden");
  });
  document.getElementById("btnCloseModal").addEventListener("click", () => modal.classList.add("hidden"));
  document.getElementById("btnClosePacketModal").addEventListener("click", () => {
    document.getElementById("packetModal").classList.add("hidden");
  });
  document.getElementById("manualForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const rawFlows = document.getElementById("etfFlows").value
      .split(",").map((s) => s.trim()).filter(Boolean).map(Number).filter((n) => Number.isFinite(n));
    const payload = {
      etf_weekly_flows: { enabled: document.getElementById("etfEnabled").checked, weekly_net_usd_m: rawFlows, note: document.getElementById("etfNote").value },
      ai_infra: { enabled: document.getElementById("aiEnabled").checked, status: document.getElementById("aiStatus").value, note: document.getElementById("aiNote").value },
      btc_treasury: { enabled: document.getElementById("trEnabled").checked, status: document.getElementById("trStatus").value, note: document.getElementById("trNote").value },
      miners: { enabled: document.getElementById("mnEnabled").checked, status: document.getElementById("mnStatus").value, note: document.getElementById("mnNote").value },
      macro_growth_weakening: { enabled: document.getElementById("grEnabled").checked, weakening: document.getElementById("grWeak").checked, note: document.getElementById("grNote").value },
    };
    if (isLocalServer) {
      const res = await fetch("/api/manual", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (res.ok) {
        const data = await res.json();
        renderEnvelope(data.latest);
        await prefetchPacket();
        modal.classList.add("hidden");
        showToast("Manual inputs saved & re-scored");
      } else {
        showToast("Failed to save manual inputs");
      }
    } else {
      const stamped = { ...nowUtcSgtFields(), ...payload };
      const jsonText = JSON.stringify(stamped, null, 2);
      const copied = await copyTextReliable(jsonText, "Copy config/manual_inputs.json (Press Ctrl+C)");
      if (copied) {
        showToast("Updated manual_inputs.json copied — paste in GitHub Editor");
      } else {
        showToast("Clipboard blocked — press Ctrl+C in popup");
      }
    }
  });

  boot();
})();
