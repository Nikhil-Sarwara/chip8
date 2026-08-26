/* ============================================================================
 * chip8 — browser emulator
 * A complete CHIP-8 virtual machine in vanilla JavaScript, mirroring the
 * Python core (chip8/emulator.py):
 *   4 KB RAM · 16 registers V0-VF · index register · program counter
 *   64x32 monochrome XOR display · 16-key hex keypad · 60 Hz timers
 * ========================================================================== */
"use strict";

const RAM_SIZE = 4096;
const PROGRAM_START = 0x200;
const FONT_START = 0x050;
const DISPLAY_W = 64;
const DISPLAY_H = 32;
const STACK_MAX = 16;
const FPS = 60;
const FRAME_MS = 1000 / FPS;

const FONTSET = [
  0xF0, 0x90, 0x90, 0x90, 0xF0, 0x20, 0x60, 0x20, 0x20, 0x70,
  0xF0, 0x10, 0xF0, 0x80, 0xF0, 0xF0, 0x10, 0xF0, 0x10, 0xF0,
  0x90, 0x90, 0xF0, 0x10, 0x10, 0xF0, 0x80, 0xF0, 0x90, 0xF0,
  0xF0, 0x10, 0x20, 0x40, 0x40, 0xF0, 0x90, 0xF0, 0x90, 0xF0,
  0xF0, 0x90, 0xF0, 0x10, 0xF0, 0xF0, 0x90, 0xF0, 0x90, 0x90,
  0xE0, 0x90, 0xE0, 0x90, 0xE0, 0xF0, 0x80, 0x80, 0x80, 0xF0,
  0xE0, 0x90, 0x90, 0x90, 0xE0, 0xF0, 0x80, 0xF0, 0x80, 0xF0,
  0xF0, 0x80, 0xF0, 0x80, 0x80,
];

const DEFAULT_QUIRKS = {
  shift_in_place: true,     // 8XY6/8XYE shift VX in place
  jump_offset_vx: false,    // BNNN uses V0
  memory_increment: false,  // FX55/FX65 leave I unchanged
  vf_reset_logic: true,     // 8XY1/2/3 clear VF
  clip_display: false,      // DXYN wraps at screen edges
  fx1e_vf_overflow: false,
};

class Chip8 {
  constructor(quirks = {}) {
    this.ram = new Uint8Array(RAM_SIZE);
    this.v = new Uint8Array(16);
    this.i = 0;
    this.pc = PROGRAM_START;
    this.stack = [];
    this.delayTimer = 0;
    this.soundTimer = 0;
    this.display = new Uint8Array(DISPLAY_W * DISPLAY_H);
    this.keys = new Array(16).fill(false);
    this.waitingKey = null;
    this.quirks = Object.assign({}, DEFAULT_QUIRKS, quirks);
    this.steps = 0;
    this.lastOpcode = 0;
    this._cycleRemainder = 0;
    this.ram.set(FONTSET, FONT_START);
  }

  loadRom(bytes) {
    if (bytes.byteLength + PROGRAM_START > RAM_SIZE) {
      throw new Error("ROM is too large to fit in 4 KB of RAM");
    }
    this.ram.set(bytes, PROGRAM_START);
    this.pc = PROGRAM_START;
  }

  reset() {
    const rom = this.ram.slice(PROGRAM_START);
    let end = rom.length;
    while (end > 0 && rom[end - 1] === 0) end--;
    this.v = new Uint8Array(16);
    this.i = 0;
    this.pc = PROGRAM_START;
    this.stack = [];
    this.delayTimer = 0;
    this.soundTimer = 0;
    this.display = new Uint8Array(DISPLAY_W * DISPLAY_H);
    this.keys = new Array(16).fill(false);
    this.waitingKey = null;
    this.steps = 0;
    this.lastOpcode = 0;
    this._cycleRemainder = 0;
    this.ram.fill(0);
    this.ram.set(FONTSET, FONT_START);
    if (end > 0) this.ram.set(rom.subarray(0, end), PROGRAM_START);
  }

  keyDown(k) { if (k >= 0 && k < 16) this.keys[k] = true; }
  keyUp(k) { if (k >= 0 && k < 16) this.keys[k] = false; }
  pressedKey() {
    for (let k = 0; k < 16; k++) if (this.keys[k]) return k;
    return null;
  }

