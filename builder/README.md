# Soundboard builder

A small web app (on hal9000) to set up the NeoTrellis M4 soundboard without renaming files.

- LAN: http://192.168.1.111:8810
- Tailscale: https://soundboard.tailf9328.ts.net

## Screens

1. **Builds** – saved builds. Open, copy, rename, delete (moved to `data/trash`), download the zip.
2. **Studio** – the 4 x 8 grid with a **▶ Play / ✏️ Edit** switch at the top.
   - **Edit:** bank tabs (up to 3). Click a button to set its type (effect, music, scene, stop, volume
     up/down, push-to-duck, bank), label, color, volume, loop / hold, the fade tick box (**Fade in / out** on music,
     **Fade out when stopped** on effects, which always start at once), and its sounds.
     The fade tick box starts out matching the Fades option; untick it and that button starts and stops instantly. Sounds come from an
     upload, from earlier uploads, from a folder on the server, or **Find online** (see Find sounds). Several sounds on an effect = a random
     one each press; on music = a playlist. Drag a button onto another to swap them.
   - **Play:** the board in the browser, playing the converted sounds. Close to the board, not exact.
     It follows the play mode, per-button fades and both light shows. **Reset** powers the board off and on
     (welcome sound and welcome show; a press only skips them). **✨ Preview light show** starts the idle
     show now; a press stops it and plays that button. The idle show also starts by itself after the idle minutes.
