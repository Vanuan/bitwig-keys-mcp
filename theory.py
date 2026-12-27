"""Music-theory engine for keys-mcp (pure Python, no Bitwig dependency).

Provides note/pitch helpers, major/minor/modal scales, a chord library, roman
numeral parsing, voicings and voice leading, progression/style suggestions,
chord detection, and note generation/transformation.
"""

from __future__ import annotations

import math
import random
import re
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Notes / pitch classes
# ---------------------------------------------------------------------------

NOTE_PC = {
    "C": 0,
    "D": 2,
    "E": 4,
    "F": 5,
    "G": 7,
    "A": 9,
    "B": 11,
}
LETTER_ORDER = ["C", "D", "E", "F", "G", "A", "B"]
SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]


def normalize_accidentals(text: str) -> str:
    return (text or "").replace("♯", "#").replace("♭", "b")


def parse_pitch_class(name: str) -> int:
    raw = normalize_accidentals(str(name).strip())
    m = re.match(r"^([A-Ga-g])([#b]?)$", raw)
    if not m:
        raise ValueError(f"Invalid note name: {name!r}")
    letter = m.group(1).upper()
    acc = m.group(2)
    return (NOTE_PC[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12


def pc_name(pc: int, prefer_flats: bool = False) -> str:
    return (FLAT_NAMES if prefer_flats else SHARP_NAMES)[int(pc) % 12]


def note_to_midi(name: str, octave: int = 4) -> int:
    """Convert a note name (optionally with octave suffix) to MIDI. C4 = 60."""
    raw = normalize_accidentals(str(name).strip())
    m = re.match(r"^([A-Ga-g])([#b]?)(-?\d+)?$", raw)
    if not m:
        raise ValueError(f"Invalid note: {name!r}")
    if m.group(3) is not None:
        octave = int(m.group(3))
    letter = m.group(1).upper()
    acc = m.group(2)
    pc = (NOTE_PC[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12
    return (int(octave) + 1) * 12 + pc


def midi_to_note(midi: int, prefer_flats: bool = False) -> str:
    m = int(midi)
    return f"{pc_name(m % 12, prefer_flats)}{m // 12 - 1}"


# ---------------------------------------------------------------------------
# Keys / modes / scales
# ---------------------------------------------------------------------------

SCALES: dict[str, list[int]] = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "ionian": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "natural_minor": [0, 2, 3, 5, 7, 8, 10],
    "aeolian": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "locrian": [0, 1, 3, 5, 6, 8, 10],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
    "melodic_minor": [0, 2, 3, 5, 7, 9, 11],
}

MODE_ALIASES = {
    "maj": "major",
    "major": "major",
    "ionian": "major",
    "min": "minor",
    "minor": "minor",
    "moll": "minor",
    "aeolian": "aeolian",
    "naturalminor": "minor",
    "natural minor": "minor",
    "natminor": "minor",
    "dorian": "dorian",
    "phrygian": "phrygian",
    "lydian": "lydian",
    "mixolydian": "mixolydian",
    "locrian": "locrian",
    "harmonicminor": "harmonic_minor",
    "harmonic minor": "harmonic_minor",
    "melodicminor": "melodic_minor",
    "melodic minor": "melodic_minor",
}


def normalize_mode(mode: str | None) -> str:
    if mode is None or not str(mode).strip():
        return "major"
    key = re.sub(r"[\s_-]+", "", str(mode).strip().lower())
    alias = MODE_ALIASES.get(str(mode).strip().lower(), MODE_ALIASES.get(key))
    if alias is None:
        alias = MODE_ALIASES.get(key)
    if alias is None or alias not in SCALES:
        raise ValueError(
            f"Unknown mode {mode!r}. Supported: {', '.join(sorted(set(SCALES)))}"
        )
    return alias


def parse_key(key: str = "C", mode: str | None = None) -> dict:
    """Parse ``C``, ``C major``, ``F#m``, ``Bb minor``, ``D dorian`` etc."""
    raw = normalize_accidentals(str(key).strip())
    m = re.match(r"^([A-Ga-g])([#b]?)(.*)$", raw)
    if not m:
        raise ValueError(f"Invalid key: {key!r}")
    letter = m.group(1).upper()
    acc = m.group(2)
    rest = m.group(3).strip()
    root_pc = (NOTE_PC[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12
    root_name = f"{letter}{acc}"

    mode_value: str | None = mode
    if mode_value is None:
        if rest:
            rl = rest.lower()
            if rl in ("m", "min", "minor"):
                mode_value = "minor"
            elif rl in ("maj", "major", "ionian"):
                mode_value = "major"
            else:
                mode_value = rest
        else:
            mode_value = "major"
    canonical_mode = normalize_mode(mode_value)
    return {
        "key": root_name,
        "root_pc": root_pc,
        "root_letter_idx": LETTER_ORDER.index(letter),
        "root_acc": acc,
        "prefer_flats": acc == "b",
        "mode": canonical_mode,
        "scale": list(SCALES[canonical_mode]),
    }


def _diatonic_spelling(
    key_info: dict, degree: int, accidental: int = 0
) -> tuple[int, str]:
    """Spell a scale degree (1-based, signed accidental) in the key."""
    scale = key_info["scale"]
    idx = (int(degree) - 1) % len(scale)
    pc = (key_info["root_pc"] + scale[idx] + accidental) % 12
    letter_idx = (key_info["root_letter_idx"] + idx + accidental * 4) % 7
    # For the common +/-1 accidental just pick the adjacent letter when chromatic.
    if accidental == 0:
        letter_idx = (key_info["root_letter_idx"] + idx) % 7
    letter = LETTER_ORDER[letter_idx]
    natural = NOTE_PC[letter]
    diff = (pc - natural) % 12
    if diff == 0:
        acc = ""
    elif diff == 1:
        acc = "#"
    elif diff == 11:
        acc = "b"
    elif diff == 2:
        acc = "##"
    elif diff == 10:
        acc = "bb"
    else:
        # Fallback to a canonical spelling.
        use_flats = key_info.get("prefer_flats") or accidental < 0
        return pc, pc_name(pc, use_flats)
    return pc, f"{letter}{acc}"


def scale_notes(key: str = "C", mode: str | None = None, octave: int = 4) -> dict:
    info = parse_key(key, mode)
    notes = []
    for i in range(len(info["scale"])):
        pc, name = _diatonic_spelling(info, i + 1)
        midi = (int(octave) + 1) * 12 + pc
        notes.append({"degree": i + 1, "name": f"{name}{octave}", "pitch": midi, "pitchClass": pc})
    return {
        "key": info["key"],
        "mode": info["mode"],
        "scale": info["scale"],
        "notes": notes,
        "midiNotes": [n["pitch"] for n in notes],
    }


# ---------------------------------------------------------------------------
# Chord library
# ---------------------------------------------------------------------------

CHORD_QUALITIES: list[dict[str, Any]] = [
    {"key": "major", "name": "Major", "suffix": "", "category": "triad", "intervals": [0, 4, 7], "aliases": ["maj", "M"]},
    {"key": "minor", "name": "Minor", "suffix": "m", "category": "triad", "intervals": [0, 3, 7], "aliases": ["min", "-"]},
    {"key": "diminished", "name": "Diminished", "suffix": "dim", "category": "triad", "intervals": [0, 3, 6], "aliases": ["o"]},
    {"key": "augmented", "name": "Augmented", "suffix": "aug", "category": "triad", "intervals": [0, 4, 8], "aliases": ["+"]},
    {"key": "sus2", "name": "Sus2", "suffix": "sus2", "category": "suspended", "intervals": [0, 2, 7], "aliases": []},
    {"key": "sus4", "name": "Sus4", "suffix": "sus4", "category": "suspended", "intervals": [0, 5, 7], "aliases": []},
    {"key": "power", "name": "Power (5)", "suffix": "5", "category": "triad", "intervals": [0, 7], "aliases": []},
    {"key": "seventh", "name": "Dominant 7th", "suffix": "7", "category": "seventh", "intervals": [0, 4, 7, 10], "aliases": ["dom7"]},
    {"key": "major_seventh", "name": "Major 7th", "suffix": "maj7", "category": "seventh", "intervals": [0, 4, 7, 11], "aliases": ["M7", "Δ7"]},
    {"key": "minor_seventh", "name": "Minor 7th", "suffix": "m7", "category": "seventh", "intervals": [0, 3, 7, 10], "aliases": ["min7"]},
    {"key": "half_diminished_seventh", "name": "Half-diminished 7th", "suffix": "m7b5", "category": "seventh", "intervals": [0, 3, 6, 10], "aliases": ["ø", "ø7"]},
    {"key": "diminished_seventh", "name": "Diminished 7th", "suffix": "dim7", "category": "seventh", "intervals": [0, 3, 6, 9], "aliases": ["o7"]},
    {"key": "minor_major_seventh", "name": "Minor-major 7th", "suffix": "mmaj7", "category": "seventh", "intervals": [0, 3, 7, 11], "aliases": ["mMaj7", "m(maj7)"]},
    {"key": "sixth", "name": "Major 6th", "suffix": "6", "category": "sixth", "intervals": [0, 4, 7, 9], "aliases": []},
    {"key": "minor_sixth", "name": "Minor 6th", "suffix": "m6", "category": "sixth", "intervals": [0, 3, 7, 9], "aliases": ["min6"]},
    {"key": "six_nine", "name": "Six-nine", "suffix": "6/9", "category": "sixth", "intervals": [0, 4, 7, 9, 14], "aliases": ["69"]},
    {"key": "add9", "name": "Add9", "suffix": "add9", "category": "extension", "intervals": [0, 4, 7, 14], "aliases": ["add2"]},
    {"key": "minor_add9", "name": "Minor add9", "suffix": "madd9", "category": "extension", "intervals": [0, 3, 7, 14], "aliases": ["madd2"]},
    {"key": "ninth", "name": "Dominant 9th", "suffix": "9", "category": "ninth", "intervals": [0, 4, 7, 10, 14], "aliases": ["dom9"]},
    {"key": "major_ninth", "name": "Major 9th", "suffix": "maj9", "category": "ninth", "intervals": [0, 4, 7, 11, 14], "aliases": ["M9"]},
    {"key": "minor_ninth", "name": "Minor 9th", "suffix": "m9", "category": "ninth", "intervals": [0, 3, 7, 10, 14], "aliases": ["min9"]},
    {"key": "eleventh", "name": "Dominant 11th", "suffix": "11", "category": "eleventh", "intervals": [0, 7, 10, 14, 17], "aliases": ["dom11"]},
    {"key": "minor_eleventh", "name": "Minor 11th", "suffix": "m11", "category": "eleventh", "intervals": [0, 3, 7, 10, 14, 17], "aliases": ["min11"]},
    {"key": "thirteenth", "name": "Dominant 13th", "suffix": "13", "category": "thirteenth", "intervals": [0, 4, 7, 10, 14, 21], "aliases": ["dom13"]},
    {"key": "major_thirteenth", "name": "Major 13th", "suffix": "maj13", "category": "thirteenth", "intervals": [0, 4, 7, 11, 14, 21], "aliases": ["M13"]},
    {"key": "minor_thirteenth", "name": "Minor 13th", "suffix": "m13", "category": "thirteenth", "intervals": [0, 3, 7, 10, 14, 21], "aliases": ["min13"]},
    {"key": "seven_sus4", "name": "7sus4", "suffix": "7sus4", "category": "suspended", "intervals": [0, 5, 7, 10], "aliases": []},
    {"key": "nine_sus4", "name": "9sus4", "suffix": "9sus4", "category": "suspended", "intervals": [0, 5, 7, 10, 14], "aliases": []},
    {"key": "seven_flat9", "name": "Dominant 7b9", "suffix": "7b9", "category": "altered", "intervals": [0, 4, 7, 10, 13], "aliases": []},
    {"key": "seven_sharp9", "name": "Dominant 7#9", "suffix": "7#9", "category": "altered", "intervals": [0, 4, 7, 10, 15], "aliases": []},
    {"key": "major_seventh_sharp11", "name": "Major 7#11", "suffix": "maj7#11", "category": "altered", "intervals": [0, 4, 7, 11, 18], "aliases": ["M7#11"]},
]

QUALITY_BY_KEY = {q["key"]: q for q in CHORD_QUALITIES}

_SUFFIX_TABLE: dict[str, str] = {}
for _q in CHORD_QUALITIES:
    for _alias in (_q["suffix"], *_q.get("aliases", [])):
        _SUFFIX_TABLE.setdefault(_alias, _q["key"])
# Also accept common case variants without losing M/m semantics.
for _alias, _key in list(_SUFFIX_TABLE.items()):
    if _alias and _alias.isalpha():
        _SUFFIX_TABLE.setdefault(_alias.lower(), _key)


def suffix_to_quality(suffix: str) -> str:
    raw = normalize_accidentals(str(suffix or "").strip())
    if raw == "":
        return "major"
    if raw in _SUFFIX_TABLE:
        return _SUFFIX_TABLE[raw]
    compact = raw.replace(" ", "").replace("(", "").replace(")", "")
    if compact in _SUFFIX_TABLE:
        return _SUFFIX_TABLE[compact]
    for alias, key in _SUFFIX_TABLE.items():
        if alias and compact.lower() == alias.lower():
            # Preserve case-sensitive M (major) vs m (minor) where possible.
            if alias in ("M", "m"):
                return _SUFFIX_TABLE[alias]
            return key
    raise ValueError(
        f"Unknown chord quality suffix {suffix!r}. Use chord_library() to list supported qualities."
    )


def parse_chord_symbol(symbol: str) -> dict:
    raw = normalize_accidentals(str(symbol).strip())
    if not raw:
        raise ValueError("Chord symbol is required.")
    m = re.match(r"^([A-Ga-g])([#b]?)(.*)$", raw)
    if not m:
        raise ValueError(f"Invalid chord symbol: {symbol!r}")
    letter = m.group(1).upper()
    acc = m.group(2)
    suffix = m.group(3).strip()
    root_pc = (NOTE_PC[letter] + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12
    root_name = f"{letter}{acc}"
    prefer_flats = acc == "b"

    bass_pc: int | None = None
    bass_name: str | None = None
    # Slash bass, without splitting the 6/9 chord-quality suffix.
    if suffix and "/" in suffix and suffix not in _SUFFIX_TABLE:
        left, right = suffix.rsplit("/", 1)
        if re.match(r"^[A-Ga-g][#b]?$", normalize_accidentals(right.strip())):
            suffix = left.strip()
            bass_pc = parse_pitch_class(right.strip())
            bass_name = normalize_accidentals(right.strip())
            if bass_name:
                bass_name = bass_name[0].upper() + bass_name[1:]
            prefer_flats = prefer_flats or "b" in bass_name
        elif suffix.startswith("/"):
            suffix = ""
            bass_pc = parse_pitch_class(right.strip())
            bass_name = normalize_accidentals(right.strip())
    quality_key = suffix_to_quality(suffix)
    quality = QUALITY_BY_KEY[quality_key]
    display_suffix = quality["suffix"] if not suffix else suffix
    # Normalize obvious aliases to canonical suffix for clean output.
    if suffix in _SUFFIX_TABLE and suffix:
        display_suffix = quality["suffix"]
    return {
        "symbol": f"{root_name}{display_suffix}" + (f"/{bass_name}" if bass_name and "/" not in display_suffix else ""),
        "root": root_name,
        "root_pc": root_pc,
        "prefer_flats": prefer_flats,
        "quality": quality_key,
        "quality_name": quality["name"],
        "category": quality["category"],
        "intervals": list(quality["intervals"]),
        "suffix": display_suffix,
        "bass_pc": bass_pc,
        "bass_name": bass_name,
    }


ROMAN_DEGREES = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}


def _roman_quality(suffix: str, uppercase: bool) -> str:
    s = normalize_accidentals((suffix or "").strip())
    if not s:
        return "major" if uppercase else "minor"
    direct = suffix_to_quality(s) if s in _SUFFIX_TABLE else None
    if s in ("o", "dim"):
        return "diminished"
    if s in ("o7", "dim7"):
        return "diminished_seventh"
    if s in ("ø", "ø7", "m7b5"):
        return "half_diminished_seventh"
    if s in ("+", "aug"):
        return "augmented"
    if s == "7":
        return "seventh" if uppercase else "minor_seventh"
    if s in ("maj7", "M7", "Δ7"):
        return "major_seventh" if uppercase else "minor_major_seventh"
    if s == "6":
        return "sixth" if uppercase else "minor_sixth"
    if s == "9":
        return "ninth" if uppercase else "minor_ninth"
    if s == "maj9":
        return "major_ninth" if uppercase else "minor_ninth"
    if s == "11":
        return "eleventh" if uppercase else "minor_eleventh"
    if s == "maj11":
        return "major_ninth" if uppercase else "minor_eleventh"
    if s == "13":
        return "thirteenth" if uppercase else "minor_thirteenth"
    if s == "maj13":
        return "major_thirteenth" if uppercase else "minor_thirteenth"
    if s in ("add9", "add2"):
        return "add9" if uppercase else "minor_add9"
    if direct:
        if not uppercase and direct == "major":
            return "minor"
        if not uppercase and direct == "seventh":
            return "minor_seventh"
        if not uppercase and direct == "sixth":
            return "minor_sixth"
        return direct
    return suffix_to_quality(s)


def parse_roman_numeral(token: str, key_info: dict) -> dict:
    raw = normalize_accidentals(str(token).strip())
    m = re.match(r"^([b#♯♭]?)([ivIV]+)(.*)$", raw)
    if not m:
        raise ValueError(f"Invalid roman numeral: {token!r}")
    accidental = 1 if m.group(1) == "#" else -1 if m.group(1) == "b" else 0
    numeral = m.group(2)
    lowered = numeral.lower()
    if lowered not in ROMAN_DEGREES:
        raise ValueError(f"Invalid roman numeral degree: {token!r}")
    degree = ROMAN_DEGREES[lowered]
    suffix = m.group(3).strip()
    uppercase = numeral.isupper()
    quality_key = _roman_quality(suffix, uppercase)
    quality = QUALITY_BY_KEY[quality_key]
    if accidental == 0:
        pc, root_name = _diatonic_spelling(key_info, degree)
    else:
        pc, root_name = _diatonic_spelling(key_info, degree, accidental)
    prefer_flats = key_info.get("prefer_flats") or "b" in root_name
    display_suffix = quality["suffix"]
    return {
        "symbol": f"{root_name}{display_suffix}",
        "roman": f"{m.group(1)}{numeral}{suffix}",
        "root": root_name,
        "root_pc": pc,
        "prefer_flats": prefer_flats,
        "quality": quality_key,
        "quality_name": quality["name"],
        "category": quality["category"],
        "intervals": list(quality["intervals"]),
        "suffix": display_suffix,
        "degree": degree,
        "bass_pc": None,
        "bass_name": None,
    }


def _is_roman(token: str) -> bool:
    raw = normalize_accidentals(str(token).strip())
    m = re.match(r"^[b#]?([ivIV]+)", raw)
    return bool(m and m.group(1).lower() in ROMAN_DEGREES)


def parse_chord_token(token: str, key_info: dict) -> dict:
    if _is_roman(token):
        return parse_roman_numeral(token, key_info)
    return parse_chord_symbol(token)


def split_progression(progression: Any) -> list[str]:
    if progression is None:
        return []
    if isinstance(progression, str):
        text = normalize_accidentals(progression)
        text = text.replace("->", " ").replace("→", " ")
        parts = re.split(r"[|,;\s]+", text)
        out: list[str] = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                # Support "I-V-vi-IV" but preserve a trailing minor suffix if
                # the token is a bare chord like "C-".
                if re.fullmatch(r"[A-Ga-g][#b]?-", part):
                    out.append(part)
                else:
                    out.extend(p for p in part.split("-") if p)
            else:
                out.append(part)
        return out
    if isinstance(progression, (list, tuple)):
        out: list[str] = []
        for item in progression:
            if isinstance(item, str):
                out.extend(split_progression(item))
            else:
                raise ValueError("progression entries must be strings")
        return out
    raise ValueError("progression must be a string, list of strings, or null")


# ---------------------------------------------------------------------------
# Voicings / voice leading
# ---------------------------------------------------------------------------

VOICINGS = ("close", "open", "shell", "drop2")


def _normalize_voicing(voicing: str | None) -> str:
    v = (voicing or "close").strip().lower()
    if v not in VOICINGS:
        raise ValueError(f"Unknown voicing {voicing!r}. Supported: {', '.join(VOICINGS)}")
    return v


def _close_pitches(root_pc: int, intervals: list[int], root_octave: int = 4) -> list[int]:
    root_midi = (int(root_octave) + 1) * 12 + int(root_pc)
    return sorted(root_midi + int(i) for i in intervals)


def _invert(pitches: list[int], inversion: int) -> list[int]:
    notes = list(pitches)
    if not notes:
        return notes
    inv = int(inversion) % len(notes)
    for _ in range(inv):
        low = notes.pop(0)
        notes.append(low + 12)
    return sorted(notes)


def _apply_voicing(pitches: list[int], voicing: str, intervals: list[int]) -> list[int]:
    if voicing == "close" or len(pitches) <= 2:
        return sorted(pitches)
    if voicing == "open":
        out = list(pitches)
        # Open the top voice by an octave when that stays in a playable range.
        if out[-1] + 12 <= 108:
            out[-1] += 12
        return sorted(out)
    if voicing == "shell":
        if len(pitches) >= 4:
            return sorted([pitches[0], pitches[1], pitches[3]])
        return sorted(pitches)
    if voicing == "drop2":
        if len(pitches) >= 3:
            out = list(pitches)
            second_top = out.pop(-2)
            out.append(second_top - 12)
            return sorted(out)
        return sorted(pitches)
    return sorted(pitches)


def _voice_leading_cost(candidate: list[int], previous: list[int]) -> float:
    if not previous or not candidate:
        return 0.0
    cost = sum(min(abs(c - p) for p in previous) for c in candidate)
    center_diff = abs(sum(candidate) / len(candidate) - sum(previous) / len(previous))
    return cost + 0.1 * center_diff


def build_voicing(
    root_pc: int,
    intervals: list[int],
    *,
    root_octave: int = 4,
    voicing: str = "close",
    inversion: int | None = None,
    voice_leading: bool = True,
    previous_pitches: Iterable[int] | None = None,
    bass_pc: int | None = None,
) -> list[int]:
    voicing = _normalize_voicing(voicing)
    base = _close_pitches(root_pc, intervals, root_octave)
    prev = list(previous_pitches or [])
    candidates: list[tuple[int, list[int]]] = []

    if inversion is not None:
        inv = max(0, int(inversion))
        p = _invert(base, inv)
        p = _apply_voicing(p, voicing, intervals)
        candidates.append((0, p))
    elif voice_leading and prev:
        for inv in range(len(base)):
            p = _invert(base, inv)
            p = _apply_voicing(p, voicing, intervals)
            # Shift by octaves to minimise distance to the previous voicing.
            for shift in (-24, -12, 0, 12, 24):
                shifted = [x + shift for x in p]
                if min(shifted) < 24 or max(shifted) > 108:
                    continue
                candidates.append((_voice_leading_cost(shifted, prev), shifted))
    else:
        inv = max(0, int(inversion or 0))
        p = _apply_voicing(_invert(base, inv), voicing, intervals)
        candidates.append((0, p))

    if not candidates:
        p = _apply_voicing(_invert(base, int(inversion or 0)), voicing, intervals)
        candidates.append((0, p))
    candidates.sort(key=lambda pair: (pair[0], sum(pair[1]), pair[1]))
    chosen = candidates[0][1]
    if bass_pc is not None:
        bass_root = (int(root_octave) + 1) * 12 + int(bass_pc)
        while bass_root >= min(chosen):
            bass_root -= 12
        # Place the slash bass below the chord in a comfortable register.
        while bass_root < 24:
            bass_root += 12
        chosen = sorted([bass_root, *chosen])
    return sorted(chosen)


# ---------------------------------------------------------------------------
# Progressions / styles
# ---------------------------------------------------------------------------

STYLE_PROGRESSIONS: dict[str, list[list[str]]] = {
    "pop": [
        ["I", "V", "vi", "IV"],
        ["I", "vi", "IV", "V"],
        ["vi", "IV", "I", "V"],
        ["I", "IV", "vi", "V"],
    ],
    "ballad": [
        ["I", "iii", "IV", "V"],
        ["I", "vi", "ii", "V"],
        ["IV", "V", "iii", "vi"],
    ],
    "rock": [
        ["I", "IV", "V", "IV"],
        ["I", "bVII", "IV", "I"],
        ["i", "bVII", "bVI", "bVII"],
    ],
    "jazz": [
        ["ii7", "V7", "Imaj7", "vi7"],
        ["ii7", "V7", "Imaj7"],
        ["iii7", "vi7", "ii7", "V7"],
        ["Imaj7", "vi7", "ii7", "V7"],
    ],
    "blues": [
        ["I7", "IV7", "I7", "V7"],
        ["I7", "I7", "IV7", "I7", "V7", "IV7", "I7", "V7"],
    ],
    "minor": [
        ["i", "VI", "III", "VII"],
        ["i", "iv", "v", "i"],
        ["i", "VI", "iv", "V"],
        ["i", "III", "VII", "iv"],
    ],
    "lofi": [
        ["ii7", "V7", "Imaj7", "vi7"],
        ["Imaj7", "vi7", "ii7", "V7"],
        ["i7", "iv7", "VII7", "III7"],
    ],
    "ambient": [
        ["Imaj7", "IVmaj7", "ii7", "V7"],
        ["Imaj7", "iii7", "vi7", "IVmaj7"],
        ["i", "VI", "III", "VII"],
    ],
    "cinematic": [
        ["i", "VI", "III", "VII"],
        ["i", "iv", "VI", "V"],
        ["i", "bVI", "bIII", "bVII"],
    ],
    "doowop": [
        ["I", "vi", "IV", "V"],
        ["I", "iii", "IV", "V"],
    ],
}

STYLE_ALIASES = {
    "axis": "pop",
    "pop": "pop",
    "ballad": "ballad",
    "rock": "rock",
    "jazz": "jazz",
    "251": "jazz",
    "ii_v_i": "jazz",
    "blues": "blues",
    "minor": "minor",
    "minor_pop": "minor",
    "lofi": "lofi",
    "lo_fi": "lofi",
    "ambient": "ambient",
    "cinematic": "cinematic",
    "epic": "cinematic",
    "doowop": "doowop",
    "doo_wop": "doowop",
}

MOOD_STYLES = {
    "happy": "pop",
    "upbeat": "pop",
    "bright": "pop",
    "sad": "minor",
    "melancholic": "minor",
    "dark": "minor",
    "emotional": "ballad",
    "ballad": "ballad",
    "jazz": "jazz",
    "smooth": "jazz",
    "blues": "blues",
    "lofi": "lofi",
    "chill": "lofi",
    "ambient": "ambient",
    "dreamy": "ambient",
    "epic": "cinematic",
    "cinematic": "cinematic",
    "rock": "rock",
}


def _normalize_style(style: str | None, mood: str | None) -> str | None:
    raw = style if style is not None else mood
    if raw is None or not str(raw).strip():
        return None
    key = re.sub(r"[\s-]+", "_", str(raw).strip().lower())
    if key in STYLE_ALIASES:
        return STYLE_ALIASES[key]
    if key in MOOD_STYLES:
        return MOOD_STYLES[key]
    raise ValueError(
        f"Unknown style/mood {raw!r}. Supported styles: {', '.join(sorted(STYLE_PROGRESSIONS))}"
    )


# ---------------------------------------------------------------------------
# Chord library listing
# ---------------------------------------------------------------------------

def chord_library(
    query: str = "",
    root: str | None = None,
    category: str | None = None,
    limit: int = 100,
) -> dict:
    if query is None:
        query = ""
    if not isinstance(query, str):
        raise ValueError("query must be a string")
    if limit < 1 or limit > 500:
        raise ValueError("limit must be an integer in 1..500")
    q = query.strip().lower()
    q_norm = re.sub(r"[^a-z0-9]+", "", q)
    root_pc = parse_pitch_class(root) if root else None
    root_prefer_flats = bool(root and "b" in normalize_accidentals(root).lower())
    cat = (category or "").strip().lower()
    rows = []
    for quality in CHORD_QUALITIES:
        haystack = " ".join(
            [quality["key"], quality["name"], quality["suffix"], quality["category"], *quality.get("aliases", [])]
        ).lower()
        if cat and quality["category"] != cat:
            continue
        if q and q not in haystack and (not q_norm or q_norm not in re.sub(r"[^a-z0-9]+", "", haystack)):
            continue
        row = {
            "key": quality["key"],
            "name": quality["name"],
            "suffix": quality["suffix"],
            "category": quality["category"],
            "intervals": list(quality["intervals"]),
            "aliases": list(quality.get("aliases", [])),
        }
        if root_pc is not None:
            root_name = pc_name(root_pc, root_prefer_flats)
            pitches = _close_pitches(root_pc, quality["intervals"], 4)
            row["root"] = root_name
            row["symbol"] = f"{root_name}{quality['suffix']}"
            row["examplePitches"] = pitches
            row["exampleNotes"] = [midi_to_note(p, root_prefer_flats) for p in pitches]
        rows.append(row)
    total = len(rows)
    return {
        "query": query,
        "root": root,
        "category": category,
        "count": min(total, limit),
        "totalMatches": total,
        "totalAvailable": len(CHORD_QUALITIES),
        "qualities": rows[:limit],
    }


# ---------------------------------------------------------------------------
# Progression suggestion / analysis
# ---------------------------------------------------------------------------

def _resolve_progression(
    progression: Any,
    key_info: dict,
    *,
    default_style: str | None = "pop",
) -> list[dict]:
    tokens = split_progression(progression)
    if not tokens:
        style = _normalize_style(default_style, None) or "pop"
        tokens = list(STYLE_PROGRESSIONS[style][0])
    chunks: list[dict] = []
    for token in tokens:
        parsed = parse_chord_token(token, key_info)
        parsed = dict(parsed)
        parsed["token"] = token
        chunks.append(parsed)
    return chunks


def _materialize_progression(
    chunks: list[dict],
    *,
    root_octave: int = 4,
    voicing: str = "close",
    inversion: int | None = None,
    voice_leading: bool = True,
) -> list[dict]:
    out: list[dict] = []
    prev: list[int] = []
    for chunk in chunks:
        pitches = build_voicing(
            chunk["root_pc"],
            chunk["intervals"],
            root_octave=root_octave,
            voicing=voicing,
            inversion=inversion,
            voice_leading=voice_leading,
            previous_pitches=prev,
            bass_pc=chunk.get("bass_pc"),
        )
        prev = pitches
        prefer_flats = chunk.get("prefer_flats", False)
        out.append(
            {
                "token": chunk.get("token"),
                "roman": chunk.get("roman"),
                "symbol": chunk["symbol"],
                "root": chunk["root"],
                "quality": chunk["quality"],
                "qualityName": chunk["quality_name"],
                "intervals": chunk["intervals"],
                "bass": chunk.get("bass_name") or chunk["root"],
                "voicing": voicing,
                "pitches": pitches,
                "noteNames": [midi_to_note(p, prefer_flats) for p in pitches],
            }
        )
    return out


def suggest_progressions(
    key: str = "C",
    mode: str | None = None,
    style: str | None = None,
    mood: str | None = None,
    progression: Any = None,
    limit: int = 5,
    root_octave: int = 4,
    voicing: str = "close",
    voice_leading: bool = True,
    beats_per_chord: float = 4.0,
) -> dict:
    if limit < 1 or limit > 20:
        raise ValueError("limit must be an integer in 1..20")
    if beats_per_chord <= 0 or not math.isfinite(float(beats_per_chord)):
        raise ValueError("beats_per_chord must be > 0")
    key_info = parse_key(key, mode)
    _normalize_voicing(voicing)

    if progression is not None:
        chunks = _resolve_progression(progression, key_info, default_style=None)
        materialized = _materialize_progression(
            chunks,
            root_octave=root_octave,
            voicing=voicing,
            voice_leading=voice_leading,
        )
        start = 0.0
        chords = []
        for chord in materialized:
            chords.append({**chord, "startBeats": start, "durationBeats": float(beats_per_chord)})
            start += float(beats_per_chord)
        return {
            "key": key_info["key"],
            "mode": key_info["mode"],
            "progression": [c.get("token") for c in chunks],
            "chords": chords,
            "lengthBeats": start,
            "suggestions": [],
        }

    style_key = _normalize_style(style, mood) or "pop"
    candidates = STYLE_PROGRESSIONS[style_key]
    suggestions = []
    for idx, tokens in enumerate(candidates[:limit]):
        chunks = _resolve_progression(tokens, key_info, default_style=style_key)
        materialized = _materialize_progression(
            chunks,
            root_octave=root_octave,
            voicing=voicing,
            voice_leading=voice_leading,
        )
        chords = []
        start = 0.0
        for chord in materialized:
            chords.append({**chord, "startBeats": start, "durationBeats": float(beats_per_chord)})
            start += float(beats_per_chord)
        suggestions.append(
            {
                "id": f"{style_key}-{idx + 1}",
                "style": style_key,
                "roman": list(tokens),
                "chords": [c["symbol"] for c in materialized],
                "chordDetails": chords,
                "lengthBeats": start,
            }
        )
    return {
        "key": key_info["key"],
        "mode": key_info["mode"],
        "style": style_key,
        "suggestions": suggestions,
    }


# ---------------------------------------------------------------------------
# Chord detection
# ---------------------------------------------------------------------------

def _match_chord(pitch_classes: list[int], pitches: list[int] | None = None) -> dict:
    pc_set = set(int(p) % 12 for p in pitch_classes)
    best: tuple[tuple[int, int, int], dict] | None = None
    for q_index, quality in enumerate(CHORD_QUALITIES):
        q_intervals = set(int(i) % 12 for i in quality["intervals"])
        if not q_intervals:
            continue
        for root_pc in range(12):
            expected = {(root_pc + i) % 12 for i in q_intervals}
            matched = len(pc_set & expected)
            extra = len(pc_set - expected)
            missing = len(expected - pc_set)
            if matched == 0:
                continue
            if root_pc not in pc_set and not (quality["key"] == "power" and len(pc_set) >= 1):
                # Prefer detected roots actually present in the chord, except for
                # sparse power-chord style voicings.
                continue
            score = (missing + extra, -matched, q_index)
            candidate = {
                "root_pc": root_pc,
                "root": pc_name(root_pc, False),
                "quality": quality["key"],
                "qualityName": quality["name"],
                "suffix": quality["suffix"],
                "intervals": list(quality["intervals"]),
                "matched": matched,
                "missing": missing,
                "extra": extra,
            }
            if best is None or score < best[0]:
                best = (score, candidate)
    if best is None:
        raise ValueError("Could not match any pitch classes to a known chord")
    result = dict(best[1])
    # Compute inversion / slash bass from the lowest supplied pitch.
    if pitches:
        bass_pc = min(int(p) for p in pitches) % 12
        result["bassPc"] = bass_pc
        if bass_pc != result["root_pc"]:
            result["inversion"] = 0  # symbolic; resolved below per chord tone order
            intervals = result["intervals"]
            for inv, interval in enumerate(intervals):
                if (result["root_pc"] + interval) % 12 == bass_pc:
                    result["inversion"] = inv
                    break
            result["bass"] = pc_name(bass_pc, False)
            result["name"] = f"{result['root']}{result['suffix']}/{result['bass']}"
        else:
            result["inversion"] = 0
            result["bass"] = result["root"]
            result["name"] = f"{result['root']}{result['suffix']}"
    else:
        result["inversion"] = 0
        result["bass"] = result["root"]
        result["name"] = f"{result['root']}{result['suffix']}"
    total_expected = len(set(int(i) % 12 for i in result["intervals"]))
    result["confidence"] = round(result["matched"] / max(total_expected, len(pc_set)), 3)
    return result


def _note_pitch(note: Any) -> int:
    if isinstance(note, int) and not isinstance(note, bool):
        return int(note)
    if isinstance(note, dict):
        if "pitch" in note:
            return int(note["pitch"])
        if "key" in note:
            return int(note["key"])
        if "midi" in note:
            return int(note["midi"])
    if isinstance(note, str):
        return note_to_midi(note)
    raise ValueError(f"Invalid note value: {note!r}")


def _note_start(note: Any) -> float | None:
    if isinstance(note, dict):
        for key in ("startBeats", "start_beats", "start"):
            if note.get(key) is not None:
                return float(note[key])
    return None


def detect_chords(
    notes: list[Any] | None = None,
    pitches: list[int] | None = None,
    window_beats: float | None = None,
) -> dict:
    if pitches is not None:
        p_list = [_note_pitch(p) for p in pitches]
        if not p_list:
            raise ValueError("pitches must be non-empty")
        chord = _match_chord([p % 12 for p in p_list], p_list)
        chord["pitches"] = p_list
        chord["pitchClasses"] = sorted(set(p % 12 for p in p_list))
        return {"chords": [chord]}
    if not notes:
        raise ValueError("Provide notes or pitches")
    parsed: list[dict] = []
    for raw in notes:
        pitch = _note_pitch(raw)
        start = _note_start(raw)
        duration = None
        if isinstance(raw, dict):
            for key in ("durationBeats", "duration_beats", "duration"):
                if raw.get(key) is not None:
                    duration = float(raw[key])
                    break
        parsed.append({"pitch": pitch, "start": start, "duration": duration})

    groups: dict[float, list[dict]] = {}
    if window_beats is not None and window_beats > 0:
        for item in parsed:
            t = float(item["start"] or 0.0)
            bucket = round(math.floor(t / float(window_beats)) * float(window_beats), 6)
            groups.setdefault(bucket, []).append(item)
    else:
        for item in parsed:
            key = round(float(item["start"] or 0.0), 6)
            groups.setdefault(key, []).append(item)

    chords = []
    for start in sorted(groups):
        group = groups[start]
        p_list = [g["pitch"] for g in group]
        if not p_list:
            continue
        chord = _match_chord([p % 12 for p in p_list], p_list)
        chord["startBeats"] = start
        chord["pitches"] = sorted(p_list)
        chord["pitchClasses"] = sorted(set(p % 12 for p in p_list))
        chords.append(chord)
    return {"chords": chords}


# ---------------------------------------------------------------------------
# Note generation
# ---------------------------------------------------------------------------

def _apply_swing(notes: list[dict], swing_percent: float | None, grid_beats: float) -> None:
    if swing_percent is None:
        return
    pct = float(swing_percent)
    if pct < 50.0 or pct > 75.0:
        raise ValueError("swing_percent must be in 50..75")
    grid = float(grid_beats)
    if grid <= 0:
        raise ValueError("swing_grid_beats must be > 0")
    pair = grid * 2.0
    ratio = pct / 100.0
    tol = max(0.02, grid * 0.1)
    for note in notes:
        t = float(note["startBeats"])
        local = t % pair
        pair_start = t - local
        if abs(local - grid) <= tol:
            note["startBeats"] = round(pair_start + ratio * pair, 6)
        elif local > grid and abs((local - grid) - grid) <= tol:
            # Handles trailing positions after the swing point.
            note["startBeats"] = round(pair_start + ratio * pair, 6)


def _humanize_notes(
    notes: list[dict],
    *,
    timing_ms: float,
    velocity_jitter: float,
    bpm: float,
    seed: int | None,
) -> None:
    if timing_ms <= 0 and velocity_jitter <= 0:
        return
    rng = random.Random(seed) if seed is not None else random.Random()
    jitter_beats = max(0.0, float(timing_ms)) * float(bpm) / 60000.0
    for note in notes:
        if jitter_beats > 0:
            note["startBeats"] = round(max(0.0, float(note["startBeats"]) + rng.uniform(-1.0, 1.0) * jitter_beats), 6)
        if velocity_jitter > 0:
            v = float(note.get("velocity", 0.8)) + rng.uniform(-1.0, 1.0) * float(velocity_jitter)
            note["velocity"] = round(max(0.05, min(1.0, v)), 6)


def _render_chord_events(
    chords: list[dict],
    *,
    kind: str,
    pattern: str | None,
    step_beats: float,
    octaves: int,
    gate: float,
    velocity: float,
    strum_beats: float,
) -> list[dict]:
    notes: list[dict] = []
    kind_l = (kind or "chord_progression").strip().lower().replace("-", "_")
    if kind_l in ("chords", "block", "block_chords"):
        kind_l = "chord_progression"
    if kind_l not in ("chord_progression", "comping", "arpeggio"):
        raise ValueError("kind must be chord_progression, comping, or arpeggio")
    if step_beats <= 0 or not math.isfinite(float(step_beats)):
        raise ValueError("step_beats must be > 0")
    if octaves < 1 or octaves > 4:
        raise ValueError("octaves must be 1..4")
    if gate <= 0 or gate > 1.5:
        raise ValueError("gate must be > 0 and <= 1.5")

    def emit(chord: dict, start: float, dur: float, pitches: list[int], vel: float) -> None:
        for idx, pitch in enumerate(pitches):
            onset = start + idx * strum_beats
            if onset >= chord["startBeats"] + chord["durationBeats"] - 1e-6:
                onset = chord["startBeats"] + chord["durationBeats"] - 1e-6
            remaining = chord["startBeats"] + chord["durationBeats"] - onset
            if remaining <= 1e-6:
                continue
            notes.append(
                {
                    "pitch": int(pitch),
                    "startBeats": round(onset, 6),
                    "durationBeats": round(min(dur, remaining), 6),
                    "velocity": round(max(0.05, min(1.0, vel)), 6),
                }
            )

    for chord in chords:
        pitches = [int(p) for p in chord["pitches"]]
        if octaves > 1:
            expanded = []
            for o in range(int(octaves)):
                expanded.extend(p + 12 * o for p in pitches)
            pitches = sorted(expanded)
        c_start = float(chord["startBeats"])
        c_len = float(chord["durationBeats"])
        c_pitches = pitches

        if kind_l == "chord_progression":
            hits = [(0.0, c_len * gate)]
        elif kind_l == "comping":
            pat = (pattern or "block").strip().lower().replace("-", "_")
            if pat in ("block", "sustain"):
                hits = [(0.0, c_len * gate)]
            elif pat in ("stabs", "stab", "half"):
                hits = [(0.0, c_len * 0.35), (c_len * 0.5, c_len * 0.35)]
            elif pat == "offbeat":
                hits = [(c_len * 0.5, c_len * 0.4)]
            elif pat in ("broken", "alberti"):
                seq = [0, 1, 2, 1] if pat == "alberti" and len(c_pitches) >= 3 else None
                if pat == "alberti" and seq is None:
                    seq = [0, 1, 0, 1]
                n_steps = max(1, int(round(c_len / max(0.125, float(step_beats)))))
                for s in range(n_steps):
                    pos = c_start + s * float(step_beats)
                    if pos >= c_start + c_len - 1e-6:
                        break
                    if seq is not None:
                        idx = seq[s % len(seq)] % len(c_pitches)
                    else:
                        idx = s % len(c_pitches)
                    emit(chord, pos, min(float(step_beats) * gate, c_start + c_len - pos), [c_pitches[idx]], velocity)
                continue
            else:
                raise ValueError(
                    "comping pattern must be block, stabs, offbeat, broken, or alberti"
                )
        else:
            pat = (pattern or "up").strip().lower().replace("-", "_")
            n = len(c_pitches)
            if pat in ("up", "ascending"):
                order = list(range(n))
            elif pat in ("down", "descending"):
                order = list(reversed(range(n)))
            elif pat in ("up_down", "updown", "up_down_inclusive"):
                order = list(range(n)) + list(reversed(range(1, max(1, n - 1))))
            elif pat in ("down_up", "downup"):
                order = list(reversed(range(n))) + list(range(1, max(1, n - 1)))
            elif pat == "alberti":
                order = [0, 2 % max(1, n), 1 % max(1, n), 2 % max(1, n)]
            else:
                raise ValueError("arpeggio pattern must be up, down, up_down, down_up, or alberti")
            n_steps = max(1, int(round(c_len / float(step_beats))))
            for s in range(n_steps):
                pos = c_start + s * float(step_beats)
                if pos >= c_start + c_len - 1e-6:
                    break
                idx = order[s % len(order)] % n
                dur = min(float(step_beats) * gate, c_start + c_len - pos)
                emit(chord, pos, dur, [c_pitches[idx]], velocity)
            continue

        for offset, dur in hits:
            pos = c_start + offset
            if pos >= c_start + c_len - 1e-6:
                continue
            emit(chord, pos, min(dur, c_start + c_len - pos), c_pitches, velocity)
    return notes


def generate_notes(
    kind: str = "chord_progression",
    key: str = "C",
    mode: str | None = None,
    progression: Any = None,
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
    bpm: float = 120.0,
) -> dict:
    if beats_per_chord <= 0 or not math.isfinite(float(beats_per_chord)):
        raise ValueError("beats_per_chord must be > 0")
    if repeats < 1 or repeats > 64:
        raise ValueError("repeats must be 1..64")
    key_info = parse_key(key, mode)
    chunks = _resolve_progression(
        progression,
        key_info,
        default_style=style or "pop",
    )
    chords = _materialize_progression(
        chunks,
        root_octave=root_octave,
        voicing=voicing,
        inversion=inversion,
        voice_leading=voice_leading,
    )
    # Apply timing grid and repeats.
    step = float(beats_per_chord)
    repeated_chords: list[dict] = []
    for rep in range(int(repeats)):
        offset = rep * len(chords) * step
        for idx, chord in enumerate(chords):
            repeated = dict(chord)
            repeated["startBeats"] = offset + idx * step
            repeated["durationBeats"] = step
            repeated_chords.append(repeated)
    chords = repeated_chords

    strum_beats = max(0.0, float(strum_ms)) * float(bpm) / 60000.0
    notes = _render_chord_events(
        chords,
        kind=kind,
        pattern=pattern,
        step_beats=step_beats,
        octaves=octaves,
        gate=gate,
        velocity=velocity,
        strum_beats=strum_beats,
    )
    notes.sort(key=lambda n: (n["startBeats"], n["pitch"]))
    _apply_swing(notes, swing_percent, swing_grid_beats)
    _humanize_notes(
        notes,
        timing_ms=humanize_ms,
        velocity_jitter=humanize_velocity,
        bpm=bpm,
        seed=seed,
    )
    notes.sort(key=lambda n: (n["startBeats"], n["pitch"]))
    length_beats = round(len(chords) * step, 6)
    return {
        "kind": (kind or "chord_progression").strip().lower().replace("-", "_"),
        "key": key_info["key"],
        "mode": key_info["mode"],
        "progression": [c.get("token") for c in chunks],
        "style": _normalize_style(style, None) if progression is None else None,
        "voicing": _normalize_voicing(voicing),
        "beatsPerChord": step,
        "repeats": int(repeats),
        "lengthBeats": length_beats,
        "chords": [
            {
                "token": c.get("token"),
                "roman": c.get("roman"),
                "symbol": c["symbol"],
                "root": c["root"],
                "quality": c["quality"],
                "pitches": c["pitches"],
                "noteNames": c["noteNames"],
                "startBeats": c["startBeats"],
                "durationBeats": c["durationBeats"],
            }
            for c in chords
        ],
        "notes": notes,
        "noteCount": len(notes),
    }


# ---------------------------------------------------------------------------
# Note transforms
# ---------------------------------------------------------------------------

def _parse_interval(interval: str | int | None) -> int:
    if interval is None:
        return 0
    if isinstance(interval, bool):
        raise ValueError("interval must be a string or integer semitones")
    if isinstance(interval, int):
        return int(interval)
    raw = normalize_accidentals(str(interval).strip().lower())
    table = {
        "p1": 0, "unison": 0,
        "m2": 1, "minor2": 1, "min2": 1,
        "maj2": 2, "major2": 2, "M2": 2, "2": 2,
        "m3": 3, "minor3": 3, "min3": 3,
        "maj3": 4, "major3": 4, "M3": 4, "3": 4,
        "p4": 5, "perfect4": 5, "4": 5,
        "tritone": 6, "aug4": 6, "dim5": 6, "b5": 6, "#4": 6,
        "p5": 7, "perfect5": 7, "5": 7,
        "m6": 8, "minor6": 8, "min6": 8,
        "maj6": 9, "major6": 9, "M6": 9, "6": 9,
        "m7": 10, "minor7": 10, "min7": 10, "b7": 10,
        "maj7": 11, "major7": 11, "M7": 11, "7": 11,
        "p8": 12, "octave": 12, "8": 12,
        "m9": 13, "maj9": 14, "M9": 14, "9": 14,
        "m10": 15, "maj10": 16, "M10": 16,
        "p11": 17, "11": 17,
        "p12": 19, "12": 19,
    }
    if raw in table:
        return table[raw]
    if re.fullmatch(r"[+-]?\d+", raw):
        return int(raw)
    raise ValueError(f"Unknown interval: {interval!r}")


def _normalize_note_dict(note: Any, index: int) -> dict:
    if isinstance(note, int) and not isinstance(note, bool):
        return {"pitch": int(note), "startBeats": 0.0, "durationBeats": 1.0, "velocity": 0.8}
    if not isinstance(note, dict):
        raise ValueError(f"notes[{index}] must be an object or MIDI integer")
    pitch = note.get("pitch", note.get("key", note.get("midi")))
    if isinstance(pitch, bool) or not isinstance(pitch, int) or not (0 <= pitch <= 127):
        raise ValueError(f"notes[{index}].pitch must be an integer 0..127")
    start = note.get("startBeats", note.get("start_beats"))
    if start is None:
        raise ValueError(f"notes[{index}].startBeats is required")
    start = float(start)
    if start < 0 or not math.isfinite(start):
        raise ValueError(f"notes[{index}].startBeats must be finite and >= 0")
    dur = note.get("durationBeats", note.get("duration_beats", note.get("duration")))
    if dur is None:
        raise ValueError(f"notes[{index}].durationBeats is required")
    dur = float(dur)
    if dur <= 0 or not math.isfinite(dur):
        raise ValueError(f"notes[{index}].durationBeats must be finite and > 0")
    velocity = note.get("velocity", 0.8)
    velocity = float(velocity)
    if 1.0 < velocity <= 127.0:
        velocity = velocity / 127.0
    if not (0.0 < velocity <= 1.0) or not math.isfinite(velocity):
        raise ValueError(f"notes[{index}].velocity must be normalized (0, 1] or 1..127")
    out = {
        "pitch": int(pitch),
        "startBeats": start,
        "durationBeats": dur,
        "velocity": velocity,
    }
    if note.get("channel") is not None:
        out["channel"] = int(note["channel"])
    if note.get("chance") is not None:
        out["chance"] = float(note["chance"])
    if note.get("muted") is not None:
        out["muted"] = bool(note["muted"])
    return out


def transform_notes(
    notes: list[Any],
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
    bpm: float = 120.0,
) -> dict:
    if not notes:
        raise ValueError("notes must be non-empty")
    parsed = [_normalize_note_dict(n, i) for i, n in enumerate(notes)]
    shift = int(transpose_semitones or 0) + _parse_interval(transpose_interval)
    key_info = parse_key(key, mode) if constrain_to_scale else None
    pivot = int(pivot_pitch) if pivot_pitch is not None else (sum(n["pitch"] for n in parsed) // len(parsed))
    moved = 0
    for n in parsed:
        old_pitch = n["pitch"]
        pitch = old_pitch + shift
        if invert:
            pitch = pivot - (pitch - pivot)
        if constrain_to_scale and key_info is not None:
            scale_pcs = {(key_info["root_pc"] + i) % 12 for i in key_info["scale"]}
            # Snap downward to the nearest scale tone; if below the available
            # scale window, search upward.
            cand = pitch
            for _ in range(13):
                if cand % 12 in scale_pcs:
                    pitch = cand
                    break
                cand -= 1
            else:
                pitch = min(cand for cand in range(pitch, pitch + 13) if cand % 12 in scale_pcs)
        if not (0 <= pitch <= 127):
            raise ValueError(f"transformed pitch {pitch} out of MIDI range 0..127")
        if pitch != old_pitch:
            moved += 1
        n["pitch"] = int(pitch)
        n["velocity"] = round(max(0.05, min(1.0, n["velocity"] * float(velocity_scale) + float(velocity_offset))), 6)
        n["durationBeats"] = round(max(0.001, n["durationBeats"] * float(duration_scale)), 6)
    if quantize_beats is not None:
        q = float(quantize_beats)
        if q <= 0 or not math.isfinite(q):
            raise ValueError("quantize_beats must be > 0")
        for n in parsed:
            n["startBeats"] = round(round(n["startBeats"] / q) * q, 6)
    _apply_swing(parsed, swing_percent, swing_grid_beats)
    _humanize_notes(
        parsed,
        timing_ms=humanize_ms,
        velocity_jitter=humanize_velocity,
        bpm=bpm,
        seed=seed,
    )
    parsed.sort(key=lambda n: (n["startBeats"], n["pitch"]))
    return {
        "noteCount": len(parsed),
        "movedPitchCount": moved,
        "notes": parsed,
        "parameters": {
            "transposeSemitones": shift,
            "invert": bool(invert),
            "pivotPitch": pivot if invert else None,
            "quantizeBeats": quantize_beats,
            "swingPercent": swing_percent,
            "swingGridBeats": swing_grid_beats,
            "velocityScale": velocity_scale,
            "velocityOffset": velocity_offset,
            "durationScale": duration_scale,
            "constrainToScale": bool(constrain_to_scale),
            "key": key_info["key"] if key_info else None,
            "mode": key_info["mode"] if key_info else None,
        },
    }


__all__ = [
    "CHORD_QUALITIES",
    "SCALES",
    "STYLE_PROGRESSIONS",
    "chord_library",
    "detect_chords",
    "generate_notes",
    "midi_to_note",
    "note_to_midi",
    "parse_chord_symbol",
    "parse_key",
    "parse_roman_numeral",
    "scale_notes",
    "suggest_progressions",
    "transform_notes",
]
