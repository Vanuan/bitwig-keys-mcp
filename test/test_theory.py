"""Offline tests for the keys-mcp music theory engine."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import theory  # noqa: E402

FAILURES: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"PASS {label}" + (f" :: {detail}" if detail else ""))
    else:
        FAILURES.append(label)
        print(f"FAIL {label} :: {detail}")


def expect_error(label: str, fn) -> None:
    try:
        fn()
    except ValueError as e:
        check(label, True, str(e))
    except Exception as e:  # noqa: BLE001
        check(label, False, f"wrong exception {type(e).__name__}: {e}")
    else:
        check(label, False, "expected ValueError")


def main() -> int:
    # Keys / scales / note spelling
    c = theory.parse_key("C")
    check("parse_key C major", c["key"] == "C" and c["mode"] == "major" and c["root_pc"] == 0)
    fsm = theory.parse_key("F#m")
    check("parse_key F#m minor", fsm["key"] == "F#" and fsm["root_pc"] == 6 and fsm["mode"] == "minor")
    cm = theory.parse_key("C minor")
    check("parse_key C minor", cm["mode"] == "minor" and cm["key"] == "C")
    dor = theory.parse_key("D dorian")
    check("parse_key D dorian", dor["root_pc"] == 2 and dor["mode"] == "dorian")
    fs_scale = theory.scale_notes("F#", "major")["notes"]
    check(
        "F# major spells E#",
        [n["name"] for n in fs_scale] == ["F#4", "G#4", "A#4", "B4", "C#4", "D#4", "E#4"],
        str([n["name"] for n in fs_scale]),
    )
    check("C4 = 60", theory.note_to_midi("C4") == 60 and theory.midi_to_note(60) == "C4")

    # Chord library
    lib = theory.chord_library(query="maj7", root="C")
    check(
        "chord_library query/root",
        lib["totalAvailable"] == len(theory.CHORD_QUALITIES)
        and any(q["key"] == "major_seventh" for q in lib["qualities"])
        and next(q for q in lib["qualities"] if q["key"] == "major_seventh")["examplePitches"]
        == [60, 64, 67, 71],
        str(lib)[:400],
    )
    seventh = theory.chord_library(category="seventh")
    check("chord_library category filter", len(seventh["qualities"]) >= 5 and all(q["category"] == "seventh" for q in seventh["qualities"]))

    # Chord symbols and roman numerals
    check("parse C", theory.parse_chord_symbol("C")["intervals"] == [0, 4, 7])
    check("parse Cm", theory.parse_chord_symbol("Cm")["quality"] == "minor")
    check("parse F#m7b5", theory.parse_chord_symbol("F#m7b5")["quality"] == "half_diminished_seventh")
    bb69 = theory.parse_chord_symbol("Bb6/9")
    check("parse Bb6/9 keeps 6/9 quality", bb69["quality"] == "six_nine" and bb69["root"] == "Bb" and bb69["bass_pc"] is None)
    slash = theory.parse_chord_symbol("C/E")
    check("parse slash chord C/E", slash["root_pc"] == 0 and slash["bass_pc"] == 4 and slash["symbol"] == "C/E")

    v7 = theory.parse_roman_numeral("V7", c)
    check("roman V7 in C -> G7", v7["root"] == "G" and v7["quality"] == "seventh" and v7["symbol"] == "G7")
    vii = theory.parse_roman_numeral("viio7", c)
    check("roman viio7 in C -> Bdim7", vii["root"] == "B" and vii["quality"] == "diminished_seventh")
    b7 = theory.parse_roman_numeral("bVII", c)
    check("roman bVII in C -> Bb", b7["root"] == "Bb" and b7["root_pc"] == 10)
    bridge = theory.parse_roman_numeral("IV", c)
    check("roman IV in C -> F", bridge["root"] == "F" and bridge["root_pc"] == 5)
    minor_three = theory.parse_roman_numeral("III", cm)
    check("roman III in C minor -> Eb spelling", minor_three["root"] == "Eb" and minor_three["root_pc"] == 3, str(minor_three))

    # Progression suggestions
    pop = theory.suggest_progressions(key="C", style="pop", limit=2)
    check(
        "pop progression I-V-vi-IV",
        pop["suggestions"] and pop["suggestions"][0]["roman"] == ["I", "V", "vi", "IV"]
        and pop["suggestions"][0]["chords"] == ["C", "G", "Am", "F"],
        str(pop["suggestions"][0]["chords"]) if pop["suggestions"] else str(pop),
    )
    jazz = theory.suggest_progressions(key="C", style="jazz", limit=1)
    check("jazz ii-V-I progression", jazz["suggestions"][0]["roman"][:3] == ["ii7", "V7", "Imaj7"] and jazz["suggestions"][0]["chords"][:3] == ["Dm7", "G7", "Cmaj7"])
    sad = theory.suggest_progressions(key="A", mode="minor", mood="sad", limit=1)
    check("mood sad selects minor style", sad["style"] == "minor" and bool(sad["suggestions"]))
    explicit = theory.suggest_progressions(key="C", progression="I-V-vi-IV", beats_per_chord=2.0)
    check(
        "explicit progression materializes voicings",
        explicit["lengthBeats"] == 8.0
        and len(explicit["chords"]) == 4
        and all(len(c["pitches"]) == 3 for c in explicit["chords"])
        and explicit["chords"][1]["symbol"] == "G",
        str(explicit)[:500],
    )
    voiced = theory.suggest_progressions(key="C", progression="I-V", voicing="drop2")
    check(
        "drop2 voicing and voice leading",
        len(voiced["chords"][0]["pitches"]) == 3
        and len(voiced["chords"][1]["pitches"]) == 3
        and max(abs(a - b) for a, b in zip(voiced["chords"][1]["pitches"], voiced["chords"][0]["pitches"])) <= 12,
        str(voiced["chords"]),
    )

    # Generation
    gen = theory.generate_notes(
        key="C", mode="major", progression="I-V-vi-IV", beats_per_chord=4.0,
        voicing="close", gate=0.95, bpm=94.0,
    )
    check(
        "generate block chord progression",
        gen["lengthBeats"] == 16.0
        and gen["noteCount"] == 12
        and abs(gen["notes"][0]["durationBeats"] - 3.8) < 1e-6
        and gen["chords"][0]["symbol"] == "C"
        and gen["chords"][2]["symbol"] == "Am",
        str(gen)[:500],
    )
    rep = theory.generate_notes(key="C", progression="I-V", repeats=2, beats_per_chord=2.0)
    check("repeats double length and notes", rep["lengthBeats"] == 8.0 and rep["noteCount"] == 12)

    arp = theory.generate_notes(
        kind="arpeggio", key="C", progression=["I", "vi", "IV", "V"],
        pattern="up", step_beats=0.5, beats_per_chord=4.0, gate=0.95, bpm=94.0,
    )
    check(
        "generate arpeggio",
        arp["noteCount"] == 32
        and arp["notes"][0]["pitch"] == 60
        and arp["notes"][1]["startBeats"] == 0.5
        and abs(arp["notes"][0]["durationBeats"] - 0.475) < 1e-6,
        str(arp["notes"][:4]),
    )
    swung = theory.generate_notes(
        kind="arpeggio", key="C", progression="I", pattern="up",
        step_beats=0.5, beats_per_chord=4.0, swing_percent=56.0, swing_grid_beats=0.5,
    )
    starts = [n["startBeats"] for n in swung["notes"]]
    check(
        "56% 8th swing places offbeats at 0.56",
        0.0 in starts and any(abs(s - 0.56) < 1e-6 for s in starts)
        and any(abs(s - 1.56) < 1e-6 for s in starts),
        str(starts),
    )
    stabs = theory.generate_notes(
        kind="comping", key="C", progression="I-V", pattern="stabs", beats_per_chord=4.0,
    )
    check("comping stabs", stabs["noteCount"] == 12, str(stabs["noteCount"]))
    alberti = theory.generate_notes(
        kind="comping", key="C", progression="I", pattern="alberti", step_beats=0.5,
        beats_per_chord=4.0,
    )
    check("comping alberti", alberti["noteCount"] == 8, str(alberti["noteCount"]))
    human = theory.generate_notes(
        key="C", progression="I", humanize_ms=10.0, humanize_velocity=0.05, seed=7, bpm=120.0,
    )
    human2 = theory.generate_notes(
        key="C", progression="I", humanize_ms=10.0, humanize_velocity=0.05, seed=7, bpm=120.0,
    )
    check("humanize deterministic with seed", human["notes"] == human2["notes"])

    expect_error("invalid mode raises", lambda: theory.generate_notes(mode="nonsense"))
    expect_error("invalid kind raises", lambda: theory.generate_notes(kind="bassline"))
    expect_error("invalid style raises", lambda: theory.suggest_progressions(style="nope"))
    expect_error("invalid voicing raises", lambda: theory.generate_notes(voicing="nope"))

    # Detection
    det = theory.detect_chords(pitches=[60, 64, 67, 71])["chords"][0]
    check("detect Cmaj7", det["name"] == "Cmaj7" and det["confidence"] == 1.0, str(det))
    inv = theory.detect_chords(pitches=[64, 67, 72])["chords"][0]
    check("detect C/E slash inversion", inv["name"] == "C/E" and inv["bass"] == "E", str(inv))
    grouped = theory.detect_chords(
        notes=[
            {"pitch": 60, "startBeats": 0.0, "durationBeats": 1.0},
            {"pitch": 64, "startBeats": 0.0, "durationBeats": 1.0},
            {"pitch": 67, "startBeats": 0.0, "durationBeats": 1.0},
            {"pitch": 57, "startBeats": 2.0, "durationBeats": 1.0},
            {"pitch": 60, "startBeats": 2.0, "durationBeats": 1.0},
            {"pitch": 64, "startBeats": 2.0, "durationBeats": 1.0},
        ]
    )
    check(
        "detect chord per onset group",
        [c["name"] for c in grouped["chords"]] == ["C", "Am"],
        str([c["name"] for c in grouped["chords"]]),
    )

    # Transforms
    base = [
        {"pitch": 60, "startBeats": 0.13, "durationBeats": 1.0, "velocity": 0.8},
        {"pitch": 64, "startBeats": 1.0, "durationBeats": 1.0, "velocity": 80},
    ]
    tr = theory.transform_notes(base, transpose_semitones=2, quantize_beats=0.25, duration_scale=0.5)
    check(
        "transform transpose + quantize + duration",
        [n["pitch"] for n in tr["notes"]] == [62, 66]
        and tr["notes"][0]["startBeats"] == 0.25,
        str(tr["notes"]),
    )
    check("velocity normalized", abs(tr["notes"][1]["velocity"] - 80 / 127.0) < 1e-6)
    check("duration scaled", all(abs(n["durationBeats"] - 0.5) < 1e-6 for n in tr["notes"]))
    inv = theory.transform_notes(
        [{"pitch": 60, "startBeats": 0.0, "durationBeats": 1.0, "velocity": 0.8}],
        transpose_interval="P5",
    )
    check("transpose P5", inv["notes"][0]["pitch"] == 67, str(inv["notes"]))
    inv2 = theory.transform_notes(
        [{"pitch": 60, "startBeats": 0.0, "durationBeats": 1.0, "velocity": 0.8}],
        invert=True, pivot_pitch=60,
    )
    check("invert around pivot", inv2["notes"][0]["pitch"] == 60)
    constrained = theory.transform_notes(
        [{"pitch": 61, "startBeats": 0.0, "durationBeats": 1.0, "velocity": 0.8}],
        constrain_to_scale=True, key="C", mode="major",
    )
    check("constrain_to_scale snaps C# to scale tone", constrained["notes"][0]["pitch"] == 60, str(constrained["notes"]))
    expect_error("empty notes rejected", lambda: theory.transform_notes([]))
    expect_error("unknown interval rejected", lambda: theory.transform_notes(base, transpose_interval="wat"))

    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) failed: {', '.join(FAILURES)}")
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
