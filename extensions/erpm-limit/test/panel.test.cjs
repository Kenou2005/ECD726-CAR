const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture(panelName = 'Motor ERPM Limit') {
  let now = 10000;
  let timer;
  class Element {
    constructor(tag) { this.tag = tag; this.style = {}; this.children = []; this.events = {}; }
    append(...children) { this.children.push(...children); }
    appendChild(child) { this.children.push(child); }
    setAttribute() {}
    addEventListener(type, fn) { this.events[type] = fn; }
    removeEventListener(type) { delete this.events[type]; }
    focus() { doc.activeElement = this; this.events.focus?.(); }
    remove() { this.removed = true; }
  }
  const doc = {createElement: tag => new Element(tag), visibilityState: 'visible', events: {},
    addEventListener(type, fn) { this.events[type] = fn; },
    removeEventListener(type) { delete this.events[type]; }, defaultView: {
    events: {}, addEventListener(type, fn) { this.events[type] = fn; },
    removeEventListener(type) { delete this.events[type]; },
    setInterval: fn => { timer = fn; return 1; }, clearInterval: () => { timer = undefined; },
  }};
  const root = new Element('root');
  root.ownerDocument = doc;
  const sent = []; const advertised = []; const unadvertised = [];
  const context = {
    panelElement: root, subscribe() {}, watch() {},
    advertise: (...args) => advertised.push(args),
    publish: (topic, message) => sent.push('data' in message ? {topic, data: message.data} :
      {topic, message: JSON.parse(JSON.stringify(message))}),
    unadvertise: topic => unadvertised.push(topic),
  };
  // Match Foxglove's loader: module + require, without Node's exports alias.
  const sandbox = {module: {exports: {}}, require: () => undefined, Date: {now: () => now}, Map};
  const entry = process.env.PANEL_ENTRYPOINT || path.join(__dirname, '../extension.js');
  vm.runInNewContext(fs.readFileSync(entry, 'utf8'), sandbox);
  let panel;
  assert.equal(typeof sandbox.module.exports.activate, 'function');
  sandbox.module.exports.activate({registerPanel: p => { if (p.name === panelName) panel = p; }});
  assert.equal(panel.name, panelName);
  const cleanup = panel.initPanel(context);
  const box = root.children[0];
  const slider = box.children.find(c => c.tag === 'input');
  function render(overrides = {}) {
    const status = {mode: 'preview', enabled: false, stop_latched: false, throttle: 0, max_erpm: 20000,
      max_reverse_erpm: 20000, erpm_limit: 250, effective_forward_erpm: 250,
      effective_reverse_erpm: 250, ...overrides};
    let done = false;
    context.onRender({currentFrame: [{topic: '/manual/status', message: {data: JSON.stringify(status)}}]},
      () => { done = true; });
    assert.ok(done);
  }
  return {slider, box, context, sent, advertised, unadvertised, cleanup, render, doc, win: doc.defaultView,
    advance: ms => { now += ms; timer?.(); },
    input: value => { slider.value = String(value); slider.events.input(); },
    key: (code, type = 'keydown', extra = {}) => box.events[type]?.({code, repeat: false,
      preventDefault() {}, stopPropagation() {}, ...extra}),
    tick: () => timer?.()};
}

test('initialization and reconnect rendering never publish or enable anything', () => {
  const f = fixture();
  assert.ok(f.slider.disabled);
  f.render(); f.render(); f.tick();
  assert.equal(f.advertised.length, 1);
  assert.deepEqual(f.sent, []);
  assert.equal(f.slider.disabled, false);
  f.cleanup();
  assert.deepEqual(f.unadvertised, ['/manual/erpm_limit']);
});

test('slider sends only a bounded limit, and shows backend acknowledgement', () => {
  const f = fixture(); f.render(); f.input(20000);
  assert.deepEqual(f.sent, [{topic: '/manual/erpm_limit', data: 20000}]);
  f.render({erpm_limit: 20000, effective_forward_erpm: 20000, effective_reverse_erpm: 20000});
  assert.equal(f.slider.value, '20000');
  assert.match(f.box.children[4].textContent, /20,000.*20,000/);
  f.input(20001); f.input(-1); f.input('NaN');
  assert.equal(f.sent.length, 1);
  f.cleanup();
});

test('held throttle and stale telemetry lock the slider', () => {
  const f = fixture(); f.render({enabled: true, throttle: 1});
  assert.ok(f.slider.disabled); f.input(1000); assert.equal(f.sent.length, 0);
  f.render(); f.advance(1001);
  assert.ok(f.slider.disabled); f.input(1000); assert.equal(f.sent.length, 0);
  f.render(); assert.equal(f.slider.disabled, false);
  f.cleanup();
});

