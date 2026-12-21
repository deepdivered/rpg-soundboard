# RPG soundboard: notes for Claude

Ed's soundboard runs on an **Adafruit NeoTrellis M4** (SAMD51, 4x8 buttons, 2 speakers via A1/A0) under CircuitPython. Ed is not a coder: explain in plain words, keep things editable without code where you can.

## Where things are
- `soundboard/NeoTrellis M4/code.py` — the board program (copied to the CIRCUITPY drive root).
- `soundboard/NeoTrellis M4/color_names.py` — color names usable in file names.
- `converter/make-board-ready.bat` — Windows drag-and-drop converter (needs ffmpeg: `winget install Gyan.FFmpeg`). Makes mono 22050 Hz 128 kbps MP3s in a `board-ready` folder next to the dropped files, same names. Stored with CRLF (`.gitattributes`: `*.bat -text`).
- `soundboard/NeoTrellis M4/lib` — libraries for CircuitPython 10/11 (Adafruit bundle 20261219). `older-circuitpython/lib-8-9` and `lib-7` for older boards. .mpy files are version-specific; the app's export setting `export.cp` ("10", "9", "7") picks the lib folder and mono/stereo (`boardspec.CP_VERSIONS`).
- `README.md` — user guide for all of the below.
- Work is on branch `soundboard-fixes`. `main` still has the old May 2023 code.

## What code.py does now
- One stereo AudioOut, one `audiomixer.Mixer` at 22050 Hz, 16-bit, 2 channels. Voice 0 = music, voices 1..EFFECT_VOICES (default 2) = effects. A scene can use all voices.
- One `MP3Decoder` per voice, reused (`decoder.open()` on newer CircuitPython, `decoder.file =` on older).
- Format rule: every MP3 must be 22050 Hz. Mono works on both speakers only on CircuitPython 10+ (stereo mixer accepts mono since 10.0; mono into AudioOut plays left only). Older versions need stereo. Wrong-format files blink red at boot and print to serial instead of crashing.
- Optional `welcome.mp3` in the CIRCUITPY root plays with a light swirl at boot (any format; any press skips).
- Settings block at the top ("SETTINGS YOU CAN CHANGE") with plain comments: MUSIC_LEVEL 0.5, EFFECT_LEVEL, DUCK_SHARE 0.4, MASTER_START 0.8, MASTER_STEP, TALK_SHARE 0.15, FADE_STEP, HOLD_TIME 0.6, RELEASE_FADE, EFFECT_VOICES, BRIGHTNESS, IDLE_MINUTES 10, IDLE_BRIGHTNESS, PULSE, default colors, BANK_COLORS, SAMPLE_FOLDER, SAMPLE_RATE.

## Features and their file-name rules (files in /samples)
- **Button number first:** `05 dragon roar.mp3` goes on button 5 (01-32, left to right, top row first). If no file starts with a number, `soundboard.txt` (old format) is used.
- **Color:** any color word from color_names.py in the name (not BLACK/WHITE). Defaults: effect ORANGE, music PURPLE, scene GREEN, stop RED, volume TEAL, duck SKY.
- **Music:** `bgm_` in the name. `loop` word or stem ending in loop = repeats. Music fades in, fades out on second press, crossfades on switch, dips to DUCK_SHARE under non-looping effects.
- **Random variants:** several files with the same number; a different one each press.
- **Playlist:** music button with several files and no `loop` plays them shuffled, one after another.
- **Volume per button:** `vol80` word (0-100).
- **Hold to loop:** hold an effect button HOLD_TIME, it loops (yellow); tap to stop. Effects beyond the free voices replace the oldest.
- **Hold to play (opt-in):** `hold` word in an effect's name; plays/repeats only while held, fades on release. These skip hold-to-loop.
- **Control buttons (text files, any extension but .mp3):** `NN stop.txt` fades everything out; `NN volup.txt` / `NN voldown.txt` change the LAST SOUND PRESSED by ±MASTER_STEP (Ed, Dec 21 2026: he has a hardware master knob), saved in `microcontroller.nvm` with a per-button check (files + kind + usual level) so a new sound or new app volume drops it; written 3 s after the last press; `NN duck.txt` push-to-duck to TALK_SHARE while held; `NN bank.txt` cycles banks; `NN scene name.txt` scene.
- **Scenes:** lines `file name, volume 0-100, loop | once | random 20-60`. Up to 1+EFFECT_VOICES steady sounds; `random a-b` lines with the same a-b are ONE group (Ed, Dec 21 2026): like one button pressed every a-b s, a shuffle bag over its sounds, never the same twice in a row, skips one still playing; a due group waits for a free voice (3 at once), longest-waiting group first. Press: fade out everything, fade scene in. Press again / stop-all: fade out.
- **Banks:** folders `/samples/bank1..bank3` with their own numbered files; files in `/samples` root show in every bank unless a bank overrides that number. Bank button color shows the bank. Playing sounds continue across a switch.
- **Lights:** playing buttons pulse (PULSE); board dims after IDLE_MINUTES without presses.
- **No battery light:** the Trellis M4 can't read a USB power bank's level. Don't fake one.

