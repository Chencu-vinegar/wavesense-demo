/* WaveSense dashboard + settings. No framework. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const page = document.body.dataset.page || "dashboard";
  const API_BASE = location.protocol === "file:" ? "http://127.0.0.1:8080" : "";
  const apiUrl = (path) => API_BASE + path;

  let toastTimer = null;
  let lastEventCount = -1;
  let lastFrameCount = null;
  let lastFrameAt = 0;
  let lastFps = 0;

  // ---------- common ----------
  function toast(text, kind = "") {
    const el = $("toast");
    if (!el) return;
    el.textContent = text;
    el.className = "toast show " + kind;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = "toast " + kind; }, 3800);
  }

  async function request(path, options = {}, timeout = 9000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const res = await fetch(apiUrl(path), { ...options, signal: controller.signal });
      const text = await res.text();
      let data = {};
      try { data = text ? JSON.parse(text) : {}; } catch { data = { error: text }; }
      if (!res.ok) throw new Error(data.error || data.msg || `HTTP ${res.status}`);
      return data;
    } catch (err) {
      if (err.name === "AbortError") throw new Error("请求超时");
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  function setLine(id, text, kind = "") {
    const el = $(id);
    if (!el) return;
    el.textContent = text || "";
    el.className = "status-line " + kind;
  }

  function fmtEnergy(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
    const n = Number(v);
    if (n === 0) return "0";
    if (n >= 1e3) return n.toExponential(2).replace("e+", "e");
    return n.toFixed(0);
  }



  function modeText(s) {
    if (s.mode === "live") return "实时";
    if (s.mode === "replay") return s.finished ? "回放结束" : "回放";
    return s.mode || "—";
  }

  function sourceText(s) {
    return s.source_name ? `${modeText(s)} · ${s.source_name}` : modeText(s);
  }

  function rgbToHex(rgb) {
    return "#" + rgb.slice(0, 3).map(v => Number(v).toString(16).padStart(2, "0")).join("");
  }

  function hexToRgb(hex) {
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
    return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [255, 214, 102];
  }

  function updateColorFields() {
    const mode = $("lightColorMode") ? $("lightColorMode").value : "temp";
    if ($("lightTempField")) $("lightTempField").style.display = mode === "temp" ? "" : "none";
    if ($("lightRgbField")) $("lightRgbField").style.display = mode === "rgb" ? "" : "none";
  }

  // ---------- dashboard ----------
  function renderDashboard(s) {
    const latest = s.latest || {};
    const light = s.light || {};
    const hasData = !!s.latest;
    const present = !!latest.presence;

    $("modeBadge").textContent = sourceText(s);
    $("modeBadge").className = "badge " + (s.mode === "live" ? "ok" : "warn");
    $("runInfo").textContent = sourceText(s);
    $("dot").className = "dot " + (s.mode === "live" ? "live" : "warn");

    const card = $("presenceCard");
    card.dataset.state = hasData ? (present ? "present" : "empty") : "unknown";
    $("presenceState").textContent = hasData ? (present ? "有人" : "无人") : "—";
    $("presenceSub").textContent = hasData
      ? (present ? "雷达判定当前有人，自动控制会开灯。" : "雷达判定当前无人，按延时关灯。")
      : "等待雷达或文件回放数据。";

    const now = performance.now();
    if (lastFrameCount !== null && now > lastFrameAt) {
      const delta = (s.frame_count || 0) - lastFrameCount;
      lastFps = delta >= 0 ? delta / ((now - lastFrameAt) / 1000) : 0;
    }
    lastFrameCount = s.frame_count || 0;
    lastFrameAt = now;
    const isLive = s.mode === "live";
    $("liveDot").className = "live-dot " + (isLive ? "on" : s.mode === "replay" ? "warn" : "");
    $("liveText").textContent = isLive ? "实时监测中" : s.mode === "replay" ? "回放中" : "未启动";
    const motion = $("liveMotion");
    if (motion) {
      motion.className = "action-level lv" + Number(latest.motion_level || 0);
      $("liveMotionLabel").textContent = hasData ? (latest.motion_label || "—") : "—";
    }
    $("liveFps").textContent = isLive ? `${Math.round(lastFps)} fps` : "— fps";

    const startBtn = $("startBtn");
    if (startBtn && !startBtn.dataset.busy) {
      startBtn.textContent = isLive ? "实时中" : "启动实时";
      startBtn.title = isLive ? "点击重新连接" : "启动实时串口";
      startBtn.classList.toggle("live", isLive);
      startBtn.classList.toggle("primary", !isLive);
    }

    const inferredOn = light.on === true ? true
      : light.on === false ? false
      : (light.last_result && light.last_result.ok && light.last_result.action === "开灯") ? true
      : (light.last_result && light.last_result.ok && light.last_result.action === "关灯") ? false
      : null;
    const on = inferredOn === true;
    const lightCard = $("lightCard");
    lightCard.dataset.state = on ? "on" : "off";
    const lampTag = $("lampTag");
    if (lampTag) {
      lampTag.textContent = inferredOn === true ? "ON" : inferredOn === false ? "OFF" : "?";
      lampTag.className = "lamp-tag " + (inferredOn === true ? "on" : inferredOn === false ? "off" : "unknown");
    }
    $("lightState").textContent = inferredOn === true ? "已开灯" : inferredOn === false ? "已关灯" : light.configured ? "已连接" : "状态未知";
    $("lightBadge").textContent = !light.configured ? "未配置" : light.reachable === false ? "离线" : "在线";
    $("lightBadge").className = "badge " + (!light.configured ? "warn" : light.reachable === false ? "bad" : "ok");

    let lightText = "";
    if (light.last_error) lightText = light.last_error;
    else if (light.last_result) lightText = `最近${light.last_result.action}：${light.last_result.msg}`;
    else if (light.configured) lightText = "自动控制已就绪";
    else lightText = "请到设置页填写灯泡 IP";
    setLine("lightStatus", lightText, light.last_error ? "err" : light.configured ? "ok" : "");

    const auto = $("autoToggle");
    if (auto && document.activeElement !== auto) auto.checked = !!s.auto_enabled;
  }

  function renderData(s) {
    const latest = s.latest || {};
    const det = s.detector || {};

    $("runInfo").textContent = `${sourceText(s)} · ${s.frame_count || 0} 帧`;
    $("dot").className = "dot " + (s.mode === "live" ? "live" : "warn");

    $("metricRange").textContent = fmtEnergy(latest.short_range_energy);
    $("metricLift").textContent = latest.baseline_ready
      ? `基线 ${fmtEnergy(latest.baseline_range)} · 抬升 ${(latest.range_lift || 1).toFixed(2)}×`
      : "空房基线未学习";
    $("metricMotion").textContent = fmtEnergy(latest.short_motion_energy);
    $("metricFar").textContent = latest.far_gate_ratio !== undefined
      ? `${(latest.far_gate_ratio * 100).toFixed(0)}%`
      : "—";
    $("metricGap").textContent = latest.frames_since_active !== undefined
      ? `${latest.frames_since_active}`
      : "—";
    $("metricGapSub").textContent = det.leave_gap_frames
      ? `离开阈值 ${det.leave_gap_frames} 帧`
      : "连续无活动帧数";

    drawChart(s.series || []);
    $("serverTime").textContent = `更新 ${new Date().toLocaleTimeString()}`;

    if ((s.event_count || 0) !== lastEventCount) {
      lastEventCount = s.event_count || 0;
      loadEvents();
    }
  }

  function drawChart(series) {
    const canvas = $("chart");
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 600;
    const h = canvas.clientHeight || 180;
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    if (!series || series.length < 2) {
      ctx.fillStyle = "#9ca3af";
      ctx.font = "12px sans-serif";
      ctx.fillText("等待曲线数据…", 10, h / 2);
      return;
    }

    let max = 1;
    for (const p of series) max = Math.max(max, p.range || 0, p.motion || 0);
    const padL = 2, padR = 2, padT = 8, padB = 8;
    const cw = w - padL - padR, ch = h - padT - padB;

    // presence background
    let start = null;
    for (let i = 0; i < series.length; i++) {
      const x = padL + (i / (series.length - 1)) * cw;
      if (series[i].presence) {
        if (start === null) start = x;
      } else if (start !== null) {
        ctx.fillStyle = "rgba(22,163,74,.09)";
        ctx.fillRect(start, padT, x - start, ch);
        start = null;
      }
    }
    if (start !== null) {
      ctx.fillStyle = "rgba(22,163,74,.09)";
      ctx.fillRect(start, padT, padL + cw - start, ch);
    }

    function line(key, color, width) {
      ctx.beginPath();
      for (let i = 0; i < series.length; i++) {
        const x = padL + (i / (series.length - 1)) * cw;
        const y = padT + ch - Math.min(1, (series[i][key] || 0) / max) * ch;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.stroke();
    }
    line("range", "#2563eb", 1.6);
    line("motion", "#ea580c", 1.4);

    ctx.fillStyle = "#9ca3af";
    ctx.font = "10px sans-serif";
    ctx.fillText(fmtEnergy(max), padL + 2, padT + 9);
  }

  async function loadEvents() {
    try {
      const events = await request("/api/events", { headers: {} });
      const list = $("events");
      if (!list) return;
      const visible = events.filter(e => e.kind === "进入" || e.kind === "离开");
      if (!visible.length) {
        list.innerHTML = '<li class="empty">暂无进出事件。</li>';
        return;
      }
      const frag = document.createDocumentFragment();
      for (const ev of visible.slice(-5).reverse()) {
        const li = document.createElement("li");
        li.className = "event " + (ev.presence ? "present" : "leave");
        const time = document.createElement("time");
        time.textContent = String(ev.time || "").slice(11, 19);
        const mark = document.createElement("span");
        mark.className = "mark";
        const p = document.createElement("p");
        p.textContent = ev.kind;
        li.append(time, mark, p);
        frag.appendChild(li);
      }
      list.replaceChildren(frag);
    } catch (e) {
      // 数据页轮询会显示连接状态，这里静默即可
    }
  }

  async function pollDashboard() {
    try {
      const s = await request("/api/state", { headers: {} }, 6000);
      $("dot").className = "dot live";
      renderDashboard(s);
    } catch (e) {
      $("dot").className = "dot bad";
      $("runInfo").textContent = "服务未连接";
      $("modeBadge").textContent = "离线";
      $("modeBadge").className = "badge bad";
    }
  }

  async function pollData() {
    try {
      const s = await request("/api/state", { headers: {} }, 6000);
      $("dot").className = "dot live";
      renderData(s);
    } catch (e) {
      $("dot").className = "dot bad";
      $("runInfo").textContent = "服务未连接";
    }
  }

  function bindDashboard() {
    $("startBtn").addEventListener("click", async () => {
      const btn = $("startBtn");
      if (btn.dataset.busy) return;
      btn.dataset.busy = "1";
      btn.disabled = true;
      btn.textContent = "启动中…";
      try {
        await request("/api/mode/live", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        }, 15000);
        toast("已进入实时监测", "ok");
        await pollDashboard();
      } catch (e) {
        toast(e.message || "启动失败", "err");
      } finally {
        delete btn.dataset.busy;
        btn.disabled = false;
      }
    });

    $("lightOn").addEventListener("click", () => lightAction("on", "已发送开灯"));
    $("lightOff").addEventListener("click", () => lightAction("off", "已发送关灯"));

    async function lightAction(action, label) {
      try {
        await request("/api/light", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action }),
        });
        toast(label, "ok");
        pollDashboard();
      } catch (e) { toast(e.message, "err"); }
    }

    $("autoToggle").addEventListener("change", async (e) => {
      const enabled = e.target.checked;
      try {
        await request("/api/auto", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled }),
        });
        toast(enabled ? "自动控制已开启" : "自动控制已关闭", "ok");
        pollDashboard();
      } catch (err) {
        e.target.checked = !enabled;
        toast(err.message, "err");
      }
    });
  }

  // ---------- settings ----------
  async function loadPorts() {
    try {
      const r = await request("/api/serial/ports", { headers: {} });
      const sel = $("portSelect");
      const current = sel.value;
      sel.innerHTML = "";
      if (!r.ports || !r.ports.length) {
        const o = document.createElement("option");
        o.value = "";
        o.textContent = "未找到串口";
        sel.appendChild(o);
        return;
      }
      for (const p of r.ports) {
        const o = document.createElement("option");
        o.value = p.device;
        o.textContent = `${p.device} · ${p.desc || ""}`;
        sel.appendChild(o);
      }
      if (current) sel.value = current;
    } catch (e) {
      setLine("liveStatus", "读取串口失败：" + e.message, "err");
    }
  }

  function applySettingsState(s) {
    const light = s.light || {};
    const det = s.detector || {};

    $("runInfo").textContent = `${sourceText(s)} · ${s.frame_count || 0} 帧`;
    $("dot").className = "dot " + (s.mode === "live" ? "live" : "warn");

    const ip = $("lightIp");
    if (document.activeElement !== ip) ip.value = light.ip || "";
    $("lightEnabled").checked = !!s.auto_enabled;
    const delay = $("lightOffDelay");
    if (document.activeElement !== delay && light.off_delay_sec !== undefined) {
      delay.value = light.off_delay_sec;
    }
    const pct = light.brightness !== null && light.brightness !== undefined
      ? Math.round(light.brightness * 100 / 255) : 78;
    const bright = $("lightBrightness");
    if (document.activeElement !== bright) bright.value = pct;
    $("lightBrightnessVal").textContent = pct + "%";
    $("lightColorMode").value = light.color_mode || "temp";
    const temp = light.colortemp || 2700;
    $("lightColorTemp").value = temp;
    $("lightColorTempVal").textContent = temp + "K";
    if (Array.isArray(light.rgb) && light.rgb.length >= 3) {
      $("lightRgb").value = rgbToHex(light.rgb);
    }
    updateColorFields();

    $("detActive").textContent = fmtEnergy(det.active_threshold);
    $("detFar").textContent = det.far_gate_ratio !== undefined ? `${(det.far_gate_ratio * 100).toFixed(1)}%` : "—";
    $("detMotion").textContent = fmtEnergy(det.motion_gate);
    $("detEnter").textContent = det.enter_frames !== undefined ? `${det.enter_frames} 帧` : "—";
    $("detLeave").textContent = det.leave_gap_frames !== undefined ? `${det.leave_gap_frames} 帧` : "—";
    $("baselineStatus").textContent = det.baseline_ready
      ? `已学习 · ${fmtEnergy(det.baseline_range)}`
      : "未学习";

    let status = "";
    if (light.last_error) status = light.last_error;
    else if (light.last_result) status = `最近${light.last_result.action}：${light.last_result.msg}`;
    else if (light.configured) status = `已配置 ${light.ip}:${light.port || 38899}`;
    else status = "未配置灯泡 IP";
    setLine("lightStatus", status, light.last_error ? "err" : light.configured ? "ok" : "");

    const auto = s.auto_enabled ? "自动控灯：开" : "自动控灯：关";
    const reach = light.reachable === false ? " · 灯泡离线" : "";
    const manual = light.manual_in ? ` · 手动保持 ${light.manual_in}s` : "";
    setLine("lightAutoStatus", auto + reach + manual,
      light.reachable === false ? "err" : "ok");

    $("eventCount").textContent = s.event_count || 0;
    if (s.mode === "live") {
      setLine("liveStatus", `已连接 ${s.source_name || "串口"} · ${s.frame_count || 0} 帧`, "ok");
    } else if (s.source_name) {
      setLine("liveStatus", `当前为回放：${s.source_name}`, "");
    }
    $("eventMode").textContent = sourceText(s);
    $("serverTime").textContent = `更新 ${new Date().toLocaleTimeString()}`;

    renderAnalysis(s.analysis);
  }

  async function pollSettings() {
    try {
      const s = await request("/api/state", { headers: {} }, 6000);
      applySettingsState(s);
    } catch (e) {
      $("dot").className = "dot bad";
      $("runInfo").textContent = "服务未连接";
    }
  }

  function renderAnalysis(a) {
    const card = $("analysisCard");
    if (!a) {
      card.style.display = "none";
      return;
    }
    card.style.display = "block";
    const values = [
      ["总帧数", a.total_frames],
      ["时长(秒)", a.duration_sec],
      ["有人占比", `${a.present_ratio}%`],
      ["进入/离开", `${a.enter_count} / ${a.leave_count}`],
    ];
    $("analysisGrid").innerHTML = values.map(([k, v]) =>
      `<div class="analysis-item"><div class="k">${k}</div><div class="v">${v}</div></div>`
    ).join("");
    const levels = a.level_dist || {};
    ["不动", "小动", "大动"].forEach((key, i) => {
      const v = Number(levels[key] || 0);
      $("bar" + i).style.width = Math.max(0, Math.min(100, v)) + "%";
      $("pct" + i).textContent = v + "%";
    });
  }

  function bindSettings() {
    $("refreshPorts").addEventListener("click", loadPorts);
    $("chooseFile").addEventListener("click", () => $("fileInput").click());
    $("fileInput").addEventListener("change", () => {
      const f = $("fileInput").files[0];
      $("fileName").textContent = f ? f.name : "未选择";
      $("uploadBtn").disabled = !f;
    });

    const connectBtn = $("connectBtn");
    connectBtn.addEventListener("click", async () => {
      const port = $("portSelect").value;
      if (!port) { toast("没有可用串口", "err"); return; }
      connectBtn.disabled = true;
      try {
        const r = await request("/api/mode/live", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ port }),
        });
        setLine("liveStatus", `已连接 ${r.port}，等待数据…`, "ok");
        toast("已切换到实时串口", "ok");
        pollSettings();
      } catch (e) {
        setLine("liveStatus", "连接失败：" + e.message, "err");
        toast(e.message, "err");
      } finally {
        $("connectBtn").disabled = false;
      }
    });

    $("uploadBtn").addEventListener("click", async () => {
      const f = $("fileInput").files[0];
      if (!f) return;
      $("uploadBtn").disabled = true;
      setLine("uploadStatus", "上传中…");
      try {
        const fd = new FormData();
        fd.append("file", f, f.name);
        const res = await fetch(apiUrl("/api/upload"), { method: "POST", body: fd });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || "上传失败");
        setLine("uploadStatus", `已上传 ${data.filename}，开始回放。`, "ok");
        toast("文件已上传，开始回放", "ok");
        pollSettings();
      } catch (e) {
        setLine("uploadStatus", "上传失败：" + e.message, "err");
        toast(e.message, "err");
      } finally {
        $("uploadBtn").disabled = false;
      }
    });

    $("lightSaveBtn").addEventListener("click", async () => {
      const ip = $("lightIp").value.trim();
      try {
        const r = await request("/api/light/ip", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ip }),
        });
        setLine("lightStatus", "IP 已保存：" + r.ip, "ok");
        toast("灯泡 IP 已保存", "ok");
      } catch (e) {
        setLine("lightStatus", "保存失败：" + e.message, "err");
        toast(e.message, "err");
      }
    });

    $("lightBrightness").addEventListener("input", () => {
      $("lightBrightnessVal").textContent = $("lightBrightness").value + "%";
    });
    $("lightColorTemp").addEventListener("input", () => {
      $("lightColorTempVal").textContent = $("lightColorTemp").value + "K";
    });
    $("lightColorMode").addEventListener("change", updateColorFields);

    $("lightStyleSaveBtn").addEventListener("click", async () => {
      const pct = Math.max(10, Math.min(100, Number($("lightBrightness").value || 100)));
      const brightness = Math.round(pct * 255 / 100);
      const mode = $("lightColorMode").value;
      const payload = {
        brightness: brightness,
        color_mode: mode,
        colortemp: Number($("lightColorTemp").value || 2700),
        rgb: hexToRgb($("lightRgb").value),
      };
      try {
        await request("/api/light/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        toast("亮度/颜色已应用", "ok");
        setLine("lightAutoStatus", "亮度/颜色已应用", "ok");
        applySettingsState(await request("/api/state", { headers: {} }));
      } catch (e) {
        toast(e.message, "err");
      }
    });

    $("lightCfgSaveBtn").addEventListener("click", async () => {
      const delay = Number($("lightOffDelay").value || 0);
      if (!Number.isFinite(delay) || delay < 0) { toast("关灯延时必须 ≥ 0", "err"); return; }
      try {
        await request("/api/light/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ off_delay_sec: delay }),
        });
        await request("/api/auto", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: $("lightEnabled").checked }),
        });
        toast("灯控设置已保存", "ok");
        setLine("lightAutoStatus", "灯控设置已保存", "ok");
        applySettingsState(await request("/api/state", { headers: {} }));
      } catch (e) {
        toast(e.message, "err");
      }
    });

    async function testLight(action) {
      try {
        const r = await request("/api/light/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action }),
        });
        setLine("lightStatus", (r.ok ? "" : "失败：") + (r.msg || ""), r.ok ? "ok" : "err");
      } catch (e) { setLine("lightStatus", "测试失败：" + e.message, "err"); }
    }
    $("lightOnBtn").addEventListener("click", () => testLight("on"));
    $("lightOffBtn").addEventListener("click", () => testLight("off"));
    $("lightProbeBtn").addEventListener("click", () => testLight("probe"));

    $("learnBaselineBtn").addEventListener("click", async () => {
      try {
        const r = await request("/api/baseline/learn", { method: "POST", headers: {} });
        toast(r.msg || "已开始学习空房基线", "ok");
        setLine("uploadStatus", r.msg || "已开始学习空房基线", "ok");
      } catch (e) { toast(e.message, "err"); }
    });

    $("clearBtn").addEventListener("click", async () => {
      if (!confirm("清空所有事件记录？")) return;
      try {
        await request("/api/events/clear", { method: "POST", headers: {} });
        setLine("eventStatus", "事件已清空", "ok");
        toast("事件已清空", "ok");
        pollSettings();
      } catch (e) { toast(e.message, "err"); }
    });

    $("exportBtn").addEventListener("click", () => {
      window.location.href = apiUrl("/api/events/export");
    });
  }

  // ---------- boot ----------
  document.addEventListener("DOMContentLoaded", () => {
    if (page === "settings") {
      bindSettings();
      loadPorts();
      pollSettings();
      setInterval(pollSettings, 2000);
    } else if (page === "data") {
      pollData();
      setInterval(pollData, 500);
    } else {
      bindDashboard();
      pollDashboard();
      setInterval(pollDashboard, 500);
    }
  });
})();
