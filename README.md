# chip8 🖥️

A complete, from-scratch **CHIP-8** virtual machine — the 1970s 8-bit
interpreted computer — written in Python, with a skeuomorphic web console
that runs in your browser.

> **▶ Play it live:** <https://chip8-hazel.vercel.app> (Vercel)

---

## The Machine

- **CPU:** the full ~35-instruction CHIP-8 set with selectable "quirks"
  (shift behaviour, jump offset register, memory increment, VF reset, display
  clipping) so it matches original hardware *or* modern interpreters — see
  `chip8/emulator.py`.
- **Memory:** 4 KB RAM (0x000–0xFFF), programs loaded at 0x200, 16-entry stack.
- **Registers:** 16 × 8-bit data registers (V0–VF), 16-bit index register (I),
  program counter (PC).
- **Display:** 64×32 monochrome grid, sprite drawing with **XOR logic** and
  VF collision flag.
- **Input:** 16-key hexadecimal keypad (0–F), mapped to a modern keyboard.
- **Timers:** delay + sound timers ticking at **60 Hz**; the sound timer drives
  a beeper while non-zero.

## Repository Layout

```
chip8/            Python emulator core (the real machine)
  emulator.py     CPU, RAM, registers, timers, display, keypad, quirks
  cli.py          headless runner with ASCII frame dump
tests/            pytest suite (46 tests — instruction set, timers, display…)
app.py            Flask server (local + Vercel)
web/              the browser console
  index.html      skeuomorphic 1978 COSMAC-VIP-style console
  css/styles.css  brushed metal + CRT + bevels + phosphor themes
  js/emulator.js  full CHIP-8 core in vanilla JS (mirrors the Python core)
  roms/           19 classic ROMs + test ROM (see ATTRIBUTION.md)
vercel.json       Vercel serverless deployment config
```

## Run it yourself

```bash
pip install -r requirements.txt

# headless Python emulation
python -m chip8.cli web/roms/IBM\ Logo.ch8 --frames 240 --ascii 60

# web console
python app.py          # → http://localhost:5000
```

## Web console features

- Built-in **ROM library** (Pong, Space Invaders, Tetris, Breakout, demos…)
  with search — or upload your own `.ch8`
- **Transport controls:** power, play/pause, single-step, reset
- **Clock dial:** CPU speed 100–1500 Hz (timers always at 60 Hz)
- **Phosphor themes:** green / amber / white CRT
- Beep through the sound timer (mutable), screen-fit fullscreen
- Responsive, touch-friendly layout for phones and tablets

## Keyboard map

```
CHIP-8:  1 2 3 C    4 5 6 D    7 8 9 E    A 0 B F
Keypad:  1 2 3 4    q w e r    a s d f    z x c v
```

## Tests

```bash
python -m pytest tests/ -v
```

46 tests cover the RAM layout, every opcode family, XOR display collisions,
wraparound, the 60 Hz timer cadence and the full keypad behaviour.

## License

MIT — see [LICENSE](LICENSE). Classic ROMs bundled for preservation with
attribution in [`web/roms/ATTRIBUTION.md`](web/roms/ATTRIBUTION.md).