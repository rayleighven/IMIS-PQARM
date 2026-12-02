import assert from 'node:assert/strict';
import {test} from 'node:test';
import {LogoScanner} from '../static/js/office-logo-scanner.mjs';

const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };
function fixture(overrides = {}) {
  const states = [], timers = new Map();
  let stopped = 0, redirects = 0, permissionRequests = 0;
  const clock = {setTimeout(fn, delay) { const id = {}; timers.set(id, {fn, delay}); return id; }, clearTimeout(id) { timers.delete(id); }};
  const stream = {getTracks: () => [{stop() { stopped += 1; }}]};
  const video = {srcObject: null, readyState: 2, videoWidth: 640, videoHeight: 480, play: async () => {}};
  const canvas = {width: 640, height: 480, getContext: () => ({fillRect() {}, drawImage() {}})};
  class Controller {
    constructor() { this.worker = {terminate() {}}; }
    addImageTargetsFromBuffer() {}
    async detect() { return {featurePoints: []}; }
    async match() { return {modelViewTransform: null}; }
    dispose() {}
  }
  const scanner = new LogoScanner({video, canvas, targetUrl: '/target.mind', clock, secureContext: true,
    mediaDevices: {async getUserMedia() { permissionRequests += 1; return stream; }},
    loadController: async () => ({Controller}),
    onState: (state, text) => states.push([state, text]), onRecognized: () => { redirects += 1; }, ...overrides});
  return {scanner, states, timers, video, stream, stopped: () => stopped, redirects: () => redirects, requests: () => permissionRequests};
}

test('camera never activates on construction and requests permission only on start', async () => {
  const f = fixture({mediaDevices: {getUserMedia: async () => { throw Object.assign(new Error(), {name: 'NotAllowedError'}); }}});
  assert.equal(f.states.length, 0);
  assert.equal(f.video.srcObject, null);
  await f.scanner.start();
  assert.equal(f.states[0][0], 'permission');
  assert.match(f.states.at(-1)[1], /permission was denied/);
  assert.equal(f.scanner.active, false);
});

test('insecure contexts and missing camera support give a direct-link fallback message', async () => {
  for (const overrides of [{secureContext: false}, {mediaDevices: {}}]) {
    const f = fixture(overrides);
    await f.scanner.start();
    assert.equal(f.requests(), 0);
    assert.match(f.states.at(-1)[1], /office profile directly/);
  }
});

test('recognition stops every camera track and dispatches only one redirect', () => {
  const f = fixture();
  f.scanner.active = true; f.scanner.stream = f.stream;
  f.scanner.acceptRecognition(); f.scanner.acceptRecognition();
  assert.equal(f.stopped(), 1);
  assert.equal(f.redirects(), 1);
  assert.deepEqual(f.states.at(-1), ['recognized', 'PQARM Logo Recognized']);
  assert.equal(f.video.srcObject, null);
});

test('a cancelled permission request stops the stream if permission arrives late', async () => {
  let grant;
  const f = fixture({mediaDevices: {getUserMedia: () => new Promise(resolve => { grant = resolve; })}});
  const pending = f.scanner.start();
  f.scanner.stop(); grant(f.stream); await pending;
  assert.equal(f.stopped(), 1);
  assert.equal(f.video.srcObject, null);
});

test('scanning timeout is exactly twenty seconds, stops the stream and permits retry', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => ({ok: true, arrayBuffer: async () => new ArrayBuffer(8)});
  const f = fixture();
  try {
    const running = f.scanner.start(); await flush();
    assert.deepEqual(f.states.at(-1), ['scanning', 'Scanning PQARM logo...']);
    const timer = [...f.timers.values()].find(value => value.delay === 20000);
    assert.ok(timer);
    timer.fn();
    assert.deepEqual(f.states.at(-1), ['error', 'No PQARM logo detected. Please try again.']);
    assert.equal(f.stopped(), 1);
    assert.equal(f.scanner.active, false);
    await running;
    const retry = f.scanner.start(); await flush(); f.scanner.stop(); await retry;
    assert.equal(f.requests(), 2);
  } finally { f.scanner.stop(); globalThis.fetch = originalFetch; }
});

test('target loading errors release the camera and return a useful retry state', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => ({ok: false});
  const f = fixture();
  try {
    await f.scanner.start();
    assert.equal(f.stopped(), 1);
    assert.equal(f.states.at(-1)[0], 'error');
  } finally { f.scanner.stop(); globalThis.fetch = originalFetch; }
});
