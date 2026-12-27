"""Offline checks for keys-mcp server tool handlers and Bitwig write delegation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CORE_SRC = ROOT.parent / "bitwig-core-mcp" / "src"
for p in (ROOT, CORE_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import server  # noqa: E402
from bitwig_core_mcp import core as bitwig_core  # noqa: E402
from mcp.server.fastmcp.exceptions import ToolError  # noqa: E402

FAILURES: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"PASS {label}" + (f" :: {detail}" if detail else ""))
    else:
        FAILURES.append(label)
        print(f"FAIL {label} :: {detail}")


def call_json(fn, *args, **kwargs) -> tuple[dict, str]:
    try:
        text = fn(*args, **kwargs)
        return json.loads(text), text
    except ToolError as e:
        return {"tool_error": str(e)}, str(e)


def main() -> int:
    cap, cap_text = call_json(server.capabilities)
    check(
        "capabilities advertises composition",
        cap.get("ok") is True
        and "bitwig-mcp-ext-composition/v0" in cap.get("data", {}).get("extensions", []),
        cap_text[:400],
    )

    lib, lib_text = call_json(server.chord_library, query="m7", root="C")
    check(
        "chord_library tool returns canonical envelope",
        lib.get("ok") is True
        and lib.get("data", {}).get("count", 0) >= 1
        and any(q["key"] == "minor_seventh" for q in lib["data"]["qualities"]),
        lib_text[:500],
    )

    sug, sug_text = call_json(server.chord_suggest, key="C", style="pop", limit=1)
    check(
        "chord_suggest tool returns pop progression",
        sug.get("ok") is True
        and sug["data"]["suggestions"][0]["chords"] == ["C", "G", "Am", "F"],
        sug_text[:500],
    )

    det, det_text = call_json(server.chord_detect, pitches=[60, 64, 67, 71])
    check("chord_detect tool", det.get("ok") is True and det["data"]["chords"][0]["name"] == "Cmaj7", det_text[:400])

    scale, scale_text = call_json(server.scale_notes, key="A", mode="minor")
    check("scale_notes tool", scale.get("ok") is True and scale["data"]["notes"][0]["name"] == "A4", scale_text[:400])

    gen, gen_text = call_json(
        server.notes_generate,
        key="C",
        progression="I-V-vi-IV",
        beats_per_chord=4.0,
        bpm=94.0,
    )
    check(
        "notes_generate pure theory",
        gen.get("ok") is True
        and gen["data"]["lengthBeats"] == 16.0
        and gen["data"]["noteCount"] == 12
        and "clip" not in gen["data"],
        gen_text[:600],
    )

    # Fake Bitwig write path (no live bridge needed).
    captured: list[dict] = []
    original = server.bitwig_core.write_clip

    def fake_write_clip(**kwargs):
        captured.append(kwargs)
        notes = kwargs["notes"]
        return bitwig_core.canonical_ok(
            {
                "track": {"index": 0, "name": kwargs.get("track_name") or "Rhodes"},
                "slot": kwargs["slot"],
                "mode": kwargs["mode"],
                "noteCount": len(notes),
                "clip": {
                    "name": kwargs.get("name") or "Keys Progression",
                    "loopLengthBeats": kwargs.get("length_beats") or 16.0,
                    "loopStartBeats": 0.0,
                },
            },
            verification="verified",
        )

    server.bitwig_core.write_clip = fake_write_clip  # type: ignore[assignment]
    try:
        written, written_text = call_json(
            server.notes_generate,
            key="C",
            progression="I-V-vi-IV",
            voicing="drop2",
            beats_per_chord=4.0,
            bpm=94.0,
            write=True,
            track_name="Rhodes",
            slot=0,
            clip_name="Keys Progression",
        )
        check(
            "notes_generate write delegates to core.write_clip",
            written.get("ok") is True
            and written.get("verification") == "verified"
            and len(captured) == 1
            and captured[0]["slot"] == 0
            and captured[0]["track_name"] == "Rhodes"
            and captured[0]["name"] == "Keys Progression"
            and captured[0]["length_beats"] == 16.0
            and len(captured[0]["notes"]) == 12
            and written["data"]["clip"]["noteCount"] == 12
            and written["data"]["writeVerification"] == "verified",
            written_text[:900],
        )

        tr, tr_text = call_json(
            server.notes_transform,
            notes=written["data"]["notes"][:3],
            transpose_semitones=2,
            write=True,
            track_index=2,
            slot=1,
            clip_mode="merge",
        )
        check(
            "notes_transform write delegates with merge",
            tr.get("ok") is True
            and len(captured) == 2
            and captured[1]["track_index"] == 2
            and captured[1]["slot"] == 1
            and captured[1]["mode"] == "merge"
            and tr["data"]["movedPitchCount"] == 3,
            tr_text[:700],
        )

        missing_slot, missing_text = call_json(
            server.notes_generate,
            key="C",
            progression="I",
            write=True,
            track_name="Rhodes",
        )
        check(
            "write without slot fails bad_request",
            "tool_error" in missing_slot
            and '"error": "bad_request"' in missing_text
            and "slot is required" in missing_text,
            missing_text[:500],
        )
        error_prop, error_text = call_json(server.chord_library, limit=0)
        check(
            "validation error returns canonical bad_request",
            "tool_error" in error_prop and '"error": "bad_request"' in error_text,
            error_text[:400],
        )
    finally:
        server.bitwig_core.write_clip = original  # type: ignore[assignment]

    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) failed: {', '.join(FAILURES)}")
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
