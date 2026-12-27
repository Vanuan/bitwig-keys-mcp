"""keys-mcp — Python FastMCP server for keys harmony, progressions, and MIDI patterns.

The harmony/MIDI generation is pure Python (``theory.py``). Bitwig track/preset
setup and clip writing are delegated to ``bitwig-core-mcp``: use its
``create_track``, ``list_presets``, ``insert_device``, ``list_devices``, and
``set_device_param`` tools for sound design, then write generated notes with
``notes_generate(write=true, ...)`` or core ``write_clip``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Literal

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    import bitwig_core_mcp  # noqa: F401
except ModuleNotFoundError:  # allow running from a sibling checkout
    sys.path.insert(0, str(HERE.parent / "bitwig-core-mcp" / "src"))

from mcp.server.fastmcp import FastMCP  # noqa: E402
from mcp.server.fastmcp.exceptions import ToolError  # noqa: E402

from bitwig_core_mcp import core as bitwig_core  # noqa: E402
from bitwig_core_mcp.bridge import BridgeError  # noqa: E402

import common  # noqa: E402
import theory  # noqa: E402

mcp = FastMCP(
    "keys-mcp",
    instructions=(
        "Keys, harmony, and composition MCP server: chord library, chord/progression "
        "suggestions, chord detection from notes, scale reference, chord-progression, "
        "comping and arpeggio note generation (swing/humanize/voice-leading), and note "
        "transforms. Generated notes can be written directly to a Bitwig Instrument "
        "clip with notes_generate(write=true, track_name/track_index, slot) or "
        "notes_transform(write=true, ...). Track creation, keys preset discovery "
        "(list_presets), native/device preset insertion (insert_device), Poly Grid/"
        "Polymer control, and transport live in bitwig-core-mcp. Pure theory tools are "
        "offline; write tools require the live DrumsMCP bridge."
    ),
    log_level="WARNING",
)


def _pretty(obj) -> str:
    return json.dumps(obj, indent=2, default=common.json_default)


def _error(message: str, code: str = "bad_request") -> ToolError:
    return ToolError(_pretty(bitwig_core.canonical_error(message, code)))


def _theory(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as e:
        raise _error(str(e), "bad_request")
    except BridgeError as e:
        raise _error(str(e), e.code or "internal_error")
    except Exception as e:  # noqa: BLE001
        raise _error(f"{type(e).__name__}: {e}", "internal_error")


def _write_clip(
    notes: list[dict],
    *,
    track_name: str | None,
    track_index: int | None,
    slot: int | None,
    overwrite: bool,
    mode: str,
    clip_name: str | None,
    length_beats: float | None,
    focus_launcher: bool,
) -> dict:
    if not track_name and track_index is None:
        raise ValueError("track_name or track_index is required when write=true")
    if slot is None:
        raise ValueError("slot is required when write=true")
    try:
        return bitwig_core.write_clip(
            slot=int(slot),
            notes=notes,
            track_name=track_name,
            track_index=track_index,
            overwrite=bool(overwrite),
            mode=mode,
            name=clip_name,
            length_beats=length_beats,
            focus_launcher=bool(focus_launcher),
        )
    except BridgeError as e:
        raise _error(str(e), e.code or "internal_error")


def _maybe_write(
    data: dict,
    notes: list[dict],
    *,
    write: bool,
    track_name: str | None,
    track_index: int | None,
    slot: int | None,
    overwrite: bool,
    mode: str,
    clip_name: str | None,
    length_beats: float | None,
    focus_launcher: bool,
) -> tuple[dict, str]:
    if not write:
        return data, "verified"
    try:
        wrote = _write_clip(
            notes,
            track_name=track_name,
            track_index=track_index,
            slot=slot,
            overwrite=overwrite,
            mode=mode,
            clip_name=clip_name,
            length_beats=length_beats,
            focus_launcher=focus_launcher,
        )
    except ToolError:
        raise
    except ValueError as e:
        raise _error(str(e), "bad_request")
    data = dict(data)
    data["clip"] = wrote.get("data")
    data["writeVerification"] = wrote.get("verification")
    return data, wrote.get("verification", "acknowledged")


def _resolve_bpm(bpm: float | None) -> float:
    if bpm is not None:
        if bpm <= 0:
            raise ValueError("bpm must be > 0")
        return float(bpm)
    return common.project_bpm()


@mcp.tool(
    title="Keys MCP status",
    description=(
        "Report keys-mcp work dir, bridge base/health, current project summary, and the "
        "available theory capabilities (chord qualities, styles, voicings). Read-only."
    ),
)
def keys_status() -> str:
    info: dict = {
        "workDir": str(common.WORK_DIR),
        "bridgeBase": common.BRIDGE_BASE,
        "chordQualityCount": len(theory.CHORD_QUALITIES),
        "styles": sorted(theory.STYLE_PROGRESSIONS),
        "voicings": list(theory.VOICINGS),
        "modules": ["theory"],
    }
    try:
        info["bridge"] = common.bridge_request("GET", "/v1/health", timeout=8)
    except Exception as e:  # noqa: BLE001
        info["bridge"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    project = common.project_snapshot()
    if project is not None:
        info["project"] = project
    return _pretty(info)


@mcp.tool(
    title="Spec capabilities",
    description=(
        "Advertise implemented keys-mcp extension capabilities: composition/harmony "
        "generation and deterministic verification. Track/device/transport capabilities "
        "remain in bitwig-core-mcp."
    ),
)
def capabilities() -> str:
    return _pretty(
        bitwig_core.capabilities_payload(
            server_name="keys-mcp",
            server_version="0.1.0",
            profiles=[],
            extensions=[
                "bitwig-mcp-ext-composition/v0",
                "bitwig-mcp-ext-verification/v0",
            ],
            capabilities=[],
            conformance="declared",
        )
    )


@mcp.tool(
    title="Chord library",
    description=(
        "List supported chord qualities with interval formulas, category, aliases, and "
        "optional rooted examples (e.g. root='C'). Query matches name/key/suffix/category "
        "and aliases; category filters triad/seventh/sixth/suspended/extension/ninth/"
        "eleventh/thirteenth/altered. Read-only."
    ),
)
def chord_library(
    query: str = "",
    root: str | None = None,
    category: str | None = None,
    limit: int = 100,
) -> str:
    try:
        data = _theory(
            theory.chord_library,
            query=query,
            root=root,
            category=category,
            limit=limit,
        )
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data))


@mcp.tool(
    title="Suggest chord progressions / voicings",
    description=(
        "Suggest progressions for a key/mode and style or mood (pop, ballad, rock, jazz, "
        "blues, minor, lofi, ambient, cinematic, doowop), or analyze/materialize an explicit "
        "progression such as 'I-V-vi-IV', ['ii7','V7','Imaj7'], or ['Cmaj7','Am7','Fmaj7','G7']. "
        "Returns roman numerals, chord symbols, voice-led voicings (close/open/shell/drop2) and "
        "note names. Read-only; feed the progression into notes_generate."
    ),
)
def chord_suggest(
    key: str = "C",
    mode: str | None = None,
    style: str | None = None,
    mood: str | None = None,
    progression: list[str] | str | None = None,
    limit: int = 5,
    root_octave: int = 4,
    voicing: str = "close",
    voice_leading: bool = True,
    beats_per_chord: float = 4.0,
) -> str:
    try:
        data = _theory(
            theory.suggest_progressions,
            key=key,
            mode=mode,
            style=style,
            mood=mood,
            progression=progression,
            limit=limit,
            root_octave=root_octave,
            voicing=voicing,
            voice_leading=voice_leading,
            beats_per_chord=beats_per_chord,
        )
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data))


@mcp.tool(
    title="Detect chords",
    description=(
        "Match pitches or note objects (pitch/startBeats/durationBeats) to the chord library. "
        "With notes and distinct startBeats, returns one chord per onset group; optional "
        "window_beats buckets notes into fixed beat windows. Reports chord name, root, "
        "quality, inversion/slash bass, confidence, and matched/missing/extra tones. Read-only."
    ),
)
def chord_detect(
    notes: list[dict] | list[int] | None = None,
    pitches: list[int] | None = None,
    window_beats: float | None = None,
) -> str:
    try:
        data = _theory(
            theory.detect_chords,
            notes=notes,
            pitches=pitches,
            window_beats=window_beats,
        )
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data))


@mcp.tool(
    title="Scale notes",
    description=(
        "Return the seven scale pitches/note names for a key and mode (major, minor, "
        "dorian, phrygian, lydian, mixolydian, locrian, harmonic_minor, melodic_minor) "
        "starting at octave (C4 = 60). Read-only."
    ),
)
def scale_notes(key: str = "C", mode: str | None = None, octave: int = 4) -> str:
    try:
        data = _theory(theory.scale_notes, key=key, mode=mode, octave=octave)
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data))


@mcp.tool(
    title="Generate chord progression / comping / arpeggio notes",
    description=(
        "Generate MIDI notes for a chord progression, comping pattern, or arpeggio. Input "
        "progression accepts roman numerals ('I-V-vi-IV', ['ii7','V7','Imaj7']) or chord "
        "symbols (['Cmaj7','Am7','Fmaj7','G7']); if omitted, uses style (default pop). "
        "Voicings: close/open/shell/drop2 with automatic voice leading; inversion forces a "
        "fixed inversion. Patterns: comping (block/stabs/offbeat/broken/alberti) or arpeggio "
        "(up/down/up_down/down_up/alberti). Supports repeats, beats_per_chord, step_beats, "
        "octaves, gate, strum_ms, swing_percent/swing_grid_beats, humanize_ms/velocity, seed, "
        "and bpm (defaults to live project tempo). With write=true and track_name/track_index "
        "+ slot, writes the notes to a Bitwig Instrument/Hybrid clip via bitwig-core-mcp "
        "write_clip and returns the clip readback."
    ),
)
def notes_generate(
    kind: Literal["chord_progression", "comping", "arpeggio"] = "chord_progression",
    key: str = "C",
    mode: str | None = None,
    progression: list[str] | str | None = None,
    style: str | None = None,
    beats_per_chord: float = 4.0,
    repeats: int = 1,
    root_octave: int = 4,
    voicing: str = "close",
    inversion: int | None = None,
    voice_leading: bool = True,
    pattern: str | None = None,
    step_beats: float = 0.25,
    octaves: int = 1,
    gate: float = 0.95,
    velocity: float = 0.8,
    strum_ms: float = 0.0,
    swing_percent: float | None = None,
    swing_grid_beats: float = 0.5,
    humanize_ms: float = 0.0,
    humanize_velocity: float = 0.0,
    seed: int | None = None,
    bpm: float | None = None,
    write: bool = False,
    track_name: str | None = None,
    track_index: int | None = None,
    slot: int | None = None,
    overwrite: bool = False,
    clip_mode: Literal["replace", "merge"] = "replace",
    clip_name: str | None = None,
    length_beats: float | None = None,
    focus_launcher: bool = True,
) -> str:
    try:
        bpm_value = _resolve_bpm(bpm)
        data = _theory(
            theory.generate_notes,
            kind=kind,
            key=key,
            mode=mode,
            progression=progression,
            style=style,
            beats_per_chord=beats_per_chord,
            repeats=repeats,
            root_octave=root_octave,
            voicing=voicing,
            inversion=inversion,
            voice_leading=voice_leading,
            pattern=pattern,
            step_beats=step_beats,
            octaves=octaves,
            gate=gate,
            velocity=velocity,
            strum_ms=strum_ms,
            swing_percent=swing_percent,
            swing_grid_beats=swing_grid_beats,
            humanize_ms=humanize_ms,
            humanize_velocity=humanize_velocity,
            seed=seed,
            bpm=bpm_value,
        )
        data["bpm"] = bpm_value
        data, verification = _maybe_write(
            data,
            data["notes"],
            write=write,
            track_name=track_name,
            track_index=track_index,
            slot=slot,
            overwrite=overwrite,
            mode=clip_mode,
            clip_name=clip_name,
            length_beats=length_beats if length_beats is not None else data["lengthBeats"],
            focus_launcher=focus_launcher,
        )
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data, verification=verification))


@mcp.tool(
    title="Transform notes",
    description=(
        "Transform a note list: transpose_semitones or transpose_interval (e.g. 'P5', 'm3'), "
        "invert around pivot_pitch (default average pitch), quantize_beats, swing_percent/"
        "swing_grid_beats, humanize_ms/velocity, velocity_scale/offset, duration_scale, and "
        "constrain_to_scale in a key/mode (snaps pitches to the nearest scale tone). Supports "
        "optional Bitwig write via track_name/track_index + slot. Notes accept pitch, "
        "startBeats, durationBeats, velocity (normalized or 1..127), plus optional channel/"
        "chance/muted."
    ),
)
def notes_transform(
    notes: list[dict] | list[int],
    transpose_semitones: int = 0,
    transpose_interval: str | int | None = None,
    invert: bool = False,
    pivot_pitch: int | None = None,
    quantize_beats: float | None = None,
    swing_percent: float | None = None,
    swing_grid_beats: float = 0.5,
    humanize_ms: float = 0.0,
    humanize_velocity: float = 0.0,
    velocity_scale: float = 1.0,
    velocity_offset: float = 0.0,
    duration_scale: float = 1.0,
    constrain_to_scale: bool = False,
    key: str = "C",
    mode: str | None = None,
    seed: int | None = None,
    bpm: float | None = None,
    write: bool = False,
    track_name: str | None = None,
    track_index: int | None = None,
    slot: int | None = None,
    overwrite: bool = False,
    clip_mode: Literal["replace", "merge"] = "replace",
    clip_name: str | None = None,
    length_beats: float | None = None,
    focus_launcher: bool = True,
) -> str:
    try:
        bpm_value = _resolve_bpm(bpm)
        data = _theory(
            theory.transform_notes,
            notes=notes,
            transpose_semitones=transpose_semitones,
            transpose_interval=transpose_interval,
            invert=invert,
            pivot_pitch=pivot_pitch,
            quantize_beats=quantize_beats,
            swing_percent=swing_percent,
            swing_grid_beats=swing_grid_beats,
            humanize_ms=humanize_ms,
            humanize_velocity=humanize_velocity,
            velocity_scale=velocity_scale,
            velocity_offset=velocity_offset,
            duration_scale=duration_scale,
            constrain_to_scale=constrain_to_scale,
            key=key,
            mode=mode,
            seed=seed,
            bpm=bpm_value,
        )
        data["bpm"] = bpm_value
        if length_beats is None and data["notes"]:
            length_beats = max(
                float(n["startBeats"]) + float(n["durationBeats"]) for n in data["notes"]
            )
        data, verification = _maybe_write(
            data,
            data["notes"],
            write=write,
            track_name=track_name,
            track_index=track_index,
            slot=slot,
            overwrite=overwrite,
            mode=clip_mode,
            clip_name=clip_name,
            length_beats=length_beats,
            focus_launcher=focus_launcher,
        )
    except ToolError:
        raise
    return _pretty(bitwig_core.canonical_ok(data, verification=verification))


if __name__ == "__main__":
    mcp.run(transport="stdio")
