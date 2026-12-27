# keys-mcp — Python MCP server for keys harmony and MIDI generation

One stdio `FastMCP` server for keyboard/harmony workflows: chord library, progression
and voicing suggestions, chord detection, scale reference, chord-progression/comping/
arpeggio note generation, and note transforms. It is intentionally thin around Bitwig:
track creation, preset discovery (`list_presets`), native/preset insertion
(`insert_device`), Poly Grid/Polymer control, and transport stay in
[`bitwig-core-mcp`](../bitwig-core-mcp).

`keys-mcp` depends on `bitwig-core-mcp` as a local editable path source and can write
generated notes to a Bitwig Instrument/Hybrid clip with
`notes_generate(write=true, ...)` or `notes_transform(write=true, ...)`.

## Environment / bootstrap

```sh
cd keys-mcp
uv sync --frozen        # or uv sync; Python 3.12 venv at .venv
./run.sh                # stdio server
```

Keep the sibling `bitwig-core-mcp/` checkout next to this directory.

Optional environment overrides (none required for pure theory tools):

| Variable | Default |
| --- | --- |
| `KEYS_MCP_BASE_URL` / `DRUMSMCP_BASE_URL` / `BITWIG_MCP_BASE_URL` | `http://127.0.0.1:8182` |
| `KEYS_MCP_WORK_DIR` / `KEYS_MCP_DSP_WORK_DIR` | OS temp dir + `/drumsmcp-dsp` |
| `BITWIG_CONFIG_DIR` | OS-standard Bitwig config dir |

## Workflow

1. Keys sound setup uses `bitwig-core-mcp`:
   - `create_track("instrument", name="Rhodes")`
   - `list_presets("rhodes")` → `insert_device(preset_name, track_name="Rhodes")`
   - optionally `insert_device("Filter")`, `insert_device("Delay-2")`, then
     `set_device_param(...)`
2. Compose with `keys-mcp`:
   - `chord_suggest(key="C", style="jazz")`
   - `notes_generate(key="C", progression="ii7-V7-Imaj7", voicing="drop2")`
   - `notes_generate(kind="arpeggio", progression=["I","vi","IV","V"], pattern="up")`
   - write directly with `notes_generate(..., write=true, track_name="Rhodes", slot=0,
     clip_name="Keys Progression")`

## Tools

| Tool | Purpose |
| --- | --- |
| `keys_status` | Work dir, bridge base/health, project snapshot, supported chords/styles/voicings. |
| `capabilities` | Advertise `bitwig-mcp-ext-composition/v0` + verification. |
| `chord_library(query?, root?, category?, limit=100)` | Supported chord qualities with intervals, categories, aliases, and optional rooted examples. |
| `chord_suggest(key="C", mode?, style?, mood?, progression?, limit=5, root_octave=4, voicing="close", voice_leading=true, beats_per_chord=4)` | Suggest progressions for a style/mood or analyze/materialize an explicit progression (roman numerals or chord symbols) with voice-led voicings. |
| `chord_detect(notes?, pitches?, window_beats?)` | Match pitches/note objects to chord names, including inversions/slash bass and confidence. |
| `scale_notes(key="C", mode?, octave=4)` | Return scale pitches and note names for a key/mode. |
| `notes_generate(kind="chord_progression"\|"comping"\|"arpeggio", key, mode?, progression?, style?, beats_per_chord=4, repeats=1, root_octave=4, voicing="close", inversion?, voice_leading=true, pattern?, step_beats=0.25, octaves=1, gate=0.95, velocity=0.8, strum_ms=0, swing_percent?, swing_grid_beats=0.5, humanize_ms=0, humanize_velocity=0, seed?, bpm?, write=false, track_name?, track_index?, slot?, overwrite=false, clip_mode="replace", clip_name?, length_beats?, focus_launcher=true)` | Generate notes for chord progressions, comping, or arpeggios; optionally write to a Bitwig clip and return clip readback. |
| `notes_transform(notes, transpose_semitones=0, transpose_interval?, invert=false, pivot_pitch?, quantize_beats?, swing_percent?, swing_grid_beats=0.5, humanize_ms=0, humanize_velocity=0, velocity_scale=1, velocity_offset=0, duration_scale=1, constrain_to_scale=false, key="C", mode?, seed?, bpm?, write=false, ...)` | Transpose/invert/quantize/swing/humanize/scale-constrain notes; optionally write to Bitwig. |

## Supported theory vocabulary

- Modes: `major`/`ionian`, `minor`/`aeolian`/`natural_minor`, `dorian`, `phrygian`,
  `lydian`, `mixolydian`, `locrian`, `harmonic_minor`, `melodic_minor`.
- Progression tokens: roman numerals (`I`, `ii7`, `V7`, `viio7`, `bVII`, `Imaj7`,
  `iim7b5`, `V7sus4`, …) or chord symbols (`Cmaj7`, `F#m7`, `Bb6/9`, `C/E`).
- Voicings: `close`, `open`, `shell`, `drop2`; automatic voice leading chooses inversions
  and octave placement to minimize motion between chords.
- Styles: `pop`, `ballad`, `rock`, `jazz`, `blues`, `minor`, `lofi`, `ambient`,
  `cinematic`, `doowop` (plus mood aliases like `happy`, `sad`, `chill`, `epic`).

## Tests

```sh
../bitwig-core-mcp/.venv/bin/python test/test_theory.py
../bitwig-core-mcp/.venv/bin/python test/test_server_tools.py
```

or with the keys-mcp venv: `./.venv/bin/python test/test_theory.py`.
