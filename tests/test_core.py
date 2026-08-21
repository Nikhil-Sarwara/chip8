"""Tests for the CHIP-8 core. Run with: python -m pytest tests/ -v"""

import pytest

from chip8.emulator import (
    Chip8,
    RAM_SIZE,
    PROGRAM_START,
    FONT_START,
    DISPLAY_WIDTH,
    DISPLAY_HEIGHT,
    FONTSET,
    STACK_DEPTH,
)

SPRITE_AREA = 0x300  # RAM area used for sprite data in tests


def machine(program: bytes = b"", quirks: dict | None = None, seed: int | None = None):
    m = Chip8(quirks=quirks, seed=seed)
    if program:
        m.load_rom(program)
    return m


def run(m: Chip8, n: int) -> Chip8:
    for _ in range(n):
        m.step()
    return m


# ---------------------------------------------------------------------------
# Machine structure
# ---------------------------------------------------------------------------

def test_ram_is_4kb():
    assert RAM_SIZE == 4096
    assert len(machine().ram) == 4096


def test_16_registers_index_and_pc():
    m = machine()
    assert len(m.v) == 16
    assert all(r == 0 for r in m.v)
    assert m.i == 0
    assert m.pc == PROGRAM_START


def test_fontset_loaded_at_0x050():
    m = machine()
    assert bytes(m.ram[FONT_START:FONT_START + len(FONTSET)]) == FONTSET


def test_load_rom_places_data_and_sets_pc():
    m = machine()
    m.load_rom(b"\x12\x34\x56\x78")
    assert m.ram[PROGRAM_START:PROGRAM_START + 4] == b"\x12\x34\x56\x78"
    assert m.pc == PROGRAM_START


def test_load_rom_overflow_raises():
    m = machine()
    with pytest.raises(ValueError):
        m.load_rom(b"\x00" * (RAM_SIZE - PROGRAM_START + 1))


# ---------------------------------------------------------------------------
# Flow control
# ---------------------------------------------------------------------------

def test_jump_1nnn():
    m = run(machine(b"\x12\x34"), 1)
    assert m.pc == 0x234


def test_call_and_return():
    m = machine(b"\x23\x45\x00\x00")   # call 0x345
    m.step()
    assert m.pc == 0x345
    assert m.stack == [PROGRAM_START + 2]
    m.ram[0x345:0x347] = b"\x00\xEE"   # place a RET at the call target
    m.step()
    assert m.pc == PROGRAM_START + 2
    assert m.stack == []


def test_stack_overflow_raises():
    # 0x2200 calls 0x200 (itself), so the PC stays inside the program
    m = machine(b"\x22\x00" * (STACK_DEPTH + 1))
    with pytest.raises(RuntimeError):
        for _ in range(STACK_DEPTH + 1):
            m.step()


def test_return_from_empty_stack_raises():
    m = machine(b"\x00\xEE")
    with pytest.raises(RuntimeError):
        m.step()


def test_skip_if_vx_eq_nn():
    m = run(machine(b"\x60\x05\x30\x05\x70\x01"), 2)
    assert m.pc == PROGRAM_START + 6          # 0x70 0x01 was skipped
    m.step()                                   # executes the 0x00 0x00 tail
    assert m.v[0] == 5


def test_skip_if_vx_neq_nn():
    m = run(machine(b"\x60\x05\x40\x05\x70\x01"), 3)
    assert m.v[0] == 6                         # no skip -> add ran


def test_skip_if_vx_eq_vy():
    m = run(machine(b"\x60\x05\x61\x05\x50\x10\x70\x01"), 3)
    assert m.v[0] == 5                         # skip -> add did not run


def test_skip_if_vx_neq_vy():
    m = run(machine(b"\x60\x05\x61\x06\x90\x10\x70\x01"), 3)
    assert m.v[0] == 5


# ---------------------------------------------------------------------------
# Arithmetic / logic
# ---------------------------------------------------------------------------

def test_set_and_add_registers():
    m = machine()
    run(m, 0)
    m.load_rom(b"\x60\xFF")
    m.step()
    assert m.v[0] == 0xFF
    m.load_rom(b"\x70\x01")
    m.step()
    assert m.v[0] == 0x00                      # wraps at 8 bits


def test_copy_8xy0():
    m = run(machine(b"\x60\x2A\x61\x05\x80\x10"), 3)
    assert m.v[0] == 5