  tickTimers() {
    if (this.delayTimer > 0) this.delayTimer--;
    if (this.soundTimer > 0) this.soundTimer--;
  }

  get soundActive() { return this.soundTimer > 0; }

  /* One frame of emulation: ~cpuHz/60 instructions + one timer tick. */
  runFrame(cpuHz) {
    const cycles = this._cycleRemainder + cpuHz / FPS;
    const whole = Math.floor(cycles + 1e-9);
    this._cycleRemainder = cycles - whole;
    for (let n = 0; n < whole; n++) this.step();
    this.tickTimers();
  }

  step() {
    if (this.waitingKey !== null) {
      const key = this.pressedKey();
      if (key === null) return this.lastOpcode;
      this.v[this.waitingKey] = key;
      this.waitingKey = null;
    }
    const opcode = (this.ram[this.pc] << 8) | this.ram[this.pc + 1];
    this.pc += 2;
    this.lastOpcode = opcode;
    this.execute(opcode);
    this.steps++;
    return opcode;
  }

  execute(op) {
    const top = op & 0xF000;
    const x = (op >> 8) & 0x0F;
    const y = (op >> 4) & 0x0F;
    const n = op & 0x000F;
    const nn = op & 0x00FF;
    const nnn = op & 0x0FFF;

    switch (top) {
      case 0x0000:
        if (op === 0x00E0) this.display.fill(0);
        else if (op === 0x00EE) this.pc = this.stack.pop();
        break;
      case 0x1000: this.pc = nnn; break;
      case 0x2000:
        if (this.stack.length >= STACK_MAX) throw new Error("Stack overflow");
        this.stack.push(this.pc);
        this.pc = nnn;
        break;
      case 0x3000: if (this.v[x] === nn) this.pc += 2; break;
      case 0x4000: if (this.v[x] !== nn) this.pc += 2; break;
      case 0x5000: if (this.v[x] === this.v[y]) this.pc += 2; break;
      case 0x6000: this.v[x] = nn; break;
      case 0x7000: this.v[x] = (this.v[x] + nn) & 0xFF; break;
      case 0x8000: this.alu(x, y, n); break;
      case 0x9000: if (this.v[x] !== this.v[y]) this.pc += 2; break;
      case 0xA000: this.i = nnn; break;
      case 0xB000: {
        const reg = this.quirks.jump_offset_vx ? x : 0;
        this.pc = nnn + this.v[reg];
        break;
      }
      case 0xC000: this.v[x] = Math.floor(Math.random() * 256) & nn; break;
      case 0xD000: this.draw(x, y, n); break;
      case 0xE000:
        if (nn === 0x9E && this.keys[this.v[x] & 0x0F]) this.pc += 2;
        else if (nn === 0xA1 && !this.keys[this.v[x] & 0x0F]) this.pc += 2;
        break;
      case 0xF000: this.fx(x, nn); break;
    }
  }

  alu(x, y, sub) {
    const vx = this.v[x], vy = this.v[y];
    switch (sub) {
      case 0x0: this.v[x] = vy; break;
      case 0x1: this.v[x] = vx | vy; if (this.quirks.vf_reset_logic) this.v[0xF] = 0; break;
      case 0x2: this.v[x] = vx & vy; if (this.quirks.vf_reset_logic) this.v[0xF] = 0; break;
      case 0x3: this.v[x] = vx ^ vy; if (this.quirks.vf_reset_logic) this.v[0xF] = 0; break;
      case 0x4:
        this.v[0xF] = vx + vy > 0xFF ? 1 : 0;
        this.v[x] = (vx + vy) & 0xFF;
        break;
      case 0x5:
        this.v[0xF] = vx >= vy ? 1 : 0;
        this.v[x] = (vx - vy) & 0xFF;
        break;
      case 0x6:
        if (this.quirks.shift_in_place) { this.v[0xF] = vx & 1; this.v[x] = vx >> 1; }
        else { this.v[0xF] = vy & 1; this.v[x] = vy >> 1; }
        break;
      case 0x7:
        this.v[0xF] = vy >= vx ? 1 : 0;
        this.v[x] = (vy - vx) & 0xFF;
        break;
      case 0xE:
        if (this.quirks.shift_in_place) { this.v[0xF] = (vx >> 7) & 1; this.v[x] = (vx << 1) & 0xFF; }
        else { this.v[0xF] = (vy >> 7) & 1; this.v[x] = (vy << 1) & 0xFF; }
        break;
    }
  }

