# Board options: play mode, per-button fades, light shows

Ed approved this on Dec 20 2026, with the two changes marked (Ed).

## Why
Ed wants to choose how sounds stack on the board, to switch fades per button, and to have more light shows at power-on and when the board is idle. Every new behaviour gets an on/off switch or a choice in Options.

## What gets built

### 1. Play mode (new option `play_mode`: `"layer"` (default) or `"classic"`)
- **layer:** any button, music or effect, plays alongside whatever is already playing, up to 3 sounds at once. Voices are the music voice plus EFFECT_VOICES (default 2), so 3 in total.
  - A new press takes a free voice. If none is free, the voice that started longest ago fades out and the new sound takes it.
  - Pressing a music button again while it plays fades it out, as now.
  - A music playlist keeps its voice while it runs.
  - The music dip (MUSIC_DIP) still applies: in layer mode, non-looping effects dip every music voice.
- **classic:** today's behaviour. One music at a time (a new music press crossfades), up to EFFECT_VOICES effects on top, and the oldest effect is replaced.
- **Scenes** replace everything in both modes, as now.
- Hold-to-loop, hold-to-play and push-to-duck work in both modes.

### 2. Fades: a global default plus a per-button setting
- The `fades` option stays and becomes the default.
- Each effect or music button gets an optional `fade` (true/false) in soundboard.json. When it is missing, the button follows the `fades` option.
- In the editor, effect and music buttons get a "Fade in / out" tick box, ticked or unticked to match the global default. Unticking it means the button starts and stops instantly.
- File-name fallback: a `nofade` word in the name means fade false, and a `fade` word means fade true.

### 3. Light shows
- New option `welcome_show` (on by default): at power-on the board cycles through the chosen effects while welcome.mp3 plays. With no welcome sound it runs for about 5 seconds. Any press skips it, as now.
- New option `idle_show` (on by default): after `idle_minutes` with no presses, and only while nothing is playing (Ed), it cycles through the chosen effects until a button is pressed.
  - If a sound starts some other way (a scene's random sounds, a playlist), the show stops.
  - A press during the show stops the show and does what the button normally does (Ed).
- New setting `show_effects`: a list chosen from `swirl`, `rainbow`, `sparkle`, `wipe`, `breathe`. All are on by default. Each effect runs about 8 seconds, then the next one starts.
- `idle_dim` stays. When `idle_show` is on, the show replaces dimming. When it is off, dimming works as now.
- Show frame rate is modest, about 20 fps. Use the existing `adafruit_fancyled` and `trellis.pixels` only: no new libraries, and nothing outside the CircuitPython 7/8/9/10 bundles already in the repo.

### 4. Everywhere it shows up
- **code.py:** constants in the "SETTINGS YOU CAN CHANGE" block, with plain comments (PLAY_MODE, WELCOME_SHOW, IDLE_SHOW, SHOW_EFFECTS), plus soundboard.json keys read in `read_setup`.
- **boardspec.py:** the options, the play_mode choice, the show_effects list and the per-button `fade` field. It must stay in step with code.py.
- **exporter.py:** writes the new keys into soundboard.json, and the per-button `fade` only when it is set.
- **Builder Options screen:** a "How sounds play" section (the play mode choice and Fades) and a "Lights" section (welcome show, idle show plus minutes, effect tick boxes, pulse, dim when idle).
- **Builder Edit screen:** a per-button "Fade in / out" tick box for effect and music buttons.
- **Simulator (Play):** follows play mode, per-button fades, and both light shows. For the idle show, use a short test delay so it can be seen; for example, show it after idle_minutes but also offer a "Preview light show" button.
- **README.md** (user guide) and **builder/README.md**: describe the new options.
- **builder/tests/board_sim.py:** tests for layer mode (three sounds at once, a 4th replaces the oldest), classic mode unchanged, a per-button fade false giving an instant stop, the idle show not starting while a sound plays, and a press during the show playing its sound.

## Not doing
- No start-up button: Ed chose the welcome sound only.
- No more than 3 voices in total. EFFECT_VOICES keeps its 1-3 limit, because more voices risk stutter.

## Risks
None of this is tested on the real board yet. Watch for audio stutter while light shows run (the idle show only runs when nothing plays) and for memory use from the show code.