3. **Find sounds** – search Tabletop Audio, Freesound, Internet Archive, YouTube and SoundCloud at once.
   ▶ plays a sample (straight from the site, a YouTube player, or streamed through the server; on an Internet
   Archive collection it plays the first sound inside, and **📂 Files** lists them all). YouTube searches get
   the word "sound" added and SoundCloud searches "sound effect", unless the search already says sound, music,
   ambience, sfx and the like. Internet Archive only shows items tagged as sound effects, ambience or field
   recordings (otherwise it is mostly podcasts and albums);
   **📚 Browse Tabletop Audio** (under the search box) lists its whole collection, newest first, with
   Setting (Fantasy, Horror, Sci-Fi…) and Kind buttons to narrow it. Tabletop Audio tags most tracks both
   Ambience and Music, so the kinds come from the mix: Ambience only, Ambience + light music (its "Minimal
   music" tag), Ambience + music, Music only. Each button's count follows the other choice.
   **💾 Save** puts it where the **Save to** bar points (Setting, Type, and a Folder: one already there, or
   **➕ New folder…**); **Save as…** asks for a place for just that sound. Either way it goes into the sound
   library as an MP3
   named `<title> - <source>.mp3` and adds a line to that folder's `credits.txt`
   (title, source, creator, license, page link, date). Saves over 300 MB or 3 hours are refused; one save runs
   at a time. **Only free** shows CC0 / CC BY / CC BY-NC and Tabletop Audio (free for home games, credit them);
   YouTube and SoundCloud rarely list a license, so they mostly show under **Show all** – check the
   rights yourself before sharing anything. The same search is the **Find online** tab of the sound picker, with
   **also use it here** to put the saved sound on the button.
   - **Sources box:** Freesound needs a free API key: make an account at freesound.org, then
     freesound.org/apiv2/apply, and paste the "Client secret/Api key" here. It is stored only on the server
     (`data/settings.json`) and never shown again. **Update YouTube tool** gets the newest yt-dlp when
     YouTube or SoundCloud stop working.
4. **Options** – **How sounds play** (play mode: layer or classic, and the Fades default), **Lights**
   (welcome show, idle show and its minutes, which light effects to use, pulse, dim when idle, and a
   **Preview light show** button), an on/off switch for every other feature, all levels and timings, default colors, the welcome
   sound, the board's CircuitPython version (sets mono/stereo and libraries), and whether the zip includes the board program.
5. **Labels** – true-size print page: a cut-out frame (15 mm pitch, 10.5 mm holes, 120 x 60 mm key grid)
   with each label under its hole, and an optional 10 mm caps sheet (text only). **Save PDF** (Letter or
   A4) writes an exact-size vector PDF; print it at 100 % / Actual size and check the 100 mm ruler.
   Mirror caps mirrors the text too, for printing on the back of a clear sheet.
6. **Export** – converts every sound to 22050 Hz 128 kbps MP3 (mono, or stereo for CircuitPython < 10)
   and makes one zip: `soundboard.json`, `samples/…`, optional `welcome.mp3`, and (optional)
   `code.py`, `color_names.py`, `lib/`. Warns past the board's 8 MB. The **CircuitPython on your board**
   choice in Options (10-11, 8-9 or 7) sets mono or stereo and which `lib/` goes in the zip.

## Builds from a Tabletop Audio SoundPad

**Builds → 🎲 From a SoundPad** lists Tabletop Audio's 34 SoundPads (Tavern, Dungeon, Dark Forest, Combat…).
Pick one and **Make the build**: the app saves the pad's sounds into the sound library
(`<setting>/Scene packs/Tabletop Audio - <pad>/`, with credits.txt; CC BY-NC-ND, personal use) and lays them out:

- Backgrounds first (loop), then music, then characters and events (one press = one play). A pad sound with
  4 takes (the site's "X4") becomes one button that plays a different take each press.
- Buttons 28-32 on every bank: **Stop all, Vol -, Vol +, Hold to dip, Bank**. Pads with more than 28 sounds
  get a second bank; a pad with 28 or fewer uses button 32 for a sound and has no Bank button.
- Spare buttons on the last bank get up to 4 **scenes**: a background + a music loop + an event that comes
  back now and then.
- Sound quality is set so the build fits the board with room to spare (Options → Export → **Sound quality**:
  128, 96 or 64 kbps; at the board's 22 kHz, 64 still sounds clear).

Making the same pad again reuses the sounds already saved.

## Import what's on your board

**Builds → 📥 Import from board** makes a new build from a board's files: its sounds, colors and which
button does what. On a computer, plug the board in and pick the **CIRCUITPY** drive; on a phone, pick a zip
of it. The app reads the board the same way the board does (soundboard.json, else numbered file names, else
the old soundboard.txt), copies the sounds into the app, and turns old behaviors into the new button
settings (a "...loop" music file becomes Play: Loop). The new build starts with all the current options.
Sounds a list names but that aren't on the board are left out and listed.

## Install it as an app

On your phone, open the https link (https://soundboard.tailf9328.ts.net) in Brave or Chrome, open the menu
(⋮) and pick **Install app** or **Add to Home screen**. It then opens full screen with its own icon,
like any app. It needs the https link: the LAN http address can't be installed. The app still needs
hal9000 to work; offline it only shows the page.

## soundboard.json

`code.py` reads it from the CIRCUITPY root. If it's missing or broken the board falls back to the
file-name rules, then `soundboard.txt`. Exported sound files keep their own names (`samples/dragon
roar.mp3`) and every setting is in the json, so an exported zip needs its `soundboard.json`.

```json
{
 "format": 1, "name": "Game night",
 "options":  {"music_dip": true, "fades": true, "hold_to_loop": true, "hold_to_play": true,
              "shuffle": true, "playlists": true, "scene_random": true, "banks": true,
              "pulse": true, "idle_dim": true, "welcome": true, "blink_bad": true,
              "welcome_show": true, "idle_show": true, "play_mode": "layer",
              "show_effects": ["swirl", "rainbow", "sparkle", "wipe", "breathe"]},
 "settings": {"music_level": 0.5, "effect_level": 1.0, "duck_share": 0.4, "master_start": 0.8,
              "master_step": 0.1, "talk_share": 0.15, "fade_step": 0.01, "hold_time": 0.6,
              "release_fade": 0.05, "effect_voices": 2, "brightness": 0.1, "idle_minutes": 10,
              "idle_brightness": 0.02},
 "colors":   {"effect": "ORANGE", "music": "PURPLE", "scene": "GREEN", "stop": "RED",
              "volume": "TEAL", "duck": "SKY", "playing": "WHITE", "loop": "YELLOW",
              "bad_file": "RED", "bank": ["GREEN", "BLUE", "PINK"], "intro_swirl": ["RED", "GREEN", "BLUE"]},
 "banks": [
  {"buttons": [
    {"button": 1, "type": "effect", "label": "Dragon", "color": "RED", "volume": 80, "hold": false,
     "files": ["01 dragon vol80 RED.mp3"]},
    {"button": 9, "type": "music", "label": "Tavern", "loop": true, "fade": false,
     "files": ["09 bgm_tavern loop nofade.mp3"]},
    {"button": 17, "type": "scene", "label": "Storm", "color": "#123456", "sounds": [
      {"file": "rain.mp3", "volume": 40, "mode": "loop"},
      {"file": "thunder.mp3", "volume": 90, "mode": "random", "min": 20, "max": 60}]},
      (a random sound waits min-max seconds between plays; in the app type it in the "every … s" box:
       blank = 20-60, "5" = every 5 s, "1-3" = every 1 to 3 s)
    {"button": 32, "type": "stop"}
  ]}
 ]
}
```

- File paths are inside `/samples` (with several banks the app uses `bank1/`, `bank2/`, `bank3/`).
- Colors: a name from `color_names.py` or `#rrggbb`. Missing values use the defaults in `code.py`.
- Types: `effect`, `music`, `scene`, `stop`, `volup`, `voldown`, `duck`, `bank`.
- `play_mode`: `"layer"` (default: every button plays on top, up to 1 + `effect_voices` sounds, the
  oldest fades out quickly to make room) or `"classic"` (one music voice that crossfades, effects on top).
- `fade` on an effect or music button: `true` / `false`. Written only when the button differs from the
  `fades` option; missing = follow `fades`. File-name fallback: the words `nofade` / `fade`.
- `mode` on an effect or music button: `toggle` (click start / click stop), `loop`, `hold` (hold to play),
  `instant` (every press starts over) or `playlist` (its sounds once through). It sets `play`, `restart` and
  `hold` for the board; the app writes those too. File-name words: `toggle`, `instant` (and once / loop /
  playlist / hold as before).
- `hold_same` (`true` only): a hold-to-play button with several sounds repeats the same one while held.
  Missing: it goes on to the next one (in its order). One sound always repeats while held. File-name words:
  `holdsame` / `holdnext`.
- `hold_loop` (`true` / `false`): the hold-to-loop add-on, for toggle, instant and playlist. Held, the sound
  keeps repeating (a playlist: the whole list goes round) until tapped. Missing: effects yes, music no.
  File-name words: `holdloop` / `noholdloop`. A playlist with a `mode` plays through once unless held;
  older music playlists with no `play` go on and on.
- `fade_in` / `fade_out` on an effect or music button: `true` / `false`, each on its own (both, one or
  neither). They win over `fade`. Missing: music fades in, effects start at once; both fade out; all follow
  `fades`. File-name words: `fadein` / `nofadein`, `fadeout` / `nofadeout`.
- `play` on an effect or music button: `"once"` (normal), `"loop"` or `"playlist"` (all its files one
  after another; needs 2+ files). Missing = the old rules (music: `loop`, or a playlist when it has several
  files; effects: once). File-name fallback: the words `once` / `loop` / `playlist`.
- `order`: `"random"` or `"sequence"` for a button with several files (next press and next playlist track).
  Missing = the `shuffle` option. File-name fallback: `random` / `inorder`.
- `restart`: `true` = a press while it plays starts it over; `false` = stops it. Missing = effects start
  over, music stops. A looping effect always stops on a tap. File-name fallback: `restart` / `norestart`.
- `welcome_show`: light show at power-on while `welcome.mp3` plays (about 5 s without it); a press only
  skips it. `idle_show`: light show after `idle_minutes` with no presses while nothing plays; a press
  stops it and does its job; replaces `idle_dim`. `show_effects`: which of `swirl`, `rainbow`, `sparkle`,
  `wipe`, `breathe` the shows use (about 8 s each); unknown names are ignored, none = `swirl`.

## Server layout (hal9000)

`/portainer/Files/AppData/Config/soundboard-builder/`
- `compose.yml` – the app container `soundboard-builder` (image `soundboard-builder:1.1.0` with ffmpeg, yt-dlp and Deno, built from
  `repo/builder`; `1.0.0-before-findonline` kept for undo). The sound library
  `/srv/mergerfs/storage/storage/media/Library/rpg's/gm resources/sounds` is mounted read-write at `/library` (the app runs as uid 1000 with the extra group `users`, so new
  folders keep the shared group)
  ("Sound library" in the picker; Find sounds saves there) and the Tailscale sidecar `ts-soundboard` (reuses the app-names key file).
- `repo/` – this git clone (branch `soundboard-fixes`). The board files are mounted read-only into the app.
- `data/` – `builds/`, `library/` (uploads), `cache/` (converted MP3s), `exports/`, `trash/`,
  `sound-folder/` (drop your own sounds here to pick them in the app).

Update after a `git pull`: `sudo docker compose -f compose.yml up -d --build soundboard-builder`.

## Tests

`tests/board_sim.py` runs the board's `code.py` on a normal computer with stand-in board modules and
reports which setup it used, every button, and what played:

    python3 builder/tests/board_sim.py <unzipped export folder> --cp 10 --press "2:1,3:9,5:17:hold"

The report also lists when each voice stopped, the level each sound started at, and every message the
board printed with its time ("Light show on" / "off"). `--welcome-seconds` sets how long a fake
welcome.mp3 plays. `tests/test_board_play_modes.py` uses it for play modes, fades, light shows and
the welcome skip; `tests/test_board_options_export.py` checks boardspec and the exporter.
Run everything with `cd builder && python3 -m unittest discover -s tests -p 'test_*.py'`.