## soundboard.json (done Dec 2026)
- code.py reads `soundboard.json` from the CIRCUITPY root (all on/off options, numbers, colors, every button per bank). Missing or broken: falls back to file names, then soundboard.txt. Format and keys: `builder/README.md`. Option switches in code.py: MUSIC_DIP, FADES, HOLD_TO_LOOP, HOLD_TO_PLAY, SHUFFLE, PLAYLISTS, WELCOME, SCENE_RANDOM, BLINK_BAD, USE_BANKS, IDLE_DIM (+ PULSE).
- Added Dec 20 2026 (Ed): PLAY_MODE "layer" (default: any 3 sounds at once, oldest fades out) or "classic" (1 music + effects); WELCOME_SHOW and IDLE_SHOW light shows with SHOW_EFFECTS (swirl, rainbow, sparkle, wipe, breathe). Idle show runs only while nothing plays; a press stops it and plays the button. A press during the welcome only skips it. Per-button `fade` in soundboard.json (`fade` / `nofade` file-name words); effects never fade in. Spec: docs/superpowers/specs/2026-12-20-board-play-options-design.md
- Keep `builder/app/boardspec.py` in step with the soundboard.json section of code.py.
- `builder/tests/board_sim.py` runs code.py with stand-in board modules (reads real MP3 headers) and reports buttons and what played.