def test_or_and_xor_reset_vf():
    m = run(machine(b"\x60\x0F\x61\xF0\x80\x11"), 3)
    assert m.v[0] == 0xFF and m.v[0xF] == 0
    m = run(machine(b"\x60\xFF\x61\xF0\x80\x12"), 3)
    assert m.v[0] == 0xF0 and m.v[0xF] == 0
    m = run(machine(b"\x60\xFF\x61\x0F\x80\x13"), 3)
    assert m.v[0] == 0xF0 and m.v[0xF] == 0


def test_add_carry_flag():
    m = run(machine(b"\x60\xFF\x61\x02\x80\x14"), 3)
    assert m.v[0] == 0x01 and m.v[0xF] == 1


def test_sub_borrow_flag():
    m = run(machine(b"\x60\x05\x61\x02\x80\x15"), 3)
    assert m.v[0] == 0x03 and m.v[0xF] == 1


def test_subn_8xy7():
    m = run(machine(b"\x60\x02\x61\x05\x80\x17"), 3)
    assert m.v[0] == 0x03 and m.v[0xF] == 1


def test_shift_right_in_place_quirk():
    m = run(machine(b"\x60\x03\x80\x06"), 2)
    assert m.v[0] == 0x01 and m.v[0xF] == 1   # LSB -> VF
    assert m.v[1] == 0                         # VY untouched


def test_shift_right_from_vy_quirk():
    # 0x8016: X=0, Y=1 -> shift V1 into V0 when the quirk is off
    m = run(machine(b"\x60\x00\x61\x04\x80\x16", quirks={"shift_in_place": False}), 3)
    assert m.v[0] == 0x02 and m.v[0xF] == 0


def test_shift_left_carry():
    m = run(machine(b"\x60\x80\x80\x0E"), 2)
    assert m.v[0] == 0x00 and m.v[0xF] == 1   # MSB -> VF


# ---------------------------------------------------------------------------
# Memory / index / jumps
# ---------------------------------------------------------------------------

def test_set_index_annn():
    m = run(machine(b"\xA8\x88"), 1)
    assert m.i == 0x888


def test_jump_offset_v0():
    m = run(machine(b"\x60\x0A\xB2\x00"), 2)
    assert m.pc == 0x20A


def test_jump_offset_vx_quirk():
    # B2 00 targets register 2 when the VX quirk is enabled
    m = run(machine(b"\x62\x0B\xB2\x00", quirks={"jump_offset_vx": True}), 2)
    assert m.pc == 0x20B


def test_random_masked():
    m = run(machine(b"\xC0\x0F", seed=42), 1)
    assert 0 <= m.v[0] <= 0x0F


def test_fx1e_adds_index():
    m = run(machine(b"\x60\x10\xA0\x20\xF0\x1E"), 3)
    assert m.i == 0x30


def test_fx29_font_address():
    m = run(machine(b"\x60\x0B\xF0\x29"), 2)
    assert m.i == FONT_START + 0x0B * 5


def test_fx33_bcd():
    m = machine(b"\x60\xE7\xA3\x00\xF0\x33")   # 231 decimal
    run(m, 4)
    assert bytes(m.ram[SPRITE_AREA:SPRITE_AREA + 3]) == b"\x02\x03\x01"


def test_fx55_fx65_store_load():
    # store V0..V2 at I, clobber, load back (classic: I does not increment)
    prog = bytes.fromhex("6001 61A3 6201 A300 F255 60FF 61FF 62FF A300 F265")
    m = run(machine(prog), 10)
    assert m.v[0] == 0x01 and m.v[1] == 0xA3 and m.v[2] == 0x01
    assert m.i == SPRITE_AREA


def test_fx55_increments_i_quirk():
    prog = bytes.fromhex("6001 61A3 6201 A300 F255")
    m = run(machine(prog, quirks={"memory_increment": True}), 5)
    assert m.i == SPRITE_AREA + 3


# ---------------------------------------------------------------------------
# Display (XOR rendering)
# ---------------------------------------------------------------------------

def test_draw_sprite_xor_and_collision():
    m = machine(b"\x60\x00\x61\x00\xA3\x00\xD0\x11")
    m.ram[SPRITE_AREA] = 0xFF                  # 8-pixel wide sprite
    run(m, 4)
    assert m.display[0] == 1 and m.display[7] == 1
    assert m.display[8] == 0
    assert m.v[0xF] == 0
    m.load_rom(b"\xD0\x11")                    # redraw same sprite
    m.step()
    assert m.display[0] == 0                   # XOR -> off
    assert m.v[0xF] == 1                       # collision flagged


