const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

export class LogoScanner {
  constructor({video, canvas, targetUrl, onState, onRecognized, mediaDevices, secureContext,
               loadController = () => import('../vendor/mindar/mindar-image.prod.js'), timeoutMs = 20000,
               clock = globalThis}) {
    Object.assign(this, {video, canvas, targetUrl, onState, onRecognized, mediaDevices, secureContext, loadController, timeoutMs, clock});
    this.session = 0;
    this.recognized = false;
    this.active = false;
  }

  state(name, message) { this.onState(name, message); }

  stop() {
    this.session += 1;
    this.active = false;
    this.clock.clearTimeout(this.timer);
    this.timer = null;
    if (this.stream) this.stream.getTracks().forEach(track => track.stop());
    this.stream = null;
    this.video.srcObject = null;
    if (this.controller) {
      this.controller.dispose();
      this.controller.worker?.terminate();
      this.controller = null;
    }
  }

  fail(message) { this.stop(); this.state('error', message); }

  async start() {
    if (this.active || this.recognized) return;
    this.stop();
    if (!this.secureContext) {
      this.fail('Camera scanning needs a secure HTTPS connection. Open the office profile directly or use HTTPS.');
      return;
    }
    if (!this.mediaDevices?.getUserMedia) {
      this.fail('This browser does not support camera scanning. Try an up-to-date Safari or Chrome, or open the office profile directly.');
      return;
    }
    this.active = true;
    const session = this.session;
    try {
      this.state('permission', 'Allow camera access in your browser to scan the PQARM logo.');
      const stream = await this.mediaDevices.getUserMedia({audio: false, video: {facingMode: {ideal: 'environment'}, width: {ideal: 1280}, height: {ideal: 720}}});
      if (session !== this.session) { stream.getTracks().forEach(track => track.stop()); return; }
      this.stream = stream;
      this.video.srcObject = stream;
      this.timer = this.clock.setTimeout(() => this.fail('The camera could not start. Check that another app is not using it, then retry.'), 15000);
      await this.video.play();
      this.state('loading', 'Preparing logo recognition...');
      const {Controller} = await this.loadController();
      if (session !== this.session) return;
      const controller = new Controller({inputWidth: this.canvas.width, inputHeight: this.canvas.height, maxTrack: 1});
      this.controller = controller;
      controller.worker.onerror = () => { if (session === this.session) this.fail('Logo recognition could not start. Please retry or open the office profile directly.'); };
      const response = await fetch(this.targetUrl);
      if (!response.ok) throw new Error('target-unavailable');
      const buffer = await response.arrayBuffer();
      if (session !== this.session) return;
      controller.addImageTargetsFromBuffer(buffer);
      this.clock.clearTimeout(this.timer);
      this.state('scanning', 'Scanning PQARM logo...');
      this.timer = this.clock.setTimeout(() => this.fail('No PQARM logo detected. Please try again.'), this.timeoutMs);
      await this.scanFrames(controller, session);
    } catch (error) {
      if (session !== this.session) return;
      const messages = {
        NotAllowedError: 'Camera permission was denied. Allow camera access in your browser settings and select Retry, or open the office profile directly.',
        SecurityError: 'Your browser blocked camera access. Check the secure connection and camera permissions.',
        NotFoundError: 'No camera was found. Use a device with a camera, or open the office profile directly.',
        NotReadableError: 'The camera is unavailable or being used by another app. Close that app and select Retry.',
        OverconstrainedError: 'This camera cannot use the requested settings. Try another browser or open the office profile directly.',
      };
      this.fail(messages[error.name] || 'Logo recognition could not run on this device. Check your connection, improve the lighting and select Retry, or open the office profile directly.');
    }
  }

  async scanFrames(controller, session) {
    const context = this.canvas.getContext('2d', {willReadFrequently: true});
    if (!context) throw new Error('canvas-unavailable');
    let consecutive = 0;
    while (this.active && this.session === session) {
      if (this.video.readyState < 2) { await wait(120); continue; }
      // Letterbox the full frame; do not distort either the camera image or logo.
      context.fillStyle = '#ffffff';
      context.fillRect(0, 0, this.canvas.width, this.canvas.height);
      const scale = Math.min(this.canvas.width / this.video.videoWidth, this.canvas.height / this.video.videoHeight);
      const width = this.video.videoWidth * scale, height = this.video.videoHeight * scale;
      context.drawImage(this.video, (this.canvas.width - width) / 2, (this.canvas.height - height) / 2, width, height);
      const {featurePoints} = await controller.detect(this.canvas);
      if (session !== this.session) return;
      const {modelViewTransform} = await controller.match(featurePoints, 0);
      if (session !== this.session) return;
      consecutive = modelViewTransform ? consecutive + 1 : 0;
      if (consecutive >= 2) { this.acceptRecognition(); return; }
      await wait(140);
    }
  }

  acceptRecognition() {
    if (this.recognized || !this.active) return;
    this.recognized = true;
    this.stop();
    this.state('recognized', 'PQARM Logo Recognized');
    this.onRecognized();
  }
}

if (typeof document !== 'undefined') {
  const root = document.querySelector('[data-logo-scanner]');
  if (root) {
    const start = document.getElementById('scanner-start'), stop = document.getElementById('scanner-stop');
    const status = document.getElementById('scanner-status'), progress = document.getElementById('scanner-progress');
    const placeholder = document.getElementById('scanner-placeholder');
    let progressTimer, redirectTimer;
    const scanner = new LogoScanner({
      video: document.getElementById('logo-video'), canvas: document.getElementById('logo-canvas'),
      targetUrl: root.dataset.targetUrl, mediaDevices: navigator.mediaDevices, secureContext: globalThis.isSecureContext,
      onState(state, message) {
        status.textContent = message;
        status.dataset.state = state;
        const busy = ['permission', 'loading', 'scanning'].includes(state);
        start.disabled = busy || state === 'recognized';
        start.textContent = state === 'error' ? 'Retry' : busy ? 'Scanning...' : 'Start scanning';
        stop.hidden = !busy;
        placeholder.hidden = ['loading', 'scanning'].includes(state);
        progress.hidden = state !== 'scanning';
        clearInterval(progressTimer);
        if (state === 'scanning') {
          const started = Date.now();
          progress.value = 0;
          progressTimer = setInterval(() => { progress.value = (Date.now() - started) / 1000; }, 250);
        }
      },
      onRecognized() { redirectTimer = setTimeout(() => location.assign(root.dataset.profileUrl), 900); },
    });
    start.addEventListener('click', () => scanner.start());
    stop.addEventListener('click', () => { scanner.stop(); scanner.state('idle', 'Camera stopped. Select Start scanning to try again.'); });
    const leave = () => { scanner.stop(); clearInterval(progressTimer); clearTimeout(redirectTimer); };
    window.addEventListener('pagehide', leave);
    document.addEventListener('visibilitychange', () => {
      if (document.hidden && scanner.active) { leave(); scanner.state('idle', 'Camera paused while this page is hidden. Select Start scanning to resume.'); }
    });
  }
}
