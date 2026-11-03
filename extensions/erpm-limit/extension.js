/* Framework-free Foxglove limit slider and focused keyboard driving panels. */
"use strict";

function initPanel(context) {
  const root = context.panelElement;
  const doc = root.ownerDocument;
  const win = doc.defaultView;
  const topic = "/manual/erpm_limit";
  let advertised = false;
  let status;
  let lastStatus = 0;
  let pending;
  let pendingAt = 0;
  let error = "";

  const box = doc.createElement("div");
  Object.assign(box.style, {
    fontFamily: "system-ui, sans-serif", padding: "20px", color: "#eef2ff",
    background: "#141a26", height: "100%", boxSizing: "border-box",
    display: "flex", flexDirection: "column", justifyContent: "center", gap: "12px",
  });
  const title = doc.createElement("div");
  title.textContent = "MAXIMUM MOTOR ERPM";
  Object.assign(title.style, {fontSize: "12px", letterSpacing: "1px", color: "#b6c3dd"});
  const value = doc.createElement("strong");
  Object.assign(value.style, {fontSize: "30px", fontVariantNumeric: "tabular-nums"});
  value.textContent = "Waiting for controls…";
  const slider = doc.createElement("input");
  slider.type = "range";
  slider.min = "0";
  slider.max = "20000";
  slider.step = "50";
  slider.value = "250";
  slider.disabled = true;
  slider.setAttribute("aria-label", "Maximum motor ERPM for forward and reverse");
  Object.assign(slider.style, {width: "100%", accentColor: "#8eaeff", cursor: "pointer"});
  const ends = doc.createElement("div");
  Object.assign(ends.style, {display: "flex", justifyContent: "space-between", fontSize: "12px"});
  const low = doc.createElement("span");
  low.textContent = "0";
  const high = doc.createElement("span");
  high.textContent = "20,000 ERPM";
  ends.append(low, high);
  const applied = doc.createElement("div");
  Object.assign(applied.style, {fontSize: "14px", color: "#a9c9ff"});
  const hint = doc.createElement("div");
  Object.assign(hint.style, {fontSize: "12px", color: "#b6c3dd", lineHeight: "1.5"});
  box.append(title, value, slider, ends, applied, hint);
  root.appendChild(box);

  function ceiling() {
    return status ? Math.min(20000, Math.max(status.max_erpm, status.max_reverse_erpm)) : 0;
  }

  function fresh() {
    return status && Date.now() - lastStatus < 1000 && typeof context.publish === "function";
  }

  function refresh() {
    const supported = status && Number.isFinite(status.erpm_limit);
    const live = fresh() && supported && advertised;
    const held = status && status.enabled && status.throttle !== 0;
    slider.disabled = !live || held || ceiling() <= 0;
    if (!supported) {
      hint.textContent = "Connect to the updated ROS controls to set the motor limit.";
      return;
    }
    slider.max = String(ceiling());
    high.textContent = ceiling().toLocaleString() + " ERPM";
    if (pending !== undefined && (status.erpm_limit === pending || Date.now() - pendingAt > 1000)) {
      pending = undefined;
    }
    slider.value = String(pending === undefined ? status.erpm_limit : pending);
    value.textContent = Number(slider.value).toLocaleString() + " ERPM";
    applied.textContent = "Applied: forward " + status.effective_forward_erpm.toLocaleString() +
      " / reverse " + status.effective_reverse_erpm.toLocaleString() + " ERPM";
    hint.textContent = !fresh() ? "Connection lost — slider disabled." :
      error || (held ? "Release the drive arrow before changing the limit." :
        (status.mode === "preview" ? "PREVIEW · " : "HARDWARE · ") +
        "One limit for both directions. Moving this slider does not enable drive.");
  }

  function input() {
    if (slider.disabled || !fresh() || !advertised) return;
    const requested = Number(slider.value);
    if (!Number.isFinite(requested) || requested < 0 || requested > ceiling()) return;
    try {
      context.publish(topic, {data: requested});
      pending = requested;
      pendingAt = Date.now();
      error = "";
    } catch (e) {
      error = "Could not send the limit: " + String(e);
    }
    refresh();
  }

  slider.addEventListener("input", input);
  context.subscribe([{topic: "/manual/status"}]);
  context.watch("currentFrame");
  context.watch("topics");
  context.onRender = (renderState, done) => {
    try {
      if (!advertised && typeof context.advertise === "function" && typeof context.publish === "function") {
        context.advertise(topic, "std_msgs/msg/Float64", {
          datatypes: new Map([["std_msgs/msg/Float64", {definitions: [{name: "data", type: "float64"}]}]]),
        });
        advertised = true;
      }
      for (const event of renderState.currentFrame || []) {
        if (event.topic !== "/manual/status") continue;
        const next = JSON.parse(event.message.data);
        if (!Number.isFinite(next.erpm_limit) || !Number.isFinite(next.max_erpm) ||
            !Number.isFinite(next.max_reverse_erpm) || !Number.isFinite(next.effective_forward_erpm) ||
            !Number.isFinite(next.effective_reverse_erpm)) continue;
        status = next;
        lastStatus = Date.now();
        if (pending !== undefined && next.last_action && !next.last_action.success) {
          error = next.last_action.message;
          pending = undefined;
        }
      }
      refresh();
    } catch (e) {
      slider.disabled = true;
      hint.textContent = "Slider unavailable: " + String(e);
    } finally {
      done();
    }
  };
  const timer = win.setInterval(refresh, 200);
  return () => {
    win.clearInterval(timer);
    slider.removeEventListener("input", input);
    if (advertised) {
      try { context.unadvertise?.(topic); } catch (_) { /* Connection may have closed. */ }
    }
    box.remove();
  };
}

