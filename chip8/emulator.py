"""chip8.emulator — a complete CHIP-8 virtual machine implementation.

Implements the classic 1970s CHIP-8 specification:

* 4 KB of RAM (0x000-0xFFF), program loaded at 0x200
* 16 8-bit data registers (V0-VF)
* Index register (I) and program counter (PC)
* 16-level call stack
* 64x32 monochrome display rendered with XOR logic
  (VF set to 1 when a sprite pixel collides with a lit pixel)
* 16-key hexadecimal keypad (0-F)
* Delay and sound timers running at 60 Hz
* The full ~35-instruction set with selectable "quirks"
  so behaviour matches both original hardware and modern interpreters.
"""

from __future__ import annotations

import random
from typing import List, Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

RAM_SIZE = 4096          # 4 KB
PROGRAM_START = 0x200    # programs are loaded at memory address 0x200
FONT_START = 0x050       # font data location (modern interpreters)
FONT_SIZE = 5            # each digit is a 5-byte sprite
DISPLAY_WIDTH = 64
DISPLAY_HEIGHT = 32
STACK_DEPTH = 16

# Standard CHIP-8 fontset: 5 bytes per character, 0x0-0xF
FONTSET = bytes([
    0xF0, 0x90, 0x90, 0x90, 0xF0,  # 0
    0x20, 0x60, 0x20, 0x20, 0x70,  # 1
    0xF0, 0x10, 0xF0, 0x80, 0xF0,  # 2
    0xF0, 0x10, 0xF0, 0x10, 0xF0,  # 3
    0x90, 0x90, 0xF0, 0x10, 0x10,  # 4
    0xF0, 0x80, 0xF0, 0x10, 0xF0,  # 5
    0xF0, 0x80, 0xF0, 0x90, 0xF0,  # 6
    0xF0, 0x10, 0x20, 0x40, 0x40,  # 7
    0xF0, 0x90, 0xF0, 0x90, 0xF0,  # 8
    0xF0, 0x90, 0xF0, 0x10, 0xF0,  # 9
    0xF0, 0x90, 0xF0, 0x90, 0x90,  # A
    0xE0, 0x90, 0xE0, 0x90, 0xE0,  # B
    0xF0, 0x80, 0x80, 0x80, 0xF0,  # C
    0xE0, 0x90, 0x90, 0x90, 0xE0,  # D
    0xF0, 0x80, 0xF0, 0x80, 0xF0,  # E
    0xF0, 0x80, 0xF0, 0x80, 0x80,  # F
])

DEFAULT_QUIRKS = {
    # 8XY6 / 8XYE: shift VX in place (True = modern) vs shift VY into VX
    "shift_in_place": True,
    # BNNN: jump to NNN + VX (True = modern, uses VX) vs NNN + V0
    "jump_offset_vx": False,
    # FX55 / FX65: increment I after load/store (True = modern)
    "memory_increment": False,
    # 8XY1/8XY2/8XY3: reset VF to 0 (True = modern common behaviour)
    "vf_reset_logic": True,
    # DXYN: clip sprites at screen edges (True) vs wrap-around (False = original)
    "clip_display": False,
    # FX1E: set VF to 1 on I overflow (True = some modern interpreters)
    "fx1e_vf_overflow": False,
}