  draw(x, y, height) {
    const vx = this.v[x], vy = this.v[y];
    this.v[0xF] = 0;
    for (let row = 0; row < height; row++) {
      const sprite = this.ram[this.i + row];
      for (let col = 0; col < 8; col++) {
        if (!(sprite & (0x80 >> col))) continue;
        let px = vx + col;
        let py = vy + row;
        if (this.quirks.clip_display) {
          if (px >= DISPLAY_W || py >= DISPLAY_H) continue;
        } else {
          px %= DISPLAY_W;
          py %= DISPLAY_H;
        }
        const idx = py * DISPLAY_W + px;
        if (this.display[idx]) this.v[0xF] = 1;
        this.display[idx] ^= 1;
      }
    }
  }

  fx(x, sub) {
    switch (sub) {
      case 0x07: this.v[x] = this.delayTimer; break;
      case 0x0A: this.waitingKey = x; break;          // PC freezes until a key
      case 0x15: this.delayTimer = this.v[x]; break;
      case 0x18: this.soundTimer = this.v[x]; break;
      case 0x1E:
        if (this.quirks.fx1e_vf_overflow && this.i + this.v[x] > 0xFFFF) this.v[0xF] = 1;
        this.i = (this.i + this.v[x]) & 0xFFFF;
        break;
      case 0x29: this.i = FONT_START + (this.v[x] & 0x0F) * 5; break;
      case 0x33:
        this.ram[this.i] = Math.floor(this.v[x] / 100);
        this.ram[this.i + 1] = Math.floor(this.v[x] / 10) % 10;
        this.ram[this.i + 2] = this.v[x] % 10;
        break;
      case 0x55:
        for (let r = 0; r <= x; r++) this.ram[this.i + r] = this.v[r];
        if (this.quirks.memory_increment) this.i += x + 1;
        break;
      case 0x65:
        for (let r = 0; r <= x; r++) this.v[r] = this.ram[this.i + r];
        if (this.quirks.memory_increment) this.i += x + 1;
        break;
    }
  }
}

/* ============================================================================
 * App controller — wires the emulator to the skeuomorphic console DOM
 * ========================================================================== */
class EmulatorApp {
  constructor() {
    this.machine = new Chip8();
    this.running = false;
    this.powered = true;
    this.muted = false;
    this.romName = "— none —";
    this.listeners = new Map();          // key -> {down, up}

    this.el = {
      screen: document.getElementById("screen"),
      power: document.getElementById("btn-power"),
      play: document.getElementById("btn-play"),
      step: document.getElementById("btn-step"),
      reset: document.getElementById("btn-reset"),
      mute: document.getElementById("btn-mute"),
      fullscreen: document.getElementById("btn-fullscreen"),
      help: document.getElementById("btn-help"),
      upload: document.getElementById("btn-upload"),
      file: document.getElementById("file-rom"),
      ledPower: document.getElementById("led-power"),
      ledSound: document.getElementById("led-sound"),
      speed: document.getElementById("speed-slider"),
      speedLabel: document.getElementById("speed-label"),
      romSearch: document.getElementById("rom-search"),
      romList: document.getElementById("rom-list"),
      statusRom: document.getElementById("status-rom"),
      statusFreq: document.getElementById("status-freq"),
      keypad: document.getElementById("keypad"),
      helpModal: document.getElementById("help-modal"),
      closeHelp: document.getElementById("btn-close-help"),
    };
    this.el.screen.width = DISPLAY_W * 10;
    this.el.screen.height = DISPLAY_H * 10;
    this.ctx = this.el.screen.getContext("2d");
    this.ctx.imageSmoothingEnabled = false;
    this.offscreen = document.createElement("canvas");
    this.offscreen.width = DISPLAY_W;
    this.offscreen.height = DISPLAY_H;
    this.offscreenCtx = this.offscreen.getContext("2d");
    this.imageData = this.offscreenCtx.createImageData(DISPLAY_W, DISPLAY_H);
    this.pixelData = this.imageData.data;

    this.audioCtx = null;
    this.soundOsc = null;
    this.soundGain = null;
    this.soundWasActive = false;

    this.pixelOn = this.readPhosphor();
    this.pixelOff = [0, 0, 0, 255];

    this.bindEvents();
    this.loadRomList();
    this.updateSpeedLabel();
    this.render();
    this.el.ledPower.classList.add("on");
    requestAnimationFrame((t) => this.loop(t));
  }

