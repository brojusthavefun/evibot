(() => {
  "use strict";

  const el = (id) => document.getElementById(id);
  const state = {
    initializedDefaults: false,
    checklists: [],
    selectedItemIds: new Set(),
    pinnedRunId: null,
    lastReportRunId: null,
    lastStatusState: null,
    lastAlertMsg: null,
  };

  function clearChildren(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function makeTag(text, cls) {
    const span = document.createElement("span");
    span.className = cls ? `tag ${cls}` : "tag";
    span.textContent = text;
    return span;
  }

  function formatTs(ts) {
    if (typeof ts !== "number" || !Number.isFinite(ts)) return "--";
    return new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false });
  }

  function showAlert(msg, isOk) {
    const box = el("alert-box");
    state.lastAlertMsg = msg || null;
    if (!msg) {
      box.classList.add("hidden");
      box.classList.remove("ok");
      box.textContent = "";
      return;
    }
    box.textContent = msg;
    box.classList.remove("hidden");
    box.classList.toggle("ok", Boolean(isOk));
  }

  function openModal(src, caption) {
    if (!src) return;
    el("modal-img").src = src;
    el("modal-caption").textContent = caption || "";
    el("img-modal").classList.remove("hidden");
  }

  async function apiJson(url, method, payload) {
    const opts = { method: method || "GET", headers: {} };
    if (payload !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(payload);
    }
    const resp = await fetch(url, opts);
    let data = {};
    try {
      data = await resp.json();
    } catch (_err) {
      data = {};
    }
    return { status: resp.status, data };
  }

  function buildStartPayload() {
    const manualIds = el("cfg-item-ids").value.trim();
    const itemIds = manualIds
      ? manualIds.split(",").map((s) => s.trim()).filter(Boolean)
      : Array.from(state.selectedItemIds);
    return {
      checklist_path: el("cfg-checklist").value || undefined,
      strategy: el("cfg-strategy").value,
      iot_scenario: el("cfg-iot").value,
      voice_port: el("cfg-voice").value,
      item_ids: itemIds,
    };
  }

  function syncItemInputFromSet() {
    el("cfg-item-ids").value = Array.from(state.selectedItemIds).join(",");
  }

  function renderChecklistChips() {
    const selectedPath = el("cfg-checklist").value;
    const entry = state.checklists.find((c) => c.path === selectedPath);
    const wrap = el("item-chips");
    clearChildren(wrap);
    if (!entry || !Array.isArray(entry.items)) return;

    for (const item of entry.items) {
      const chip = document.createElement("button");
      chip.type = "button";
      const uncal = !item.coord_status || item.coord_status.startsWith("placeholder");
      chip.className = "chip"
        + (state.selectedItemIds.has(item.id) ? " selected" : "")
        + (uncal ? " uncalibrated" : "");
      const suffix = uncal ? " [未标定]" : ` (${item.min_level || "?"})`;
      chip.textContent = `${item.id} · ${item.target_id || ""}${suffix}`;
      chip.addEventListener("click", () => {
        if (state.selectedItemIds.has(item.id)) {
          state.selectedItemIds.delete(item.id);
        } else {
          state.selectedItemIds.add(item.id);
        }
        syncItemInputFromSet();
        renderChecklistChips();
      });
      wrap.appendChild(chip);
    }
  }

  function updateChecklistDropdown(status) {
    const lists = Array.isArray(status.available_checklists) ? status.available_checklists : [];
    state.checklists = lists;
    const sel = el("cfg-checklist");
    const prevVal = sel.value;
    if (sel.options.length !== lists.length) {
      clearChildren(sel);
      for (const c of lists) {
        const opt = document.createElement("option");
        opt.value = c.path;
        opt.textContent = `${c.name} (${(c.items || []).length} 项)`;
        sel.appendChild(opt);
      }
    }
    if (!state.initializedDefaults && status.default_config) {
      const def = status.default_config;
      if (def.checklist_path && lists.some((c) => c.path === def.checklist_path)) {
        sel.value = def.checklist_path;
      }
      if (def.strategy) el("cfg-strategy").value = def.strategy;
      if (def.iot_scenario) el("cfg-iot").value = def.iot_scenario;
      if (def.voice_port) el("cfg-voice").value = def.voice_port;
      if (Array.isArray(def.item_ids) && def.item_ids.length) {
        state.selectedItemIds = new Set(def.item_ids);
        syncItemInputFromSet();
      }
      state.initializedDefaults = true;
    } else if (prevVal && lists.some((c) => c.path === prevVal)) {
      sel.value = prevVal;
    }
    renderChecklistChips();
  }

  function renderRunSelect(runs, activeRunId) {
    const sel = el("run-select");
    const prev = state.pinnedRunId || sel.value;
    clearChildren(sel);
    const liveOpt = document.createElement("option");
    liveOpt.value = "";
    liveOpt.textContent = activeRunId ? `当前 / 最新运行 (${activeRunId})` : "最新巡检报告";
    sel.appendChild(liveOpt);
    for (const r of runs || []) {
      const opt = document.createElement("option");
      opt.value = r.run_id;
      const sum = r.summary || {};
      opt.textContent = `${r.run_id} [${r.status}] (${sum.total_items || 0}项)`;
      sel.appendChild(opt);
    }
    if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
      sel.value = prev;
    } else {
      sel.value = "";
    }
  }

  function renderLiveCapture(cap) {
    const img = el("live-capture-img");
    const empty = el("live-capture-empty");
    const meta = el("live-capture-meta");
    if (!cap || !cap.rgb_path) {
      img.classList.add("hidden");
      empty.classList.remove("hidden");
      meta.textContent = "";
      return;
    }
    const url = `/api/capture?path=${encodeURIComponent(cap.rgb_path)}`;
    if (img.dataset.path !== cap.rgb_path) {
      img.src = url;
      img.dataset.path = cap.rgb_path;
    }
    img.classList.remove("hidden");
    empty.classList.add("hidden");
    img.onclick = () => openModal(url, cap.capture_id || cap.rgb_path);
    const skewMs = typeof cap.rgbd_skew_s === "number" ? `${(cap.rgbd_skew_s * 1000).toFixed(1)}ms` : "--";
    const dist = typeof cap.depth_min_m === "number" ? `${cap.depth_min_m.toFixed(2)}m` : "--";
    const occ = typeof cap.depth_occlusion === "number" ? cap.depth_occlusion.toFixed(2) : "--";
    meta.textContent = `${cap.capture_id || "--"} | 距 ${dist} | 遮挡 ${occ} | RGB-D差 ${skewMs}`;
  }

  function levelBadgeClass(level) {
    if (level === "L0_掠过") return "badge-l0";
    if (level === "L1_抵近") return "badge-l1";
    if (level === "L2_交叉") return "badge-l2";
    return "badge-l3";
  }

  function renderReport(report) {
    const container = el("records-container");
    const htmlLink = el("btn-export-html");
    const jsonLink = el("btn-export-json");

    if (!report) {
      el("report-provenance").textContent = "暂无报告";
      el("kpi-total").textContent = "0";
      el("kpi-l0").textContent = "0";
      el("kpi-l1").textContent = "0";
      el("kpi-l2").textContent = "0";
      el("kpi-l3").textContent = "0";
      el("kpi-sim").textContent = "0";
      htmlLink.classList.add("disabled");
      jsonLink.classList.add("disabled");
      clearChildren(container);
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = "尚无巡检报告记录，点击“启动巡检”或选择历史运行记录查看。";
      container.appendChild(empty);
      return;
    }

    const runId = report.run_id || "";
    const sum = report.summary || {};
    const prov = report.provenance || {};
    el("kpi-total").textContent = String(sum.total_items || 0);
    el("kpi-l0").textContent = String(sum.l0_count || 0);
    el("kpi-l1").textContent = String(sum.l1_count || 0);
    el("kpi-l2").textContent = String(sum.l2_count || 0);
    el("kpi-l3").textContent = String(sum.l3_count || 0);
    el("kpi-sim").textContent = String(sum.iot_simulated_count || 0);

    el("report-provenance").textContent =
      `${runId} | ${report.status || "--"} | 策略 ${report.strategy || "--"} | 耗时 ${report.duration_s ?? "--"}s`
      + ` | IoT=${prov.iot_source || "--"} | Voice=${prov.voice_port || "--"}`;

    if (runId) {
      htmlLink.href = `/api/reports/${encodeURIComponent(runId)}/html`;
      htmlLink.setAttribute("download", `evibot_report_${runId}.html`);
      htmlLink.classList.remove("disabled");
      jsonLink.href = `/api/reports/${encodeURIComponent(runId)}`;
      jsonLink.classList.remove("disabled");
    }

    clearChildren(container);
    const records = Array.isArray(report.records) ? report.records : [];
    if (!records.length) {
      const msg = document.createElement("div");
      msg.className = "muted";
      msg.textContent = report.status === "running" ? "巡检进行中，等待当前巡检项完成取证..." : "本轮无证据记录。";
      container.appendChild(msg);
      return;
    }

    for (const rec of records) {
      const card = document.createElement("article");
      const isL3 = rec.level === "L3_未确认";
      card.className = "record-card" + (isL3 ? " is-l3" : "");

      const top = document.createElement("div");
      top.className = "record-top";
      const h3 = document.createElement("h3");
      h3.textContent = rec.item_id || "--";
      top.appendChild(h3);

      const b = document.createElement("span");
      b.className = `badge ${levelBadgeClass(rec.level)}`;
      b.textContent = rec.level || "--";
      top.appendChild(b);

      const meta = document.createElement("span");
      meta.className = "muted mono";
      const conf = typeof rec.confidence === "number" ? rec.confidence.toFixed(2) : "--";
      meta.textContent = `置信度 ${conf} | ${formatTs(rec.timestamp)}`;
      top.appendChild(meta);
      card.appendChild(top);

      const reasonP = document.createElement("div");
      reasonP.textContent = `判定：${rec.reason || "--"}`;
      card.appendChild(reasonP);

      const details = rec.details || {};
      const codes = Array.isArray(details.reason_codes) ? details.reason_codes : [];
      const codeRow = document.createElement("div");
      codeRow.appendChild(makeTag("原因码:"));
      if (codes.length) {
        for (const c of codes) codeRow.appendChild(makeTag(c));
      } else {
        codeRow.appendChild(makeTag("无"));
      }
      card.appendChild(codeRow);

      const iotQueries = Array.isArray(details.iot_queries) ? details.iot_queries : [];
      if (iotQueries.length) {
        const iotRow = document.createElement("div");
        for (const q of iotQueries) {
          iotRow.appendChild(makeTag(q.simulated ? "SIMULATED 模拟IoT" : "真实IoT", q.simulated ? "tag-sim" : ""));
          iotRow.appendChild(makeTag(q.stale ? "STALE 过期" : "FRESH", q.stale ? "tag-warn" : "tag-ok"));
          iotRow.appendChild(makeTag(`${q.device_id}.${q.metric}=${q.value}`));
        }
        card.appendChild(iotRow);
      }

      const voice = details.voice_inquiry;
      if (voice && typeof voice === "object") {
        const vRow = document.createElement("div");
        const ans = voice.transcript || voice.answer || "（无应答/超时）";
        vRow.appendChild(makeTag(`语音[${voice.status || "--"}]`));
        vRow.appendChild(makeTag(`问: ${voice.prompt || voice.question || "--"}`));
        vRow.appendChild(makeTag(`答: ${ans}`));
        card.appendChild(vRow);
      }

      const caps = Array.isArray(details.captures) && details.captures.length
        ? details.captures
        : (details.capture ? [details.capture] : []);
      if (caps.length) {
        const grid = document.createElement("div");
        grid.className = "thumb-grid";
        for (const cap of caps) {
          if (!cap || !cap.rgb_path) continue;
          const box = document.createElement("div");
          box.className = "thumb";
          const img = document.createElement("img");
          const url = `/api/capture?path=${encodeURIComponent(cap.rgb_path)}`;
          img.src = url;
          img.alt = cap.capture_id || "capture";
          img.addEventListener("click", () => openModal(url, cap.capture_id || cap.rgb_path));
          box.appendChild(img);
          const cm = document.createElement("div");
          cm.className = "thumb-meta mono";
          const dm = typeof cap.depth_min_m === "number" ? `${cap.depth_min_m.toFixed(2)}m` : "--";
          const occ = typeof cap.depth_occlusion === "number" ? cap.depth_occlusion.toFixed(2) : "--";
          cm.textContent = `${cap.capture_id || "--"} (${dm}, 遮挡 ${occ})`;
          box.appendChild(cm);
          grid.appendChild(box);
        }
        card.appendChild(grid);
      }

      const traceDet = document.createElement("details");
      traceDet.className = "trace-box";
      const sumEl = document.createElement("summary");
      const tools = (details.trace || []).map((t) => t.tool).filter(Boolean).join(" -> ");
      sumEl.textContent = `工具链轨迹与决策细节 (${tools || "无"})`;
      traceDet.appendChild(sumEl);
      const pre = document.createElement("pre");
      pre.textContent = JSON.stringify({
        trace: (details.trace || []).map((t) => ({ step: t.step, tool: t.tool, error: t.error || null })),
        nbv_decisions: details.nbv_decisions || [],
        fusion: details.fusion || null,
      }, null, 2);
      traceDet.appendChild(pre);
      card.appendChild(traceDet);

      container.appendChild(card);
    }
  }

  function renderStatus(st) {
    const active = st.active_run || null;
    const robotEl = el("robot-id");
    robotEl.textContent = (active && active.run_id) ? `run: ${active.run_id}` : "wheeltec-s100plus";

    const badge = el("state-badge");
    badge.textContent = String(st.state || "idle").toUpperCase();
    badge.className = `badge state-${st.state || "idle"}`;

    el("stop-latch-badge").classList.toggle("hidden", !st.stop_latched);

    const bat = st.battery || {};
    const batVal = el("battery-val");
    batVal.textContent = typeof bat.voltage_v === "number" ? `${bat.voltage_v.toFixed(2)} V` : "-- V";
    batVal.parentElement.classList.toggle("warn", Boolean(bat.low_voltage));

    if (active) {
      const cur = st.current_item_id ? ` · 当前 ${st.current_item_id}` : "";
      el("progress-val").textContent = `${active.completed_items || 0}/${active.total_items || 0}${cur}`;
    } else {
      el("progress-val").textContent = "--";
    }

    el("light-transport").classList.toggle("ready", Boolean(st.transport_ready));
    el("light-vision").classList.toggle("ready", Boolean(st.vision_ready));
    el("light-voice").classList.toggle("ready", Boolean(st.voice_ready));

    const busy = st.state === "running" || st.state === "stopping";
    el("btn-start").disabled = busy || Boolean(st.stop_latched);
    el("btn-reset").disabled = st.state === "running";

    const pose = st.pose;
    el("pose-val").textContent = pose
      ? `(${pose.x.toFixed(2)}, ${pose.y.toFixed(2)}, ${pose.theta.toFixed(2)})`
      : "--";
    const scan = st.scan_sectors || {};
    el("scan-front").textContent = typeof scan.front_min_m === "number" ? `${scan.front_min_m.toFixed(2)} m` : "-- m";
    el("scan-left").textContent = typeof scan.left_min_m === "number" ? `${scan.left_min_m.toFixed(2)} m` : "-- m";
    el("scan-right").textContent = typeof scan.right_min_m === "number" ? `${scan.right_min_m.toFixed(2)} m` : "-- m";

    if (Array.isArray(st.preflight_errors) && st.preflight_errors.length) {
      showAlert(`预检阻断发车: ${st.preflight_errors.join("; ")}`, false);
    } else if (st.last_error) {
      showAlert(`运行异常: ${st.last_error}`, false);
    } else if (st.stop_latched) {
      showAlert(`已急停并保持停止状态（原因: ${st.stop_reason || "operator_stop"}）。请先点“复位”再启动。`, false);
    }

    updateChecklistDropdown(st);
    renderLiveCapture(st.last_capture);
    renderRunSelect(st.recent_runs, active ? active.run_id : null);
    state.lastStatusState = st.state;
  }

  async function refreshReport() {
    const runId = state.pinnedRunId;
    const url = runId ? `/api/reports/${encodeURIComponent(runId)}` : "/api/report";
    const { status, data } = await apiJson(url, "GET");
    if (status === 200 && data.report) {
      renderReport(data.report);
    } else if (!runId) {
      renderReport(null);
    }
  }

  async function pollOnce() {
    try {
      const { status, data } = await apiJson("/api/status", "GET");
      if (status === 200) {
        renderStatus(data);
        await refreshReport();
      }
    } catch (_err) {
      showAlert("无法连接控制后端，请检查服务进程状态。", false);
    }
  }

  el("btn-preflight").addEventListener("click", async () => {
    const { status, data } = await apiJson("/api/preflight", "POST", buildStartPayload());
    if (status === 200 && data.ok) {
      showAlert(`预检通过 (${(data.selected_item_ids || []).join(",")})，可以发车。`, true);
    } else {
      showAlert(`预检未通过: ${(data.errors || []).join("; ")}`, false);
    }
  });

  el("btn-start").addEventListener("click", async () => {
    state.pinnedRunId = null;
    showAlert("", true);
    const { status, data } = await apiJson("/api/start", "POST", buildStartPayload());
    if (status === 202 && data.ok) {
      showAlert(`已启动巡检任务: ${data.run_id}`, true);
    } else {
      const errs = data.preflight_errors ? data.preflight_errors.join("; ") : (data.error || "start_failed");
      showAlert(`启动被拒绝 (${status}): ${errs}`, false);
    }
    await pollOnce();
  });

  el("btn-stop").addEventListener("click", async () => {
    const { data } = await apiJson("/api/stop", "POST", { reason: "ui_estop_button" });
    if (data && data.status) {
      renderStatus(data.status);
    }
    await refreshReport();
  });

  el("btn-reset").addEventListener("click", async () => {
    const { status, data } = await apiJson("/api/reset", "POST", {});
    if (status === 200 && data.ok) {
      showAlert("已复位至 IDLE（不会自动续跑任务）。", true);
    } else {
      showAlert(`复位被拒绝: ${data.error || "reset_failed"}`, false);
    }
    await pollOnce();
  });

  el("cfg-checklist").addEventListener("change", () => {
    state.selectedItemIds.clear();
    syncItemInputFromSet();
    renderChecklistChips();
  });

  el("cfg-item-ids").addEventListener("input", () => {
    const parts = el("cfg-item-ids").value.split(",").map((s) => s.trim()).filter(Boolean);
    state.selectedItemIds = new Set(parts);
    renderChecklistChips();
  });

  el("btn-items-all").addEventListener("click", () => {
    const entry = state.checklists.find((c) => c.path === el("cfg-checklist").value);
    state.selectedItemIds = new Set((entry && entry.items ? entry.items : []).map((i) => i.id));
    syncItemInputFromSet();
    renderChecklistChips();
  });

  el("btn-items-clear").addEventListener("click", () => {
    state.selectedItemIds.clear();
    syncItemInputFromSet();
    renderChecklistChips();
  });

  el("run-select").addEventListener("change", async () => {
    state.pinnedRunId = el("run-select").value || null;
    await refreshReport();
  });

  el("modal-close").addEventListener("click", () => el("img-modal").classList.add("hidden"));
  el("img-modal").addEventListener("click", (ev) => {
    if (ev.target === el("img-modal")) el("img-modal").classList.add("hidden");
  });

  pollOnce();
  setInterval(pollOnce, 1000);
})();