def test_draw_rows():
    m = machine(b"\x60\x00\x61\x00\xA3\x00\xD0\x12")
    m.ram[SPRITE_AREA:SPRITE_AREA + 2] = b"\xFF\xFF"
    run(m, 4)
    for col in range(8):
        assert m.display[col] == 1
        assert m.display[DISPLAY_WIDTH + col] == 1


def test_draw_wraps_and_sets_vf_on_edge():
    m = machine(b"\x60\x3F\x61\x00\xA3\x00\xD0\x11")
    m.ram[SPRITE_AREA] = 0xFF
    run(m, 4)
    assert m.display[63] == 1 and m.display[0] == 1   # column 63 wraps
    assert m.display[64] == 0                          # row 1 untouched
    m.load_rom(b"\xD0\x11")
    m.step()
    assert m.v[0xF] == 1 and m.display[63] == 0


def test_clear_display_00e0():
    m = machine(b"\x60\x00\x61\x00\xA3\x00\xD0\x11")
    m.ram[SPRITE_AREA] = 0xFF
    run(m, 4)
    assert sum(m.display) == 8
    m.load_rom(b"\x00\xE0")
    m.step()
    assert sum(m.display) == 0


# ---------------------------------------------------------------------------
# Keypad
# ---------------------------------------------------------------------------

def test_key_skip_pressed_ex9e():
    # key 5 pressed -> 0xE0 0x9E skips the add, V0 stays 5
    m = machine(b"\x60\x05\xE0\x9E\x70\x01")
    m.key_down(5)
    run(m, 2)
    assert m.pc == PROGRAM_START + 6
    assert m.v[0] == 5


def test_key_skip_not_pressed_exa1():
    # key 9 is NOT pressed -> 0xE0 0xA1 skips the add, V0 stays 9
    m = machine(b"\x60\x09\xE0\xA1\x70\x01")
    m.key_down(0x1)
    run(m, 2)
    assert m.pc == PROGRAM_START + 6
    assert m.v[0] == 9


def test_fx0a_waits_for_key():
    m = machine(b"\xF0\x0A\x60\x2A")
    m.step()
    assert m.waiting_key == 0
    frozen_pc = m.pc
    m.step()                                    # still waiting
    assert m.pc == frozen_pc
    assert m.v[0] == 0
    m.key_down(0x7)
    m.step()                                    # key consumed + next op runs
    assert m.v[0] == 0x2A
    assert m.waiting_key is None


# ---------------------------------------------------------------------------
# Timers (60 Hz)
# ---------------------------------------------------------------------------

def test_timers_tick_once_per_frame():
    m = machine()
    m.delay_timer = m.sound_timer = 60
    m.run_frame(1 / 60)
    assert m.delay_timer == 59 and m.sound_timer == 59


def test_timers_decrement_over_60_frames():
    m = machine()
    m.delay_timer = m.sound_timer = 60
    for _ in range(60):
        m.run_frame(1 / 60)
    assert m.delay_timer == 0 and m.sound_timer == 0


def test_timers_never_negative():
    m = machine()
    m.delay_timer = m.sound_timer = 1
    for _ in range(120):
        m.run_frame(1 / 60)
    assert m.delay_timer == 0 and m.sound_timer == 0


def test_sound_active_flag():
    m = run(machine(b"\x60\x0A\xF0\x18"), 2)
    assert m.sound_active
    for _ in range(10):
        m.run_frame(1 / 60)
    assert not m.sound_active


def test_fx07_reads_delay_into_register():
    m = machine(b"\x60\x14\xF0\x15")
    run(m, 2)
    m.load_rom(b"\xF1\x07")
    m.step()
    assert m.v[1] == 20


def test_run_frame_executes_hz_dt_instructions():
    m = machine(b"\x70\x01" * 10)              # ten 2-byte adds
    m.run_frame(1 / 60, cpu_hz=600)
    assert m.steps == 10
    assert m.v[0] == 10


def test_fractional_cycles_accumulate():
    m = machine(b"\x70\x01" * 40)
    m.run_frame(1 / 60, cpu_hz=500)              # 8.33 cycles -> 8 now, .33 left
    assert m.steps == 8
    m.run_frame(1 / 60, cpu_hz=500)              # 8.33 + 0.33 -> 8.66 -> 8 now
    assert m.steps == 16


# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------

def test_reset_keeps_rom():
    m = machine(b"\x60\x05")
    m.step()
    assert m.v[0] == 5
    m.reset()
    assert m.pc == PROGRAM_START
    assert m.v[0] == 0
    m.step()
    assert m.v[0] == 5