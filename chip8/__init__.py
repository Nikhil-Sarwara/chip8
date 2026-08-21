"""chip8 — a complete CHIP-8 interpreter package.

Core: 4 KB RAM, 16 registers (V0-VF), index register, program counter,
16-entry stack, 64x32 XOR display, 16-key hex keypad, 60 Hz timers,
and the full CHIP-8 instruction set with configurable quirks.
"""

from .emulator import (
    Chip8,
    RAM_SIZE,
    PROGRAM_START,
    FONT_START,
    DISPLAY_WIDTH,
    DISPLAY_HEIGHT,
    STACK_DEPTH,
    DEFAULT_QUIRKS,
)

__all__ = [
    "Chip8",
    "RAM_SIZE",
    "PROGRAM_START",
    "FONT_START",
    "DISPLAY_WIDTH",
    "DISPLAY_HEIGHT",
    "STACK_DEPTH",
    "DEFAULT_QUIRKS",
]

__version__ = "1.0.0"