  readPhosphor() {
    const value = getComputedStyle(document.documentElement)
      .getPropertyValue("--phosphor").trim() || "#33ff66";
    const m = value.match(/[\dA-Fa-f]{6}/);
    const hex = m ? m[0] : "33ff66";
    return [parseInt(hex.substr(0, 2), 16), parseInt(hex.substr(2, 2), 16), parseInt(hex.substr(4, 2), 16), 255];
  }

  bindEvents() {
    this.el.play.addEventListener("click", () => this.togglePlay());
    this.el.step.addEventListener("click", () => { this.running = false; this.updatePlayBtn(); this.machine.step(); this.render(); });
    this.el.reset.addEventListener("click", () => { this.machine.reset(); this.render(); this.romName && (this.el.statusRom.textContent = this.romName); });
    this.el.power.addEventListener("click", () => this.togglePower());
    this.el.mute.addEventListener("click", () => {
      this.muted = !this.muted;
      this.el.mute.classList.toggle("engaged", this.muted);
      if (this.muted) this.stopSound();
    });
    this.el.fullscreen.addEventListener("click", () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen().catch(() => {});
    });
    this.el.help.addEventListener("click", () => { this.el.helpModal.hidden = false; this.el.helpModal.classList.add("open"); });
    this.el.closeHelp.addEventListener("click", () => { this.el.helpModal.classList.remove("open"); this.el.helpModal.hidden = true; });
    this.el.helpModal.addEventListener("click", (e) => { if (e.target === this.el.helpModal) { this.el.helpModal.classList.remove("open"); this.el.helpModal.hidden = true; } });