function initKeyboardPanel(context) {
  const root = context.panelElement;
  const doc = root.ownerDocument;
  const win = doc.defaultView;
  const pressed = new Set();
  const advertised = new Set();
  const motionTopic = "/manual/teleop";
  const stopTopic = "/drive/stop";
  const handled = new Set(["Space", "Escape", "KeyW", "KeyA", "KeyS", "KeyD",
    "ArrowUp", "ArrowLeft", "ArrowDown", "ArrowRight"]);
  let status;
  let lastStatus = 0;
  let focused = false;
  let active = false;
  let stoppedHere = false;
  let error = "";
  const pad = doc.createElement("div");
  pad.tabIndex = 0;
  pad.setAttribute("role", "application");
  pad.setAttribute("aria-label", "Keyboard drive. Hold Space with WASD or arrow keys. Escape stops.");
  Object.assign(pad.style, {fontFamily: "system-ui, sans-serif", padding: "20px",
    background: "#141a26", color: "#eef2ff", height: "100%", boxSizing: "border-box",
    display: "flex", flexDirection: "column", justifyContent: "center", gap: "14px",
    border: "2px solid #3c465a", borderRadius: "8px", outline: "none", cursor: "pointer"});
  const title = doc.createElement("strong");
  title.textContent = "KEYBOARD DRIVE";
  title.style.fontSize = "20px";
  const state = doc.createElement("div");
  state.style.color = "#a9c9ff";
  const keys = doc.createElement("div");
  keys.textContent = "W / ↑ forward    S / ↓ reverse\nA / ← left       D / → right";
  Object.assign(keys.style, {whiteSpace: "pre-wrap", fontFamily: "monospace", lineHeight: "2"});
  const instructions = doc.createElement("div");
  instructions.textContent = "Click here, then hold SPACE + a direction.\nRelease SPACE to coast and centre. ESC latches Stop.";
  Object.assign(instructions.style, {whiteSpace: "pre-wrap", fontSize: "13px", lineHeight: "1.6"});
  const limit = doc.createElement("div");
  limit.style.fontSize = "12px";
  pad.append(title, state, keys, instructions, limit);
  root.appendChild(pad);

  function zero() {
    return {linear: {x: 0, y: 0, z: 0}, angular: {x: 0, y: 0, z: 0}};
  }
  function fresh() {
    return status && Date.now() - lastStatus < 500 && typeof context.publish === "function";
  }
  function eligible() {
    return fresh() && status.enabled && !status.stop_latched && !stoppedHere &&
      focused && doc.activeElement === pad && doc.visibilityState !== "hidden" &&
      advertised.size === 2;
  }
  function refresh() {
    pad.style.borderColor = focused ? "#8eaeff" : "#3c465a";
    state.textContent = error || (!fresh() ? "Waiting for a live connection" :
      stoppedHere || status.stop_latched ? "STOP latched — Reset Stop, then Enable Manual" :
      !status.enabled ? "Click ENABLE MANUAL, then click this panel" :
      !focused ? "Click this panel to use the keyboard" :
      active ? "Keyboard controlling the car — release SPACE to stop" : "Ready — hold SPACE + a direction");
    limit.textContent = status && Number.isFinite(status.erpm_limit) ?
      status.mode.toUpperCase() + " · Selected limit " + status.erpm_limit.toLocaleString() + " ERPM" : "";
  }
  function release(force = false) {
    const sendZero = active || force;
    pressed.clear();
    active = false;
    if (sendZero && advertised.has(motionTopic) && typeof context.publish === "function") {
      try { context.publish(motionTopic, zero()); } catch (_) { /* ROS watchdog covers disconnection. */ }
    }
    refresh();
  }
  function send() {
    if (!eligible()) { release(); return; }
    const msg = zero();
    if (pressed.has("Space")) {
      const held = (...codes) => codes.some(code => pressed.has(code)) ? 1 : 0;
      msg.linear.x = held("KeyW", "ArrowUp") - held("KeyS", "ArrowDown");
      msg.angular.z = held("KeyA", "ArrowLeft") - held("KeyD", "ArrowRight");
    }
    const moving = msg.linear.x !== 0 || msg.angular.z !== 0;
    if (moving || active) {
      active = moving;
      try { context.publish(motionTopic, msg); }
      catch (e) { error = "Could not send keyboard input: " + String(e); release(true); }
    }
    refresh();
  }
  function down(event) {
    if (!handled.has(event.code)) return;
    if (event.ctrlKey || event.altKey || event.metaKey) { release(); return; }
    event.preventDefault();
    event.stopPropagation();
    if (event.code === "Escape") {
      stoppedHere = true;
      release(true);
      if (advertised.has(stopTopic) && typeof context.publish === "function") {
        try { context.publish(stopTopic, {data: true}); } catch (_) { /* Release still attempted. */ }
      }
      return;
    }
    // Never resume held keys after a blur/disconnect from OS key repeat alone.
    if (event.repeat) return;
    pressed.add(event.code);
    send();
  }
  function up(event) {
    if (!handled.has(event.code)) return;
    event.preventDefault();
    event.stopPropagation();
    pressed.delete(event.code);
    send();
  }
  function focus() { focused = true; error = ""; release(true); }
  function blur() { focused = false; release(); }
  function visibility() { if (doc.visibilityState === "hidden") blur(); }
  pad.addEventListener("keydown", down);
  pad.addEventListener("keyup", up);
  pad.addEventListener("focus", focus);
  pad.addEventListener("click", focus);
  pad.addEventListener("blur", blur);
  win.addEventListener("blur", blur);
  doc.addEventListener("visibilitychange", visibility);
  context.subscribe([{topic: "/manual/status"}]);
  context.watch("currentFrame");
  context.watch("topics");
  context.onRender = (renderState, done) => {
    try {
      if (typeof context.advertise === "function" && typeof context.publish === "function") {
        if (!advertised.has(motionTopic)) {
          context.advertise(motionTopic, "geometry_msgs/Twist", {datatypes: new Map([
            ["geometry_msgs/Twist", {definitions: [
              {name: "linear", type: "geometry_msgs/Vector3", isComplex: true},
              {name: "angular", type: "geometry_msgs/Vector3", isComplex: true}]}],
            ["geometry_msgs/Vector3", {definitions: [
              {name: "x", type: "float64"}, {name: "y", type: "float64"}, {name: "z", type: "float64"}]}],
          ])});
          advertised.add(motionTopic);
        }
        if (!advertised.has(stopTopic)) {
          context.advertise(stopTopic, "std_msgs/msg/Bool", {datatypes: new Map([
            ["std_msgs/msg/Bool", {definitions: [{name: "data", type: "bool"}]}],
          ])});
          advertised.add(stopTopic);
        }
      }
      for (const event of renderState.currentFrame || []) {
        if (event.topic !== "/manual/status") continue;
        const next = JSON.parse(event.message.data);
        if (typeof next.enabled !== "boolean" || typeof next.stop_latched !== "boolean") continue;
        if (stoppedHere && status && !status.enabled && next.enabled && !next.stop_latched) stoppedHere = false;
        status = next;
        lastStatus = Date.now();
      }
      if (!fresh() || !status.enabled || status.stop_latched) release();
      refresh();
    } catch (e) { error = "Keyboard unavailable: " + String(e); release(); }
    finally { done(); }
  };
  const timer = win.setInterval(send, 100);
  refresh();
  return () => {
    release();
    win.clearInterval(timer);
    pad.removeEventListener("keydown", down);
    pad.removeEventListener("keyup", up);
    pad.removeEventListener("focus", focus);
    pad.removeEventListener("click", focus);
    pad.removeEventListener("blur", blur);
    win.removeEventListener("blur", blur);
    doc.removeEventListener("visibilitychange", visibility);
    for (const topic of advertised) {
      try { context.unadvertise?.(topic); } catch (_) { /* Connection may have closed. */ }
    }
    pad.remove();
  };
}

// Foxglove supplies `module` and `require`, but no global `exports` alias.
module.exports.activate = function activate(extensionContext) {
  extensionContext.registerPanel({name: "Motor ERPM Limit", initPanel});
  extensionContext.registerPanel({name: "Keyboard Drive", initPanel: initKeyboardPanel});
};
