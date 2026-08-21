"""chip8.cli — run a CHIP-8 ROM headlessly from the terminal.

Examples:
    python -m chip8.cli roms/ibm.ch8
    python -m chip8.cli roms/ibm.ch8 --cycles 20000
    python -m chip8.cli roms/ibm.ch8 --frames 120 --ascii 30
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .emulator import Chip8, DISPLAY_WIDTH, DISPLAY_HEIGHT


def ascii_frame(machine: Chip8) -> str:
    """Render the 64x32 display as an ASCII art frame."""
    lines = ["+" + "-" * DISPLAY_WIDTH + "+"]
    for row in machine.screen():
        lines.append("|" + "".join("#" if px else " " for px in row) + "|")
    lines.append("+" + "-" * DISPLAY_WIDTH + "+")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="CHIP-8 emulator CLI")
    parser.add_argument("rom", type=Path, help="path to a .ch8 ROM file")
    parser.add_argument("--cycles", type=int, default=None,
                        help="total instructions to execute (default: 700 * frames)")
    parser.add_argument("--frames", type=int, default=600,
                        help="simulated 60 Hz frames to run")
    parser.add_argument("--hz", type=float, default=700.0,
                        help="CPU clock speed in cycles/second (default 700)")
    parser.add_argument("--ascii", type=int, default=0,
                        help="print an ASCII frame every N frames (0 = off)")
    parser.add_argument("--seed", type=int, default=None, help="RNG seed")
    parser.add_argument("--full", action="store_true",
                        help="execute cycles without frame pacing (faster)")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"error: ROM not found: {args.rom}", file=sys.stderr)
        return 1

    data = args.rom.read_bytes()
    machine = Chip8(seed=args.seed)
    try:
        machine.load_rom(data)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Loaded {args.rom.name}: {len(data)} bytes at 0x200")
    print(f"CPU: {args.hz:g} Hz | frames: {args.frames} | seed: {machine._rng}")
    start = time.perf_counter()

    if args.full:
        machine.pc = 0x200
        for _ in range(args.cycles or args.frames * int(args.hz // 60)):
            machine.step()
    else:
        cycles_per_frame = args.hz / 60.0
        for frame in range(args.frames):
            machine.run_frame(1.0 / 60.0, cpu_hz=args.hz)
            if args.ascii and frame % args.ascii == 0:
                print(f"--- frame {frame} ---")
                print(ascii_frame(machine))
                print(machine.state_summary())

    elapsed = time.perf_counter() - start
    print(f"\nExecuted {machine.steps} instructions in {elapsed:.2f}s "
          f"({machine.steps / elapsed:,.0f} instr/s)")
    print(machine.state_summary())
    print(f"Display pixels lit: {sum(1 for b in machine.display if b)} / "
          f"{DISPLAY_WIDTH * DISPLAY_HEIGHT}")
    if machine.sound_active:
        print("Sound timer active (beep)")
    return 0


if __name__ == "__main__":
    sys.exit(main())