## Soundboard builder app (built Dec 2026; this was the plan Ed approved)
- Source: `builder/` (Flask + waitress + ffmpeg, plain-JS front end). Runs on hal9000 as container `soundboard-builder` from `/portainer/Files/AppData/Config/soundboard-builder/compose.yml`, LAN http://192.168.1.111:8810, Tailscale https://soundboard.tailf9328.ts.net (sidecar `ts-soundboard`). Data in that folder's `data/`. Uses the default bridge network (docker has no free subnets on hal9000).
- **Board side:** code.py reads one `soundboard.json` (all on/off options + what each button does). If it's missing, fall back to file names, then soundboard.txt. Keep file names working.
- **Every feature becomes an on/off option** in the app (dip, fades, hold to loop, pulse, dimming, banks, etc.).
- **Screens** (Board and Simulator were merged into one **Studio** tab with a Play / Edit switch, Dec 20 2026, Ed's request):
  1. Builds: saved builds list; open, copy, download.
  2. Studio, Edit: 4x8 grid; tap a button to set sound (upload or pick from a server folder), type (effect, music, scene, stop, volume, duck, bank), color, volume, label.
  2. Studio, Play: on-screen board that plays the sounds in the browser (close to the board, not exact).
  3. Options: on/off switches for every feature.
  4. Labels: true-size print page with a cut-out frame that sits on the board.
  5. Export: one zip of converted MP3s + soundboard.json to unzip onto CIRCUITPY; a meter warns past the board's 8 MB.
- **Label sizes (Adafruit spec, product 4021 / 3938):** keys 10 x 10 mm, 15 mm center-to-center (5 mm gaps), key grid 120 x 60 mm (two 60 x 60 mm 4x4 keypads; board 120 x 62 mm). Frame holes about 10.5 mm. Text in the 5 mm strips is tiny, so also offer 10 mm caps printable on clear sheets.
- **Server:** its own new container with ffmpeg inside, on a free port, own data folder, opened by a Tailscale link like Ed's other apps. Back things up first. Don't touch protected containers (ubooquity-companion, Ubooquity, caddy). Follow Ed's hal9000 change recipe.
- **Deferred:** icons on labels (text only first); sending files straight to the board (it plugs into Ed's laptop, so download the zip).
- **Find sounds** (Dec 2026): `builder/app/online/` searches Tabletop Audio, Freesound (key in data/settings.json, never returned), Internet Archive, YouTube and SoundCloud (yt-dlp + Deno in the image) and saves into the sound library mounted at /library, with credits.txt. Tabletop Audio needs a tabletopaudio.com Referer. Spec: docs/superpowers/specs/2026-12-20-find-online-design.md.
- Exports name sound files by the sound's own name (`samples/dragon roar.mp3`, `samples/bankN/...` with banks) and write no control/scene .txt files: soundboard.json holds every setting (Ed, Dec 20 2026: so settings change without renaming). One MP3 per sound even when it's on several buttons. Hand-made folders can still use the file-name rules.
- Import (Dec 20 2026, Ed): Builds → Import from board (`builder/app/importer.py`, `POST /api/import`) reads a picked CIRCUITPY folder or zip the way code.py does (json, file names, soundboard.txt), copies sounds into the app library, and makes a build with the new options. Keep importer.py in step with code.py's file-name rules.
- Modes (Dec 20 2026, Ed): each music/effect button has one `mode` (toggle, loop, hold, instant, playlist) plus a per-button `hold_loop` add-on (toggle/instant/playlist; playlist = whole list repeats while held, else plays through once). Separate `fade_in` / `fade_out` per button. Ed wants these per button only: the Hold to loop / Hold to play board-wide switches were removed from the app (code.py keeps HOLD_TO_LOOP / HOLD_TO_PLAY only as defaults for hand-made setups).
- Per button (Dec 20 2026, Ed): `play` once/loop/playlist (music and effects), `order` random/sequence (buttons with 2+ sounds; missing = SHUFFLE), `restart` (press while playing starts over; missing = effects yes, music no; a looping effect always stops on a tap). File-name words: once/loop/playlist, random/inorder, restart/norestart.

- SoundPads (Dec 21 2026, Ed): `builder/app/online/soundpad.py` + `/api/soundpads` make a build from a Tabletop Audio SoundPad (page = labels/groups/loop/gain, script = files and "audioSprite" takes). Ed's layout: buttons 28-32 = Stop, Vol -, Vol +, Hold to dip, Bank; spare buttons get scenes. Per-build `export.bitrate` (128/96/64); the exporter writes one MP3 per sound for the whole build (bank 2 may use bank1/ files). Scene random sounds: one "every … s" box (blank = 20-60).

## Not tested yet
All code.py logic was tested only with stand-in (fake) board modules in Python, never on the real NeoTrellis M4. Watch for: stutter with 3 MP3 voices (set EFFECT_VOICES = 1), memory, `MixerVoice.loop` setter on Ed's CircuitPython version (code falls back to restarting the sound as a loop), and the .bat on real Windows.

## Open items
- `soundboard-fixes` is not merged into `main` yet; ask Ed before merging.
- `welcome.mp3`: code looks for it in the CIRCUITPY root. The repo only has `welcome.wav`, so there's no intro until Ed adds a welcome.mp3 there.
- Ed's CircuitPython version is unknown (see boot_out.txt); mono needs 10+.
