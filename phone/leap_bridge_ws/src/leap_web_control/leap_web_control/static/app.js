'use strict';
const $ = id => document.getElementById(id);
let ws, session = '', sequence = 0, challenge = '', lease = '', lastState = 0;
let ready = false, reconnectTimer, acquiring = false, deferredLayout = false;
const STATE_TIMEOUT_MS = 500;
let leaseAck = -1, acquireStarted = 0, acquireSequence = -1, nextAcquireAt = 0;
let pageFocused = true, pagePresent = true, serverActive = false, serverMine = false, leaseGeneration = null;
const grabOffsets = {linear: 0, angular: 0};
let limits = {linear: .15, angular: .6}, values = {linear: 0, angular: 0};
const pointers = {linear: null, angular: null};
const touchIds = {linear: null, angular: null};
const surface = document.querySelector('.viewport');
const preventGesture = event => { if (event.cancelable) event.preventDefault(); };
// Cancel selection/callouts in the capture phase, including gestures on labels and SVGs.
for (const type of ['contextmenu', 'selectstart', 'dragstart', 'gesturestart', 'gesturechange', 'gestureend']) {
  surface.addEventListener(type, preventGesture, {capture: true, passive: false});
}
function network(online, label) { $('network').classList.toggle('online', online); $('network').lastElementChild.textContent = label; }
function layout() {
  const rotated = innerHeight > innerWidth;
  const width = rotated ? innerHeight : innerWidth;
  const height = rotated ? innerWidth : innerHeight;
  document.body.classList.toggle('rotated', rotated);
  const style = document.documentElement.style;
  style.setProperty('--screen-width', `${innerWidth}px`);
  style.setProperty('--screen-height', `${innerHeight}px`);
  style.setProperty('--view-width', `${width}px`);
  style.setProperty('--view-height', `${height}px`);
  style.setProperty('--unit-w', `${width / 100}px`);
  style.setProperty('--unit-h', `${height / 100}px`);
  deferredLayout = false;
}
let fullscreenBusy = false, displayTransitionUntil = 0, blurTimer;
function isFullscreen() {
  return Boolean(document.fullscreenElement || document.webkitFullscreenElement ||
    document.webkitCurrentFullScreenElement || document.webkitIsFullScreen);
}
function syncFullscreenButton() {
  const full = isFullscreen(), button = $('fullscreen');
  const label = full ? '退出全屏' : '全屏横屏';
  button.setAttribute('aria-label', label); button.setAttribute('aria-pressed', String(full));
  button.title = label;
  button.querySelector('path').setAttribute('d', full
    ? 'M3 8h5V3m8 0v5h5M8 21v-5H3m18 0h-5v5'
    : 'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5');
}
function unlockOrientation() {
  try { if (screen.orientation && screen.orientation.unlock) screen.orientation.unlock(); } catch {}
}
function onFullscreenChange() {
  displayTransitionUntil = performance.now() + 500;
  zeroMotion(); syncFullscreenButton(); layout(); draw();
  if (!isFullscreen()) { unlockOrientation(); return; }
  // Never wait for a vendor's orientation promise before allowing the user to exit.
  try {
    if (screen.orientation && screen.orientation.lock) {
      Promise.resolve(screen.orientation.lock('landscape')).then(() => {
        if (!isFullscreen()) unlockOrientation();
      }).catch(() => {});
    }
  } catch {}
}
async function setFullscreen(enter) {
  if (fullscreenBusy) return;
  displayTransitionUntil = performance.now() + 500;
  zeroMotion(); fullscreenBusy = true; $('fullscreen').disabled = true;
  let timer, failure = '';
  try {
    const target = enter ? document.documentElement : document;
    const method = enter
      ? (target.requestFullscreen || target.webkitRequestFullscreen || target.webkitRequestFullScreen)
      : (target.exitFullscreen || target.webkitExitFullscreen || target.webkitCancelFullScreen);
    if (!method) throw new Error('Fullscreen unavailable');
    // Invoke synchronously within the tap's user activation, before the first await.
    const result = method.call(target);
    await Promise.race([Promise.resolve(result), new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Fullscreen timeout')), 2000);
    })]);
  } catch {
    failure = isFullscreen() ? '请用系统返回键退出全屏' : '浏览器未允许全屏，可继续横屏操作';
  } finally {
    clearTimeout(timer); fullscreenBusy = false; $('fullscreen').disabled = false;
    displayTransitionUntil = performance.now() + 500;
    if (!isFullscreen()) unlockOrientation();
    syncFullscreenButton(); layout(); draw();
    if (failure) $('fullscreen').title = failure;
  }
}
$('fullscreen').addEventListener('click', () => setFullscreen(!isFullscreen()));
function travel(pad, vertical) {
  // The moving halo occupies 48% of the disc; keep it fully inside the disc.
  return Math.max(1, (vertical ? pad.clientHeight : pad.clientWidth) * .25);
}
function inputTravel(pad, vertical) {
  // Full speed before the visual endpoint, without having to reach an OS edge gesture.
  return vertical ? Math.min(20, travel(pad, true) * .72) : travel(pad, false) * .72;
}
function draw() {
  for (const axis of ['linear', 'angular']) {
    const pad = $(axis + '-pad'), vertical = axis === 'linear';
    const distance = travel(pad, vertical);
    $(axis + '-thumb').style.transform = vertical ? `translateY(${-values[axis] * distance}px)` : `translateX(${-values[axis] * distance}px)`;
    pad.setAttribute('aria-valuenow', (values[axis] * limits[axis]).toFixed(3));
    pad.setAttribute('aria-disabled', String(!lease));
  }
  document.body.classList.toggle('armed', Boolean(lease));
}
function resetAxes() {
  values = {linear: 0, angular: 0};
  for (const axis of ['linear', 'angular']) {
    const pad = $(axis + '-pad'), pointer = pointers[axis];
    const wasTouch = touchIds[axis] !== null;
    pointers[axis] = touchIds[axis] = null;
    if (!wasTouch && pointer !== null && pad.hasPointerCapture(pointer)) pad.releasePointerCapture(pointer);
    grabOffsets[axis] = 0;
  }
  draw();
}
function transmit(type, extra = {}) {
  if (!ws || ws.readyState !== WebSocket.OPEN || !session || ws.bufferedAmount > 2048) return false;
  try {
    ws.send(JSON.stringify({type, session, seq: ++sequence, challenge, ...extra}));
    return true;
  } catch { return false; }
}
function stop(notify = true) {
  if (notify && (lease || acquiring)) transmit('release');
  lease = ''; acquiring = false; leaseAck = -1; resetAxes();
  if (deferredLayout) { layout(); draw(); }
  nextAcquireAt = performance.now() + 400;
  $('linear-value').textContent = $('angular-value').textContent = '0.00';
  renderControlState();
}
function zeroMotion() {
  // Display changes invalidate finger coordinates, not the network session or lease.
  resetAxes();
  $('linear-value').textContent = $('angular-value').textContent = '0.00';
  sendVelocity();
}
function canControl() {
  return pagePresent && pageFocused && !document.hidden;
}
function renderControlState() {
  const online = ws && ws.readyState === WebSocket.OPEN;
  const viewing = serverActive && !serverMine && !lease;
  $('control-status').textContent = !online ? '重连中' : viewing ? '仅查看' : !ready ? '等待小车' : lease ? '已连接' : '连接中';
  $('control-status').classList.toggle('linked', Boolean(lease));
  $('reason').textContent = !online ? '连接断开，正在重试' : viewing ? '其他设备正在控制' :
    !canControl() ? '已停止，返回页面后自动连接' : !ready ? '等待小车连接' : lease ? '松手回中' : '正在自动连接';
}
function maybeAcquire() {
  const now = performance.now();
  if (!canControl() || fullscreenBusy || lease || acquiring || !ready || !challenge || serverActive ||
      now - lastState >= STATE_TIMEOUT_MS || now < nextAcquireAt) return;
  resetAxes();
  acquiring = transmit('acquire'); acquireSequence = sequence; acquireStarted = now;
  nextAcquireAt = now + 800;
  renderControlState();
}
function sendVelocity() {
  if (!lease) return;
  if (!ready || performance.now() - lastState >= STATE_TIMEOUT_MS || !canControl()) { stop(); return; }
  if (!transmit('velocity', {lease, linear: values.linear * limits.linear, angular: values.angular * limits.angular})) stop(false);
}
function applyState(data) {
  lastState = performance.now(); challenge = data.challenge || challenge;
  ready = Boolean(data.ready);
  limits = data.limits;
  // A state queued before acquire cannot revoke a newer lease.
  const currentOwnership = !lease || data.ack_seq >= leaseAck;
  if (currentOwnership) {
    serverActive = Boolean(data.active); serverMine = Boolean(data.mine);
    if (lease && (!serverMine || !ready || data.generation !== leaseGeneration)) stop(false);
  }
  $('car-link').classList.toggle('connected', Boolean(data.connected));
  $('car-state').textContent = ready ? (lease ? '控制中' : '已连接') : data.connected ? '等待数据' : '未连接小车';
  renderControlState();
  $('linear-value').textContent = data.target.linear.toFixed(2);
  $('angular-value').textContent = data.target.angular.toFixed(2);
  for (const axis of ['linear', 'angular']) {
    $(axis + '-pad').setAttribute('aria-valuemin', -limits[axis]);
    $(axis + '-pad').setAttribute('aria-valuemax', limits[axis]);
  }
}
async function connect() {
  clearTimeout(reconnectTimer);
  if (!pagePresent || (ws && [WebSocket.OPEN, WebSocket.CONNECTING].includes(ws.readyState))) return;
  ready = false; session = ''; challenge = ''; lastState = 0; serverActive = serverMine = false; stop(false);
  try {
    ws = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws`);
    const socket = ws;
    const handshakeTimer = setTimeout(() => socket.close(), 4000);
    ws.onopen = () => { if (ws !== socket) return; network(true, '局域网在线'); $('stop').disabled = false; renderControlState(); };
    ws.onmessage = event => {
      if (ws !== socket) return;
      clearTimeout(handshakeTimer);
      const data = JSON.parse(event.data);
      if (data.type === 'hello') { session = data.session; sequence = 0; }
      if (data.type === 'state') applyState(data);
      if (data.type === 'acquired') {
        if (!acquiring || data.ack_seq !== acquireSequence || !canControl()) {
          if (!acquiring || !canControl()) transmit('release');
          return;
        }
        acquiring = false; leaseAck = data.ack_seq; lease = data.lease;
        leaseGeneration = data.generation; serverActive = serverMine = true;
        resetAxes(); renderControlState(); sendVelocity();
      }
      if (data.type === 'error') { stop(false); nextAcquireAt = performance.now() + 1000; }
    };
    ws.onclose = () => {
      clearTimeout(handshakeTimer);
      if (ws !== socket) return;
      ready = false; session = ''; challenge = ''; lastState = 0; serverActive = serverMine = false; stop(false);
      network(false, '连接已断开'); $('stop').disabled = true;
      $('car-state').textContent = '离线'; $('car-link').classList.remove('connected');
      $('linear-value').textContent = $('angular-value').textContent = '0.00';
      renderControlState();
      reconnectTimer = setTimeout(connect, 700);
    };
    ws.onerror = () => socket.close();
  } catch { network(false, '连接失败'); reconnectTimer = setTimeout(connect, 2000); }
}
$('stop').addEventListener('click', () => { transmit('stop'); stop(false); });
$('logout').addEventListener('click', () => {
  if (isFullscreen()) { setFullscreen(false); return; }
  stop();
  if (history.length > 1) history.back();
});
for (const axis of ['linear', 'angular']) {
  const pad = $(axis + '-pad');
  const coordinate = event => {
    const r = pad.getBoundingClientRect();
    const x = event.clientX - (r.left + r.width / 2);
    const y = event.clientY - (r.top + r.height / 2);
    const rotated = document.body.classList.contains('rotated');
    const vertical = axis === 'linear';
    // client coordinates include fullscreen/CSS scaling; travel uses layout pixels.
    const renderedSize = vertical ? (rotated ? r.width : r.height) : (rotated ? r.height : r.width);
    const scale = renderedSize / (vertical ? pad.clientHeight : pad.clientWidth);
    return (vertical ? (rotated ? x : -y) : (rotated ? -y : -x)) / Math.max(.01, scale);
  };
  const update = event => {
    const offset = coordinate(event) - grabOffsets[axis];
    const raw = offset / inputTravel(pad, axis === 'linear');
    const magnitude = Math.min(1, Math.max(0, (Math.abs(raw) - .06) / .84));
    values[axis] = Math.sign(raw) * magnitude;
    draw();
  };
  const canStart = () => lease && !fullscreenBusy && canControl() && pointers[axis] === null;
  const start = event => {
    const offset = coordinate(event), vertical = axis === 'linear';
    const thumbCenter = values[axis] * travel(pad, vertical);
    // Grabbing any part of the thumb must not jump the velocity under the finger.
    grabOffsets[axis] = Math.abs(offset - thumbCenter) <= pad.clientWidth * .24
      ? offset - values[axis] * inputTravel(pad, vertical) : 0;
    update(event); sendVelocity();
  };
  const release = () => {
    pointers[axis] = touchIds[axis] = null; values[axis] = 0; grabOffsets[axis] = 0;
    if (deferredLayout && pointers.linear === null && pointers.angular === null) layout();
    draw(); sendVelocity();
  };
  // Use Touch coordinates directly: some mobile fullscreen browsers interrupt the
  // compatibility Pointer stream while continuing to deliver Touch events.
  pad.addEventListener('touchstart', event => {
    preventGesture(event);
    if (!canStart()) return;
    const finger = Array.from(event.changedTouches).find(touch => pad.contains(touch.target));
    if (!finger) return;
    pointers[axis] = touchIds[axis] = finger.identifier;
    start(finger);
  }, {capture: true, passive: false});
  document.addEventListener('touchmove', event => {
    if (touchIds[axis] === null) return;
    preventGesture(event);
    const finger = Array.from(event.touches).find(touch => touch.identifier === touchIds[axis]);
    if (lease && finger) update(finger);
  }, {capture: true, passive: false});
  for (const name of ['touchend', 'touchcancel']) document.addEventListener(name, event => {
    if (touchIds[axis] === null) return;
    const ended = Array.from(event.changedTouches).some(touch => touch.identifier === touchIds[axis]);
    const remains = Array.from(event.touches).some(touch => touch.identifier === touchIds[axis]);
    if (ended || !remains) { preventGesture(event); release(); }
  }, {capture: true, passive: false});
  pad.addEventListener('pointerdown', event => {
    if (event.pointerType === 'touch' || !canStart() || (event.pointerType === 'mouse' && event.button !== 0)) return;
    event.preventDefault();
    pointers[axis] = event.pointerId; pad.setPointerCapture(event.pointerId); start(event);
  });
  pad.addEventListener('pointermove', event => {
    if (event.pointerType !== 'touch' && touchIds[axis] === null && lease && pointers[axis] === event.pointerId) {
      preventGesture(event); update(event);
    }
  });
  for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) pad.addEventListener(name, event => {
    if (event.pointerType !== 'touch' && touchIds[axis] === null && pointers[axis] === event.pointerId) release();
  });
  pad.addEventListener('keydown', event => {
    if (!lease || fullscreenBusy || !canControl() || event.repeat) return;
    const positive = axis === 'linear' ? 'ArrowUp' : 'ArrowLeft';
    const negative = axis === 'linear' ? 'ArrowDown' : 'ArrowRight';
    if ([positive, negative].includes(event.key)) { event.preventDefault(); values[axis] = event.key === positive ? 1 : -1; draw(); }
  });
  pad.addEventListener('keyup', event => { if (event.key.startsWith('Arrow')) { values[axis] = 0; draw(); sendVelocity(); } });
  pad.addEventListener('blur', () => {
    // Keyboard focus can move to the other pad while a finger still holds this one.
    if (pointers[axis] === null) { values[axis] = 0; draw(); sendVelocity(); }
  });
}
window.addEventListener('blur', () => {
  zeroMotion(); clearTimeout(blurTimer);
  // Native full-screen UI may blur before its fullscreenchange event is dispatched.
  blurTimer = setTimeout(() => {
    if (pagePresent && !document.hidden && (fullscreenBusy || performance.now() < displayTransitionUntil)) return;
    pageFocused = false; stop();
  }, 100);
});
window.addEventListener('focus', () => { clearTimeout(blurTimer); pageFocused = true; renderControlState(); maybeAcquire(); });
window.addEventListener('pagehide', () => { pagePresent = false; stop(); clearTimeout(reconnectTimer); if (ws) ws.close(); });
window.addEventListener('pageshow', () => { pagePresent = pageFocused = true; connect(); maybeAcquire(); });
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stop();
  else { pageFocused = true; connect(); maybeAcquire(); }
});
window.addEventListener('offline', () => { stop(); if (ws) ws.close(); });
window.addEventListener('online', () => { connect(); maybeAcquire(); });
window.addEventListener('resize', () => {
  const orientationChanged = (innerHeight > innerWidth) !== document.body.classList.contains('rotated');
  if (orientationChanged) { displayTransitionUntil = performance.now() + 500; zeroMotion(); layout(); draw(); return; }
  // Address bars resize the viewport without changing device orientation.
  // Keep the pad coordinates fixed until all held fingers are released.
  if (pointers.linear !== null || pointers.angular !== null) { deferredLayout = true; return; }
  layout(); draw();
});
document.addEventListener('fullscreenchange', onFullscreenChange);
document.addEventListener('webkitfullscreenchange', onFullscreenChange);
setInterval(() => {
  if (acquiring && performance.now() - acquireStarted > 1500) stop();
  sendVelocity();
  if (ws && ws.readyState === WebSocket.OPEN && lastState && performance.now() - lastState > STATE_TIMEOUT_MS) {
    ready = false; stop();
    $('car-state').textContent = '状态更新延迟'; $('car-link').classList.remove('connected');
    $('reason').textContent = '状态更新延迟，已停止';
    if (performance.now() - lastState > 2000) ws.close();
  }
  maybeAcquire();
}, 50);
syncFullscreenButton(); layout(); connect(); draw(); renderControlState();
