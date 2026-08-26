"""Chip8 Web — Flask application that serves the skeuomorphic CHIP-8 console.

Serves the static web UI and the ROM library from ./web. Designed to run
both locally (`python app.py`) and on Vercel as a serverless Python function.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from flask import Flask, abort, jsonify, send_from_directory

from chip8.emulator import RAM_SIZE, PROGRAM_START, DISPLAY_WIDTH, DISPLAY_HEIGHT
from chip8 import __version__

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
ROMS_DIR = WEB_DIR / "roms"

# Display names for the slugified classic ROM files (testsuite files
# keep their own names).
DISPLAY_NAMES = {
    "airplane.ch8": "Airplane",
    "breakout-1979.ch8": "Breakout (1979)",
    "brix-1990.ch8": "Brix (1990)",
    "chip8-picture.ch8": "Chip8 Picture",
    "clock-1981.ch8": "Clock (1981)",
    "delay-timer-test.ch8": "Delay Timer Test",
    "filter.ch8": "Filter",
    "ibm-logo.ch8": "IBM Logo",
    "keypad-test.ch8": "Keypad Test",
    "landing.ch8": "Landing",
    "maze.ch8": "Maze",
    "particle-demo.ch8": "Particle Demo (2008)",
    "pong-alt.ch8": "Pong (alt)",
    "random-number-test.ch8": "Random Number Test",
    "sierpinski.ch8": "Sierpinski (2010)",
    "space-flight.ch8": "Space Flight",
    "space-invaders.ch8": "Space Invaders",
    "stars.ch8": "Stars (2010)",
    "tank.ch8": "Tank",
    "tetris-1991.ch8": "Tetris (1991)",
    "trip8-demo.ch8": "Trip8 Demo (2008)",
    "zero-demo.ch8": "Zero Demo (2007)",
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = RAM_SIZE - PROGRAM_START  # ROMs must fit in RAM


@app.get("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/api/health")
def health():
    return jsonify(
        status="ok",
        name="chip8",
        version=__version__,
        spec={
            "ram": RAM_SIZE,
            "display": f"{DISPLAY_WIDTH}x{DISPLAY_HEIGHT}",
            "program_start": hex(PROGRAM_START),
            "timers_hz": 60,
        },
    )


@app.get("/api/roms")
def list_roms():
    roms = []
    if ROMS_DIR.is_dir():
        for path in sorted(ROMS_DIR.rglob("*.ch8")):
            roms.append(
                {
                    "name": DISPLAY_NAMES.get(path.name, path.stem),
                    "file": path.name,
                    "size": path.stat().st_size,
                }
            )
    return jsonify(roms)


@app.get("/api/rom/<path:filename>")
def get_rom(filename: str):
    """Serve a ROM binary with a strict name check (recursive lookup)."""
    safe = Path(filename).name
    for candidate in ROMS_DIR.rglob("*.ch8"):
        if candidate.name == safe:
            return send_from_directory(candidate.parent, safe,
                                       mimetype="application/octet-stream")
    abort(404)


@app.get("/<path:path>")
def static_files(path: str):
    """Everything else comes from the web/ directory (html, css, js, assets)."""
    return send_from_directory(WEB_DIR, path)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)