test('session ceiling stays below the panel maximum', () => {
  const f = fixture(); f.render({max_erpm: 1000, max_reverse_erpm: 500});
  assert.equal(f.slider.max, '1000');
  f.input(20000); assert.equal(f.sent.length, 0);
  f.input(500); assert.equal(f.sent[0].data, 500);
  f.cleanup();
});

test('disconnected or old backend status cannot publish settings', () => {
  const f = fixture(); f.context.publish = undefined;
  f.render(); assert.ok(f.slider.disabled);
  f.input(1000); assert.equal(f.sent.length, 0);
  f.cleanup();
});

function lastMotion(f) { return f.sent.filter(p => p.topic === '/manual/teleop').at(-1)?.message; }
function isZero(msg) { return msg.linear.x === 0 && msg.angular.z === 0; }

test('keyboard requires focus, explicit manual enable, and held Space', () => {
  const f = fixture('Keyboard Drive');
  f.render(); f.tick(); assert.equal(f.sent.length, 0);
  f.key('Space'); f.key('KeyW'); assert.equal(f.sent.length, 0);
  f.box.focus(); f.render({enabled: true});
  f.key('KeyW'); assert.ok(isZero(lastMotion(f)));
  f.key('Space'); assert.equal(lastMotion(f).linear.x, 1);
  f.tick(); assert.equal(lastMotion(f).linear.x, 1);
  assert.ok(f.sent.every(p => ['/manual/teleop', '/drive/stop'].includes(p.topic)));
  f.cleanup();
});

test('keyboard combines throttle and steering, cancels opposites, and releases', () => {
  const f = fixture('Keyboard Drive'); f.render({enabled: true}); f.box.focus();
  f.key('Space'); f.key('KeyW'); f.key('KeyD');
  assert.equal(lastMotion(f).linear.x, 1);
  assert.equal(lastMotion(f).angular.z, -1);
  f.key('KeyS'); assert.equal(lastMotion(f).linear.x, 0);
  f.key('KeyW', 'keyup'); assert.equal(lastMotion(f).linear.x, -1);
  f.key('Space', 'keyup'); assert.ok(isZero(lastMotion(f)));
  const count = f.sent.length; f.tick(); assert.equal(f.sent.length, count);
  f.cleanup();
});

test('arrows work and leaving focus stops without auto-resume from repeat', () => {
  const f = fixture('Keyboard Drive'); f.render({enabled: true}); f.box.focus();
  f.key('Space'); f.key('ArrowUp'); f.key('ArrowLeft');
  assert.equal(lastMotion(f).linear.x, 1); assert.equal(lastMotion(f).angular.z, 1);
  f.win.events.blur(); assert.ok(isZero(lastMotion(f)));
  f.box.events.click(); f.key('Space', 'keydown', {repeat: true});
  f.key('ArrowUp', 'keydown', {repeat: true}); f.tick();
  assert.ok(isZero(lastMotion(f)));
  f.key('Space'); f.key('ArrowDown'); assert.equal(lastMotion(f).linear.x, -1);
  f.cleanup(); assert.ok(isZero(lastMotion(f)));
});

test('hidden page and stale status release keyboard commands', () => {
  const f = fixture('Keyboard Drive'); f.render({enabled: true}); f.box.focus();
  f.key('Space'); f.key('KeyW');
  f.doc.visibilityState = 'hidden'; f.doc.events.visibilitychange();
  assert.ok(isZero(lastMotion(f)));
  f.doc.visibilityState = 'visible'; f.box.events.click();
  f.key('Space'); f.key('KeyW');
  f.advance(501); assert.ok(isZero(lastMotion(f)));
  f.render({enabled: true}); f.tick(); assert.ok(isZero(lastMotion(f)));
  f.cleanup();
});

test('Escape latches stop locally until backend disables and explicit enable returns', () => {
  const f = fixture('Keyboard Drive'); f.render({enabled: true}); f.box.focus();
  f.key('Space'); f.key('KeyW'); f.key('Escape');
  assert.deepEqual(f.sent.at(-1), {topic: '/drive/stop', data: true});
  assert.ok(isZero(lastMotion(f)));
  f.key('Space'); f.key('KeyW'); f.render({enabled: true}); f.tick();
  assert.ok(isZero(lastMotion(f)));
  f.render({enabled: false, stop_latched: true});
  f.render({enabled: false, stop_latched: false});
  f.render({enabled: true}); f.key('Space'); f.key('KeyW');
  assert.equal(lastMotion(f).linear.x, 1);
  f.cleanup();
});