class Chip8:
    """A single CHIP-8 virtual machine instance."""

    def __init__(self, quirks: Optional[dict] = None, seed: Optional[int] = None) -> None:
        self.ram = bytearray(RAM_SIZE)          # 4 KB of memory
        self.v = [0] * 16                       # 16 8-bit registers V0-VF
        self.i = 0                              # index register (16-bit)
        self.pc = PROGRAM_START                 # program counter
        self.stack: List[int] = []              # call stack
        self.delay_timer = 0                    # delay timer (60 Hz)
        self.sound_timer = 0                    # sound timer (60 Hz)
        self.display = bytearray(DISPLAY_WIDTH * DISPLAY_HEIGHT)  # 0 or 1
        self.keys = [False] * 16                # hex keypad 0-F
        self.waiting_key: Optional[int] = None  # register awaiting a keypress (FX0A)
        self._rng = random.Random(seed)
        self._cycle_remainder = 0.0
        self.quirks = dict(DEFAULT_QUIRKS)
        if quirks:
            self.quirks.update(quirks)
        self._load_fontset()
        self.steps = 0          # instruction counter (diagnostics)
        self.last_opcode = 0    # most recently executed opcode (diagnostics)

    # ------------------------------------------------------------------
    # Initialisation / data loading
    # ------------------------------------------------------------------

    def _load_fontset(self) -> None:
        self.ram[FONT_START:FONT_START + len(FONTSET)] = FONTSET

    def load_rom(self, data: bytes, addr: int = PROGRAM_START) -> None:
        """Load a ROM binary into RAM at the given address (default 0x200)."""
        if addr + len(data) > RAM_SIZE:
            raise ValueError(
                f"ROM of {len(data)} bytes does not fit at 0x{addr:03X} "
                f"(RAM is {RAM_SIZE} bytes)"
            )
        self.ram[addr:addr + len(data)] = data
        self.pc = addr

    def reset(self) -> None:
        """Reset the machine to a clean state but keep the loaded ROM."""
        rom = bytes(self.ram[PROGRAM_START:])
        self.__init__(quirks=dict(self.quirks))
        # keep the ROM that was loaded (find trailing zeros as end marker)
        end = len(rom)
        while end > 0 and rom[end - 1] == 0:
            end -= 1
        if end:
            self.load_rom(rom[:end])

    # ------------------------------------------------------------------
    # Keypad
    # ------------------------------------------------------------------

    def key_down(self, key: int) -> None:
        if 0 <= key < 16:
            self.keys[key] = True

    def key_up(self, key: int) -> None:
        if 0 <= key < 16:
            self.keys[key] = False

    def _pressed_key(self) -> Optional[int]:
        for k, pressed in enumerate(self.keys):
            if pressed:
                return k
        return None

    # ------------------------------------------------------------------
    # The interpreter loop
    # ------------------------------------------------------------------

    def run_frame(self, dt: float = 1.0 / 60.0, cpu_hz: float = 700.0) -> None:
        """Run the CPU for one frame's worth of time.

        Executes roughly (cpu_hz * dt) instructions (fractional cycles are
        accumulated across frames) and then ticks both timers once,
        matching the 60 Hz timer cadence.
        """
        cycles = self._cycle_remainder + cpu_hz * dt
        whole = int(cycles + 1e-9)          # guard against float rounding
        self._cycle_remainder = cycles - whole
        for _ in range(whole):
            self.step()
        self.tick_timers()

    def tick_timers(self) -> None:
        """Decrement both timers. Call at 60 Hz."""
        if self.delay_timer > 0:
            self.delay_timer -= 1
        if self.sound_timer > 0:
            self.sound_timer -= 1

    @property
    def sound_active(self) -> bool:
        return self.sound_timer > 0

    def step(self) -> int:
        """Fetch and execute a single instruction. Returns the opcode.

        While FX0A is waiting for a keypress the PC is frozen and the call
        returns the pending opcode without executing anything.
        """
        # FX0A wait: complete the pending keypress or no-op this tick
        if self.waiting_key is not None:
            key = self._pressed_key()
            if key is None:
                return self.last_opcode
            self.v[self.waiting_key] = key
            self.waiting_key = None

        opcode = (self.ram[self.pc] << 8) | self.ram[self.pc + 1]
        self.pc += 2
        self.last_opcode = opcode
        self._execute(opcode)
        self.steps += 1
        return opcode

    # ------------------------------------------------------------------
    # Instructions
    # ------------------------------------------------------------------

    def _execute(self, opcode: int) -> None:
        top = opcode & 0xF000

        if top == 0x0000:
            if opcode == 0x00E0:
                self._clear_display()
            elif opcode == 0x00EE:
                self._ret()
            # 0NNN (RCA 1802 machine-language call) is ignored
        elif top == 0x1000:
            self.pc = opcode & 0x0FFF
        elif top == 0x2000:
            self._call(opcode & 0x0FFF)
        elif top == 0x3000:
            x = (opcode >> 8) & 0x0F
            if self.v[x] == (opcode & 0x00FF):
                self.pc += 2
        elif top == 0x4000:
            x = (opcode >> 8) & 0x0F
            if self.v[x] != (opcode & 0x00FF):
                self.pc += 2
        elif top == 0x5000:
            x, y = (opcode >> 8) & 0x0F, (opcode >> 4) & 0x0F
            if self.v[x] == self.v[y]:
                self.pc += 2
        elif top == 0x6000:
            x = (opcode >> 8) & 0x0F
            self.v[x] = opcode & 0x00FF
        elif top == 0x7000:
            x = (opcode >> 8) & 0x0F
            self.v[x] = (self.v[x] + (opcode & 0x00FF)) & 0xFF
        elif top == 0x8000:
            self._alu(opcode)
        elif top == 0x9000:
            x, y = (opcode >> 8) & 0x0F, (opcode >> 4) & 0x0F
            if self.v[x] != self.v[y]:
                self.pc += 2
        elif top == 0xA000:
            self.i = opcode & 0x0FFF
        elif top == 0xB000:
            offset_reg = (opcode >> 8) & 0x0F if self.quirks["jump_offset_vx"] else 0
            self.pc = (opcode & 0x0FFF) + self.v[offset_reg]
        elif top == 0xC000:
            x = (opcode >> 8) & 0x0F
            self.v[x] = self._rng.randrange(256) & (opcode & 0x00FF)
        elif top == 0xD000:
            self._draw(opcode)
        elif top == 0xE000:
            x = (opcode >> 8) & 0x0F
            if (opcode & 0x00FF) == 0x9E:
                if self.keys[self.v[x] & 0x0F]:
                    self.pc += 2
            elif (opcode & 0x00FF) == 0xA1:
                if not self.keys[self.v[x] & 0x0F]:
                    self.pc += 2
        elif top == 0xF000:
            self._fx(opcode)
        else:  # pragma: no cover - defensive
            raise RuntimeError(f"Unknown opcode 0x{opcode:04X}")

    def _clear_display(self) -> None:
        for i in range(len(self.display)):
            self.display[i] = 0

    def _ret(self) -> None:
        if not self.stack:
            raise RuntimeError("Return from empty stack")
        self.pc = self.stack.pop()

    def _call(self, addr: int) -> None:
        if len(self.stack) >= STACK_DEPTH:
            raise RuntimeError("Stack overflow")
        self.stack.append(self.pc)
        self.pc = addr

    def _alu(self, opcode: int) -> None:
        x = (opcode >> 8) & 0x0F
        y = (opcode >> 4) & 0x0F
        sub = opcode & 0x000F
        vx, vy = self.v[x], self.v[y]

        if sub == 0x0:
            self.v[x] = vy
        elif sub == 0x1:
            self.v[x] = vx | vy
            if self.quirks["vf_reset_logic"]:
                self.v[0xF] = 0
        elif sub == 0x2:
            self.v[x] = vx & vy
            if self.quirks["vf_reset_logic"]:
                self.v[0xF] = 0
        elif sub == 0x3:
            self.v[x] = vx ^ vy
            if self.quirks["vf_reset_logic"]:
                self.v[0xF] = 0
        elif sub == 0x4:
            result = vx + vy
            self.v[0xF] = 1 if result > 0xFF else 0
            self.v[x] = result & 0xFF
        elif sub == 0x5:
            self.v[0xF] = 1 if vx >= vy else 0
            self.v[x] = (vx - vy) & 0xFF
        elif sub == 0x6:
            if self.quirks["shift_in_place"]:
                self.v[0xF] = vx & 0x01
                self.v[x] = (vx >> 1) & 0xFF
            else:
                self.v[0xF] = vy & 0x01
                self.v[x] = (vy >> 1) & 0xFF
        elif sub == 0x7:
            self.v[0xF] = 1 if vy >= vx else 0
            self.v[x] = (vy - vx) & 0xFF
        elif sub == 0xE:
            if self.quirks["shift_in_place"]:
                self.v[0xF] = (vx >> 7) & 0x01
                self.v[x] = (vx << 1) & 0xFF
            else:
                self.v[0xF] = (vy >> 7) & 0x01
                self.v[x] = (vy << 1) & 0xFF

    def _draw(self, opcode: int) -> None:
        """DXYN — draw an N-byte sprite at (VX, VY). XOR onto the display.

        Sets VF = 1 if any pixel is turned off by the XOR (collision).
        """
        x = (opcode >> 8) & 0x0F
        y = (opcode >> 4) & 0x0F
        height = opcode & 0x000F
        vx = self.v[x]
        vy = self.v[y]
        self.v[0xF] = 0

        for row in range(height):
            sprite_row = self.ram[self.i + row]
            for col in range(8):
                if not (sprite_row & (0x80 >> col)):
                    continue
                px = vx + col
                py = vy + row
                if self.quirks["clip_display"]:
                    if px >= DISPLAY_WIDTH or py >= DISPLAY_HEIGHT:
                        continue
                else:
                    px %= DISPLAY_WIDTH
                    py %= DISPLAY_HEIGHT
                idx = py * DISPLAY_WIDTH + px
                if self.display[idx]:
                    self.v[0xF] = 1          # collision -> pixel turned off
                self.display[idx] ^= 1

    def _fx(self, opcode: int) -> None:
        x = (opcode >> 8) & 0x0F
        sub = opcode & 0x00FF

        if sub == 0x07:
            self.v[x] = self.delay_timer
        elif sub == 0x0A:
            self.waiting_key = x   # step() freezes the PC until a key arrives
        elif sub == 0x15:
            self.delay_timer = self.v[x]
        elif sub == 0x18:
            self.sound_timer = self.v[x]
        elif sub == 0x1E:
            before = self.i
            self.i = (self.i + self.v[x]) & 0xFFFF
            if self.quirks["fx1e_vf_overflow"] and self.i < before:
                self.v[0xF] = 1
        elif sub == 0x29:
            self.i = FONT_START + (self.v[x] & 0x0F) * FONT_SIZE
        elif sub == 0x33:
            value = self.v[x]
            self.ram[self.i] = value // 100
            self.ram[self.i + 1] = (value // 10) % 10
            self.ram[self.i + 2] = value % 10
        elif sub == 0x55:
            for reg in range(x + 1):
                self.ram[self.i + reg] = self.v[reg]
            if self.quirks["memory_increment"]:
                self.i += x + 1
        elif sub == 0x65:
            for reg in range(x + 1):
                self.v[reg] = self.ram[self.i + reg]
            if self.quirks["memory_increment"]:
                self.i += x + 1

    # ------------------------------------------------------------------
    # Convenience / diagnostics
    # ------------------------------------------------------------------

    def screen(self) -> List[List[int]]:
        """Return the display as a 32x64 grid of 0/1 values."""
        return [
            list(self.display[row * DISPLAY_WIDTH:(row + 1) * DISPLAY_WIDTH])
            for row in range(DISPLAY_HEIGHT)
        ]

    def state_summary(self) -> str:
        regs = " ".join(f"V{i:X}={self.v[i]:02X}" for i in range(16))
        return (
            f"PC=0x{self.pc:04X} I=0x{self.i:04X} "
            f"delay={self.delay_timer} sound={self.sound_timer} "
            f"stack={len(self.stack)} | {regs}"
        )