    // File upload
    this.el.upload.addEventListener("click", () => this.el.file.click());
    this.el.file.addEventListener("change", async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const buf = await file.arrayBuffer();
      const name = file.name.replace(/\.(ch8|bin|rom|c8|octo)$/i, "");
      this.loadRom(new Uint8Array(buf), name);
      e.target.value = "";
    });

    // Drag-and-drop ROM upload
    this._setupDragDrop();

    this.el.speed.addEventListener("input", () => this.updateSpeedLabel());
    this.el.romSearch.addEventListener("input", () => this.filterRomList());

    document.querySelectorAll("[data-theme-btn]").forEach((btn) => {
      btn.addEventListener("click", () => this.setTheme(btn.dataset.themeBtn));
    });

    window.addEventListener("keydown", (e) => this.onKey(e, true));
    window.addEventListener("keyup", (e) => this.onKey(e, false));

    // keypad buttons (touch friendly)
    this.el.keypad.addEventListener("pointerdown", (e) => {
      const btn = e.target.closest(".key");
      if (!btn) return;
      e.preventDefault();
      this.machine.keyDown(parseInt(btn.dataset.key, 16));
      btn.classList.add("pressed");
    });
    this.el.keypad.addEventListener("pointerup", (e) => {
      const btn = e.target.closest(".key");
      if (!btn) return;
      this.machine.keyUp(parseInt(btn.dataset.key, 16));
      btn.classList.remove("pressed");
    });
    this.el.keypad.addEventListener("pointerleave", () => {
      for (let k = 0; k < 16; k++) this.machine.keyUp(k);
      document.querySelectorAll(".key.pressed").forEach((b) => b.classList.remove("pressed"));
    });
  }

  _setupDragDrop() {
    const overlay = document.getElementById("drop-overlay");
    if (!overlay) return;
    let dragCounter = 0;
    document.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragCounter++;
      overlay.classList.add("visible");
    });
    document.addEventListener("dragleave", (e) => {
      e.preventDefault();
      dragCounter--;
      if (dragCounter <= 0) { dragCounter = 0; overlay.classList.remove("visible"); }
    });
    document.addEventListener("dragover", (e) => e.preventDefault());
    document.addEventListener("drop", async (e) => {
      e.preventDefault();
      dragCounter = 0;
      overlay.classList.remove("visible");
      const file = e.dataTransfer.files[0];
      if (!file) return;
      const buf = await file.arrayBuffer();
      const name = file.name.replace(/\.(ch8|bin|rom|c8|octo)$/i, "");
      this.loadRom(new Uint8Array(buf), name);
    });
  }

  onKey(e, down) {
    // Don't intercept when typing in input fields
    const tag = e.target.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || e.target.isContentEditable) return;

    // --- Keyboard shortcuts (non-conflicting keys only) ---
    if (down && !e.repeat) {
      switch (e.code) {
        case "Space":       e.preventDefault(); this.togglePlay(); return;
        case "KeyN":        e.preventDefault(); this.running = false; this.updatePlayBtn(); this.machine.step(); this.render(); return;
        case "Backspace":   e.preventDefault(); this.machine.reset(); this.render(); this.romName && (this.el.statusRom.textContent = this.romName); return;
        case "KeyM":        e.preventDefault(); this.muted = !this.muted; this.el.mute.classList.toggle("engaged", this.muted); if (this.muted) this.stopSound(); return;
        case "KeyG":        e.preventDefault(); if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => {}); return;
        case "KeyH":        e.preventDefault(); this.el.helpModal.hidden = false; this.el.helpModal.classList.toggle("open"); return;
        case "Escape":      e.preventDefault(); this.el.helpModal.classList.remove("open"); this.el.helpModal.hidden = true; return;
      }
    }
    // Allow Escape to close help on keyup too
    if (!down && e.code === "Escape") { this.el.helpModal.classList.remove("open"); this.el.helpModal.hidden = true; return; }

    // --- Hex keypad mapping ---
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    const hex = KEYMAP[key];
    if (hex === undefined) return;
    e.preventDefault();
    if (down && !e.repeat) this.machine.keyDown(hex);
    else if (!down) this.machine.keyUp(hex);
    const btn = this.el.keypad.querySelector(`.key[data-key="${hex.toString(16).toUpperCase()}"]`);
    if (btn) btn.classList.toggle("pressed", down);
  }

  setTheme(name) {
    document.documentElement.setAttribute("data-theme", name);
    document.querySelectorAll("[data-theme-btn]").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.themeBtn === name));
    this.pixelOn = this.readPhosphor();
  }

  togglePower() {
    this.powered = !this.powered;
    this.el.ledPower.classList.toggle("on", this.powered);
    this.el.power.setAttribute("aria-pressed", String(this.powered));
    this.el.power.querySelector(".switch-label").textContent = this.powered ? "ON" : "OFF";
    if (!this.powered) {
      this.running = false;
      this.stopSound();
      this.updatePlayBtn();
      this.render();
    } else if (this.romName !== "— none —") {
      this.startPlay();
    }
  }

  togglePlay() {
    if (this.running) { this.running = false; this.stopSound(); }
    else this.startPlay();
    this.updatePlayBtn();
  }

  startPlay() {
    if (!this.powered) return;
    this.running = true;
    this.updatePlayBtn();
  }

  updatePlayBtn() {
    this.el.play.textContent = this.running ? "⏸" : "▶";
    this.el.play.classList.toggle("engaged", this.running);
  }

  updateSpeedLabel() {
    const hz = parseInt(this.el.speed.value, 10);
    this.el.speedLabel.textContent = `${hz} Hz`;
    this.el.statusFreq.textContent = `${hz} Hz · ${FPS} FPS`;
  }

  async loadRomList() {
    try {
      const res = await fetch("/roms.json");
      const roms = await res.json();
      this.allRoms = roms;
      this.renderRomList(roms);
    } catch (err) {
      this.el.romList.innerHTML = "<li class='rom-empty'>ROM library unavailable — upload a .ch8 file instead.</li>";
    }
  }

  renderRomList(roms) {
    this.el.romList.innerHTML = "";
    roms.forEach((rom) => {
      const li = document.createElement("li");
      li.className = "rom-card";
      li.dataset.file = rom.file;
      li.innerHTML = `<span class="rom-name">${escapeHtml(rom.name)}</span><span class="rom-size">${rom.size} B</span>`;
      li.addEventListener("click", async () => {
        try {
          const res = await fetch("/roms/" + encodeURIComponent(rom.file));
          const buf = await res.arrayBuffer();
          this.loadRom(new Uint8Array(buf), rom.name);
        } catch (err) {
          alert("Failed to load ROM: " + rom.file);
        }
      });
      this.el.romList.appendChild(li);
    });
  }

  filterRomList() {
    const q = this.el.romSearch.value.toLowerCase();
    document.querySelectorAll(".rom-card").forEach((card) => {
      card.style.display = card.dataset.file.toLowerCase().includes(q) ? "" : "none";
    });
  }

  loadRom(bytes, name) {
    try {
      this.machine.loadRom(bytes);
      this.romName = name || "custom";
      this.el.statusRom.textContent = this.romName;
      this.machine.reset();
      this.render();
      this.startPlay();
    } catch (err) {
      alert(err.message);
    }
  }

  loop(timestamp) {
    if (this._lastTime === undefined) this._lastTime = timestamp;
    let delta = timestamp - this._lastTime;
    this._lastTime = timestamp;
    if (delta > 250) delta = 250;                     // tab was hidden — skip burst

    if (this.powered && this.running) {
      this._frameAccum = (this._frameAccum || 0) + delta;
      const cpuHz = parseInt(this.el.speed.value, 10);
      while (this._frameAccum >= FRAME_MS) {
        this.machine.runFrame(cpuHz);
        this._frameAccum -= FRAME_MS;
      }
      this.updateSpeedLabel();
    }
    this.updateSound();
    this.render();
    requestAnimationFrame((t) => this.loop(t));
  }

  updateSound() {
    const active = this.machine.soundActive && this.powered && !this.muted;
    this.el.ledSound.classList.toggle("on", this.machine.soundActive);
    if (active && !this.soundWasActive) this.startSound();
    else if (!active && this.soundWasActive) this.stopSound();
    this.soundWasActive = active;
  }

  startSound() {
    try {
      if (!this.audioCtx) this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (this.audioCtx.state === "suspended") this.audioCtx.resume();
      this.soundOsc = this.audioCtx.createOscillator();
      this.soundGain = this.audioCtx.createGain();
      this.soundOsc.type = "square";
      this.soundOsc.frequency.value = 440;
      this.soundGain.gain.value = 0.06;
      this.soundOsc.connect(this.soundGain).connect(this.audioCtx.destination);
      this.soundOsc.start();
    } catch (err) { /* audio unavailable — ignore */ }
  }

  stopSound() {
    if (this.soundOsc) { try { this.soundOsc.stop(); } catch (e) {} this.soundOsc.disconnect(); this.soundOsc = null; }
    if (this.soundGain) this.soundGain.disconnect();
  }

  render() {
    const display = this.machine.display;
    const px = this.pixelData;
    const lit = this.powered ? this.pixelOn : this.pixelOff;
    for (let i = 0; i < display.length; i++) {
      const off = i * 4;
      const c = display[i] ? lit : this.pixelOff;
      px[off] = c[0]; px[off + 1] = c[1]; px[off + 2] = c[2]; px[off + 3] = 255;
    }
    this.offscreenCtx.putImageData(this.imageData, 0, 0);
    this.ctx.clearRect(0, 0, this.el.screen.width, this.el.screen.height);
    this.ctx.drawImage(this.offscreen, 0, 0, this.el.screen.width, this.el.screen.height);
  }
}

const KEYMAP = {
  "1": 0x1, "2": 0x2, "3": 0x3, "4": 0xC,
  "q": 0x4, "w": 0x5, "e": 0x6, "r": 0xD,
  "a": 0x7, "s": 0x8, "d": 0x9, "f": 0xE,
  "z": 0xA, "x": 0x0, "c": 0xB, "v": 0xF,
};

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

document.addEventListener("DOMContentLoaded", () => {
  window.emulator = new EmulatorApp();
});