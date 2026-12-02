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
    activeRunId: null,
    reportRequest: 0,
    starting: false,
    online: false,
    stopVersion: 0,
    stopLatched: false,
  };
  const declaredMode = new URLSearchParams(globalThis.location ? globalThis.location.search : "").get("demo_mode");
  el("source-mode").textContent = declaredMode === "simulated"
    ? "SIMULATED · 启动器声明为模拟演示；电压、导航和视觉数据不属于实机验收"
    : declaredMode === "real_cloud"
      ? "启动器声明为真机云语音配置；硬件与收音验收仍须单独核对"
      : "运行模式未核验；请与启动日志核对，当前数值不构成实机验收";
  const simulatedCaptureNotice = declaredMode === "simulated" ? "模拟占位图，非相机实拍" : "";
  el("live-capture-source").textContent = simulatedCaptureNotice;
  el("live-capture-source").classList.toggle("hidden", !simulatedCaptureNotice);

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
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    const opts = { method: method || "GET", headers: {}, signal: controller.signal };
    if (payload !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(payload);
    }
    try {
      const resp = await fetch(url, opts);
      const data = await resp.json();
      return { status: resp.status, data };
    } finally { clearTimeout(timeout); }
  }

  async function action(button, label, fn) {
    if (button.disabled) return;
    button.disabled = true;
    try { await fn(); }
    catch (err) { showAlert(`${label}未确认：${err.name === "AbortError" ? "请求超时" : "连接或响应失败"}。未自动重试，请核对后台状态。`, false); }
    finally {
      button.disabled = button.id === "btn-start" && (!state.online || state.starting
        || state.stopLatched || ["running", "stopping"].includes(state.lastStatusState));
    }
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
      img.onload = img.onerror = img.onclick = null;
      img.classList.add("hidden");
      empty.classList.remove("hidden");
      empty.textContent = "等待巡检取证抓拍图像...";
      meta.textContent = "";
      img.removeAttribute("src");
      delete img.dataset.path;
      delete img.dataset.captureId;
      delete img.dataset.failed;
      return;
    }
    const url = `/api/capture?path=${encodeURIComponent(cap.rgb_path)}`;
    const captureId = cap.capture_id || "";
    if (img.dataset.path !== cap.rgb_path || img.dataset.captureId !== captureId) {
      img.dataset.path = cap.rgb_path;
      img.dataset.captureId = captureId;
      delete img.dataset.failed;
      img.onload = () => {
        if (img.dataset.path !== cap.rgb_path || img.dataset.captureId !== captureId) return;
        delete img.dataset.failed;
        img.classList.remove("hidden");
        empty.classList.add("hidden");
      };
      img.onerror = () => {
        if (img.dataset.path !== cap.rgb_path || img.dataset.captureId !== captureId) return;
        img.dataset.failed = "true";
        img.classList.add("hidden");
        empty.textContent = "图片加载失败；请核对图片文件与访问路径。";
        empty.classList.remove("hidden");
      };
      img.src = url;
    }
    img.classList.toggle("hidden", img.dataset.failed === "true");
    empty.classList.toggle("hidden", img.dataset.failed !== "true");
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
      htmlLink.removeAttribute("href");
      jsonLink.removeAttribute("href");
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
      const clues = Array.isArray(details.abnormal_clues) ? details.abnormal_clues.filter(Boolean) : [];
      const clueRow = document.createElement("div");
      clueRow.appendChild(makeTag("异常线索:"));
      if (clues.length) {
        for (const c of clues) clueRow.appendChild(makeTag(String(c), "tag-warn"));
      } else {
        clueRow.appendChild(makeTag("无"));
      }
      card.appendChild(clueRow);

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
          iotRow.appendChild(makeTag(q.simulated === true ? "SIMULATED 模拟IoT" : (q.simulated === false ? "非模拟IoT（来源声明）" : "IoT来源未标注"), q.simulated === true ? "tag-sim" : ""));
          const invalid = Boolean(q.error_message) || q.value == null;
          iotRow.appendChild(makeTag(q.stale ? "STALE 过期" : (invalid ? "无有效读数" : (q.stale === false ? "FRESH" : "时效未核验")), q.stale || invalid || q.stale !== false ? "tag-warn" : "tag-ok"));
          if (q.error_message) iotRow.appendChild(makeTag(q.error_message, "tag-warn"));
          iotRow.appendChild(makeTag(`${q.device_id}.${q.metric}=${q.value}`));
        }
        card.appendChild(iotRow);
      }

      const voice = details.voice_inquiry;
      if (voice && typeof voice === "object") {
        const vRow = document.createElement("div");
        const ans = voice.human_transcript || "（未取得可核验的人声转写）";
        vRow.appendChild(makeTag(`语音[${voice.status || "--"}]`));
        vRow.appendChild(makeTag(`问: ${voice.dispatched_question || voice.requested_question || voice.prompt || voice.question || "--"}`));
        vRow.appendChild(makeTag(`答: ${ans}`));
        vRow.appendChild(makeTag(`帮助意图: ${voice.help_state || "unknown"}`));
        vRow.appendChild(makeTag(`转写置信度: ${voice.transcript_confidence ?? "未提供（未校准）"}`));
        const note = document.createElement("div");
        note.className = "muted";
        note.textContent = "拒绝帮助不等同现场安全；帮助意图仅作路由提示。";
        vRow.appendChild(note);
        const binding = document.createElement("div");
        binding.className = "muted mono";
        const scene = voice.scene || {};
        binding.textContent = Object.entries({request_id: voice.request_id, item_id: voice.item_id,
          capture_id: scene.capture_id, image_sha256: scene.image_sha256, audio_sha256: voice.audio_sha256,
          record_path: voice.record_path, error_code: voice.error_code}).filter(([,v]) => v != null)
          .map(([k,v]) => `${k}: ${v}`).join(" | ");
        vRow.appendChild(binding);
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
          if (simulatedCaptureNotice) {
            const notice = document.createElement("div");
            notice.className = "capture-source";
            notice.textContent = simulatedCaptureNotice;
            box.appendChild(notice);
          }
          const img = document.createElement("img");
          const url = `/api/capture?path=${encodeURIComponent(cap.rgb_path)}`;
          img.alt = cap.capture_id || "capture";
          const error = document.createElement("div");
          error.className = "capture-load-error";
          error.classList.add("hidden");
          error.setAttribute("role", "status");
          error.textContent = "图片加载失败；请核对图片文件与访问路径。";
          img.addEventListener("error", () => {
            img.classList.add("hidden");
            error.classList.remove("hidden");
          });
          img.addEventListener("click", () => openModal(url, cap.capture_id || cap.rgb_path));
          img.src = url;
          box.appendChild(img);
          box.appendChild(error);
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

  function classifyBattery(bat) {
    const v = bat && typeof bat.voltage_v === "number" && Number.isFinite(bat.voltage_v) ? bat.voltage_v : null;
    if (v === null) {
      return { level: 0, tier: "unknown", label: "--", pillClass: "", aria: "电池电量未知" };
    }
    if (Boolean(bat && bat.low_voltage) || v < 22.8) {
      return { level: 1, tier: "low", label: "低电告警", pillClass: "danger", aria: `低电告警 ${v.toFixed(2)} V` };
    }
    if (v < 23.5) {
      return { level: 2, tier: "warn", label: "偏低(建议充电)", pillClass: "warn", aria: `电量偏低 ${v.toFixed(2)} V` };
    }
    if (v < 24.0) {
      return { level: 3, tier: "ok", label: "充足", pillClass: "", aria: `电量充足 ${v.toFixed(2)} V` };
    }
    if (v >= 25.0) {
      return { level: 4, tier: "chg", label: "满电(核查拔线)", pillClass: "chg", aria: `满电或充电中 ${v.toFixed(2)} V` };
    }
    return { level: 4, tier: "ok", label: "满电", pillClass: "", aria: `满电 ${v.toFixed(2)} V` };
  }

  function renderBattery(bat) {
    const batVal = el("battery-val");
    const batIcon = el("battery-icon");
    const batTier = el("battery-tier");
    const batPill = el("battery-pill") || (batVal ? batVal.closest(".pill") : null);
    const hasVoltage = bat && typeof bat.voltage_v === "number" && Number.isFinite(bat.voltage_v);
    if (batVal) {
      batVal.textContent = hasVoltage
        ? `${bat.voltage_v.toFixed(2)} V${declaredMode === "simulated" ? "（模拟）" : "（来源待核验）"}`
        : "-- V";
    }
    const info = classifyBattery(bat);
    if (batIcon) {
      batIcon.className = `bat-icon bat-level-${info.level}${info.tier !== "unknown" ? ` bat-tier-${info.tier}` : ""}`;
      batIcon.setAttribute("aria-label", info.aria);
    }
    if (batTier) {
      batTier.textContent = info.label;
      batTier.className = `bat-tier${info.tier !== "unknown" ? ` tier-${info.tier}` : ""}`;
    }
    if (batPill) {
      batPill.classList.toggle("warn", info.pillClass === "warn");
      batPill.classList.toggle("danger", info.pillClass === "danger");
      batPill.classList.toggle("chg", info.pillClass === "chg");
    }
  }

  function renderStatus(st) {
    const active = st.active_run || null;
    state.activeRunId = active ? active.run_id : null;
    state.online = true;
    state.stopLatched = Boolean(st.stop_latched);
    el("control-connection").textContent = "控制后端在线";
    const voiceMode = (st.default_config || {}).voice_port;
    el("voice-mode").textContent = voiceMode === "local_ipc"
      ? `云识别需联网 · IPC ${st.voice_ready ? "就绪" : "未就绪"}；收音待现场验证`
      : "语音未启用 · 当前未验证收音/云请求";
    const robotEl = el("robot-id");
    robotEl.textContent = (active && active.run_id) ? `run: ${active.run_id}` : "wheeltec-s100plus";

    const badge = el("state-badge");
    badge.textContent = String(st.state || "idle").toUpperCase();
    badge.className = `badge state-${st.state || "idle"}`;

    el("stop-latch-badge").classList.toggle("hidden", !st.stop_latched);

    renderBattery(st.battery || {});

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
    el("btn-start").disabled = state.starting || busy || Boolean(st.stop_latched);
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
    const activeId = state.activeRunId;
    const request = ++state.reportRequest;
    const url = runId ? `/api/reports/${encodeURIComponent(runId)}` : "/api/report";
    try {
      const { status, data } = await apiJson(url, "GET");
      if (request !== state.reportRequest || runId !== state.pinnedRunId || activeId !== state.activeRunId) return;
      if (status === 200 && data.ok && data.report && (!activeId || runId || data.report.run_id === activeId)) {
        renderReport(data.report);
      } else {
        renderReport(null);
        el("report-provenance").textContent = status === 404 ? (runId ? "所选报告不存在" : "尚无报告") : "本轮报告尚不可用";
      }
    } catch (err) {
      if (request === state.reportRequest) {
        renderReport(null);
        el("report-provenance").textContent = "报告获取失败；未显示旧轮结果";
      }
    }
  }

  async function pollOnce() {
    try {
      const { status, data } = await apiJson("/api/status", "GET");
      if (status !== 200) throw new Error("status_failed");
      renderStatus(data);
      await refreshReport();
    } catch (_err) {
      state.online = false;
      ++state.reportRequest;
      el("control-connection").textContent = "控制后端连接失败";
      el("voice-mode").textContent = "语音状态未知；控制后端离线";
      for (const id of ["light-transport", "light-vision", "light-voice"]) el(id).classList.remove("ready");
      el("state-badge").textContent = "状态未知";
      for (const id of ["battery-val", "progress-val", "pose-val", "scan-front", "scan-left", "scan-right"]) el(id).textContent = "--";
      renderBattery(null);
      el("btn-start").disabled = true;
      el("btn-reset").disabled = true;
      renderLiveCapture(null);
      renderReport(null);
      showAlert("无法连接控制后端；停止状态未确认，请使用现场停止手段并检查后台。", false);
    }
  }

  el("btn-preflight").addEventListener("click", () => action(el("btn-preflight"), "预检", async () => {
    const { status, data } = await apiJson("/api/preflight", "POST", buildStartPayload());
    showAlert(status === 200 && data.ok
      ? `预检通过 (${(data.selected_item_ids || []).join(",")})，可以发车。`
      : `预检未通过: ${(data.errors || [data.error || "未知错误"]).join("; ")}`, status === 200 && data.ok);
  }));

  el("btn-start").addEventListener("click", () => action(el("btn-start"), "启动", async () => {
    state.starting = true;
    const stopVersion = state.stopVersion;
    try {
      const { status, data } = await apiJson("/api/start", "POST", buildStartPayload());
      if (status === 202 && data.ok) {
        if (stopVersion !== state.stopVersion) {
          showAlert("启动响应晚于停止请求；保留停止状态，请核对后台。", false);
          return;
        }
        state.lastStatusState = "running";
        state.pinnedRunId = null;
        state.activeRunId = data.run_id;
        ++state.reportRequest;
        renderReport(null);
        renderLiveCapture(null);
        showAlert(`已接收巡检任务: ${data.run_id}`, true);
      } else {
        showAlert(`启动被拒绝 (${status}): ${(data.preflight_errors || [data.error || "start_failed"]).join("; ")}`, false);
      }
    } finally { state.starting = false; }
  }));

  el("btn-stop").addEventListener("click", () => action(el("btn-stop"), "停止", async () => {
    ++state.stopVersion;
    const { status, data } = await apiJson("/api/stop", "POST", { reason: "ui_estop_button" });
    if (status === 200 && data.ok && data.status && data.status.stop_latched) {
      renderStatus(data.status);
      showAlert("后端已锁存停止；实际停车按现场核验。复位不会自动续跑。", false);
    } else { showAlert("停止未确认，请核对后台与现场停车状态。", false); }
  }));

  el("btn-reset").addEventListener("click", () => action(el("btn-reset"), "复位", async () => {
    const { status, data } = await apiJson("/api/reset", "POST", {});
    showAlert(status === 200 && data.ok ? "已复位至 IDLE（不会自动续跑任务）。"
      : `复位被拒绝: ${data.error || "reset_failed"}`, status === 200 && data.ok);
  }));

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
    ++state.reportRequest;
    renderReport(null);
    await refreshReport();
  });

  el("modal-close").addEventListener("click", () => el("img-modal").classList.add("hidden"));
  el("img-modal").addEventListener("click", (ev) => {
    if (ev.target === el("img-modal")) el("img-modal").classList.add("hidden");
  });

  async function pollLoop() {
    await pollOnce();
    setTimeout(pollLoop, 1000);
  }
  pollLoop();
})();
