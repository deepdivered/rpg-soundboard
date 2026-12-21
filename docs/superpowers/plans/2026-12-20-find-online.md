# Find Sounds Online Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let Ed search Tabletop Audio, Freesound, Internet Archive, YouTube and SoundCloud from the builder app, play a sample, and save chosen sounds into his sorted library (and onto the button being edited).

**Architecture:** A new `online` package in the Flask app holds one small module per source, all returning one shared result shape, plus a save module that downloads (or converts) into the library with a credits line. New `/api/online/*` routes expose search, server-made samples, saving (background job + polling) and settings. The plain-JS front end gets a "Find online" picker tab and a "Find sounds" screen sharing one component.

**Tech Stack:** Python 3.13 stdlib (`urllib`, `json`, `html.parser`, `subprocess`, `threading`), Flask 3.1.3 + waitress, ffmpeg (already in image), yt-dlp (new, pinned + updatable), plain JS. Tests: stdlib `unittest`, run on the host (`python3` there has Flask).

**Spec:** `docs/superpowers/specs/2026-12-20-find-online-design.md`

## Global Constraints

- Library mount in the container: `/library` (rw), host path `/srv/mergerfs/storage/storage/media/Library/rpg's/gm resources/sounds`; added to `SOUND_ROOTS` as `Sound library=/library`.
- New folders: mode 2775; new files: mode 664 (container runs as uid 1000 = deepdivered, group users via setgid dirs).
- Settings types offered: `Music, Ambience, Effects, Creatures, Voices, Scene packs`; settings list = the library's real top folders (skip names starting with `_` or `.`).
- File name: `<title> - <source>.<ext>`, Windows-illegal characters `\/:*?"<>|` and control characters removed, max 100 characters before the extension; clash with different content → ` (2)`, ` (3)`…; same content (same size + same source id in credits) → "already in your library".
- `credits.txt` line: `<title> | <source> | <creator> | <license> | <page URL> | saved <YYYY-MM-DD>`.
- Size guard: refuse a save over 300 MB or longer than 3 hours.
- Saved format MP3. Source MP3 kept as is; anything else → ffmpeg `-b:a 192k`, stereo kept, original sample rate.
- Server downloads only from hosts: `sounds.tabletopaudio.com`, `tabletopaudio.com`, `freesound.org`, `cdn.freesound.org`, `archive.org`, `*.archive.org`. yt-dlp is only given URLs built from a result id: `https://www.youtube.com/watch?v=<id>` (id matches `^[A-Za-z0-9_-]{11}$`), `https://soundcloud.com/<user>/<track>` (each part matches `^[A-Za-z0-9_-]+$`).
- Freesound key lives in `/data/settings.json` (mode 600); never returned by any route (only `freesound_key_set: true/false`), never logged.
- Up to 20 results per source per page; result cache 10 minutes per (source, query, free, page).
- Tabletop Audio page read at most once a day, cached in `/data/cache/tta.json`.
- Source names shown to Ed: `Tabletop Audio`, `Freesound`, `Internet Archive`, `YouTube`, `SoundCloud`.
- Image tag `soundboard-builder:1.1.0`; keep `1.0.0` for undo.

## Review Focus

- A source that is down, slow (>15 s) or changed its page → that source shows "can't reach <name> right now", the others still show. (Task 6 test `test_search_one_source_fails`.)
- Titles with `/`, `:`, `?`, emoji, 300 characters, or only illegal characters → a valid file name (fallback `sound`). (Task 1 `test_clean_name_*`.)
- Saving the same result twice, or two different results with the same title → second says already saved / gets ` (2)`; nothing is overwritten. (Task 1 `test_unique_path_*`, Task 6 `test_save_twice`.)
- Missing or wrong Freesound key → Freesound shows "add your free key" / "key not accepted", other sources unaffected. (Task 3 `test_no_key`, `test_bad_key`.)
- YouTube video unavailable / age-restricted / a 6-hour mix → plain message, no partial file left in the library. (Task 5 `test_save_refuses_long`, Task 6 `test_failed_save_leaves_nothing`.)

---

### Task 1: Shared result shape and save helpers

**Files:**
- Create: `builder/app/online/__init__.py` (empty), `builder/app/online/common.py`
- Test: `builder/tests/test_online_common.py`

**Interfaces:**
- Produces:
  - `Result` = plain dict with keys `source, id, title, creator, duration (float|None), license, license_url, page_url, sample_url (str|None), sample_kind ("audio"|"youtube"|"server"), ext, free (bool)`; `make_result(**kw) -> dict` fills missing keys with `None`/defaults.
  - `clean_name(title: str, source: str, ext: str) -> str`
  - `unique_path(folder: str, name: str) -> str`
  - `credits_line(r: dict, today: str) -> str`; `append_credits(folder: str, r: dict, today: str) -> None`
  - `host_allowed(url: str) -> bool`
  - `library_folders(root: str) -> dict` → `{"settings": [...], "types": [...]}`
  - `make_dirs(path: str) -> None` (mkdir -p with 2775 on each new dir)
  - `http_get(url: str, timeout=15, headers=None) -> bytes` (urllib, User-Agent `soundboard-builder/1.1 (private home use)`, raises `SourceError(msg)` on failure)
  - `class SourceError(Exception)`

- [ ] **Step 1: Write the failing tests** — `test_clean_name_removes_illegal` (`clean_name('Tavern: "Brawl"/2?', 'Tabletop Audio', 'mp3') == 'Tavern Brawl2 - Tabletop Audio.mp3'`), `test_clean_name_long` (300-char title → stem ≤ 100 chars), `test_clean_name_empty` (`'???'` → `'sound - YouTube.mp3'`), `test_unique_path_adds_number` (existing `a.mp3` → `a (2).mp3`, then `a (3).mp3`), `test_credits_line` (exact format above with `saved 2026-12-20`), `test_host_allowed` (True for `https://cdn.freesound.org/x.mp3`, `https://ia800.us.archive.org/f`, `https://sounds.tabletopaudio.com/1_a.mp3`; False for `http://192.168.1.111/`, `https://evil.com/archive.org`, `file:///etc/passwd`), `test_library_folders` (tmp dir with `Fantasy/`, `Horror/`, `_x/`, `a.txt` → settings `['Fantasy','Horror']`, types = the six).
- [ ] **Step 2: Run, expect failures** — `cd builder && python3 -m unittest tests.test_online_common -v` → ImportError.
- [ ] **Step 3: Implement** `common.py` with the interfaces above. `host_allowed` parses with `urllib.parse`, scheme must be https, host must equal an allowed host or end with `.archive.org`/`.freesound.org`.
- [ ] **Step 4: Run, expect pass.**
- [ ] **Step 5: Commit** — `git add builder/app/online builder/tests/test_online_common.py && git commit -m "Online sounds: shared result shape and save helpers"`

### Task 2: Tabletop Audio source

**Files:**
- Create: `builder/app/online/tta.py`, `builder/tests/fixtures/tta_page.html`, `builder/tests/fixtures/tta_player.js`
- Test: `builder/tests/test_online_tta.py`

**Interfaces:**
- Consumes: `make_result`, `http_get`, `SourceError` (Task 1).
- Produces: `parse(page_html: str, player_js: str) -> list[dict]` (catalog entries `{num, title, tags: [str], mp3}`); `catalog(cache_dir: str, now: float) -> list[dict]` (fetch + parse at most once per 24 h, else read `tta.json`; on fetch failure use stale cache if any, else raise `SourceError`); `search(cache_dir, q: str, page: int) -> list[Result]`.

- [ ] **Step 1: Save fixtures** — `curl -sL https://tabletopaudio.com/` and the player script named in its `<script src="bootstrap/js/tta4XFADE4_min.js…">` tag; trim to the first 5 track cards and the `SongList` assignment, keep structure.
- [ ] **Step 2: Write failing tests** — `test_parse_songlist` (entry 1 = title `The Inner Core`, mp3 `https://sounds.tabletopaudio.com/1_The_Inner_Core.mp3`), `test_parse_tags` (an entry has its card's genre tags, e.g. contains `Fantasy` when the card shows it), `test_search_matches_title_and_tags` (`'inner'` → The Inner Core; result `source='Tabletop Audio'`, `license='CC BY-NC-ND 4.0'`, `free=True`, `sample_kind='audio'`, `sample_url` = mp3), `test_catalog_uses_cache_within_a_day` (second call with `now+3600` makes no fetch: patch `http_get` and count), `test_catalog_stale_cache_on_failure`.
- [ ] **Step 3: Run, expect failures.**
- [ ] **Step 4: Implement** `tta.py`. Player script: regex the `SongList={…}` object (`song_N:{title:"…",artist:i,mp3:e+"…"}`, base URL from `var e="https://sounds.tabletopaudio.com/"`). Page: map `data-track="song_N"` cards to their visible tag/genre text with `html.parser`. Search = every query word (lowercase) found in title + tags.
- [ ] **Step 5: Run, expect pass. Commit** — `"Online sounds: Tabletop Audio source"`

### Task 3: Freesound source and settings store

**Files:**
- Create: `builder/app/online/freesound.py`, `builder/app/online/settings.py`, `builder/tests/fixtures/freesound_search.json`
- Test: `builder/tests/test_online_freesound.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `settings.load(data_dir) -> dict`, `settings.save(data_dir, d: dict) -> None` (file `settings.json`, chmod 600), `settings.public(d) -> dict` (`{"freesound_key_set": bool, "ytdlp_version": str|None}`); `freesound.search(key: str|None, q: str, free_only: bool, page: int) -> list[Result]`; `freesound.KEY_MISSING = "add your free Freesound key"`.

- [ ] **Step 1: Write fixture** from the API v2 docs' search response shape: `results[]` with `id, name, username, license, duration, previews{"preview-hq-mp3"}, url`.
- [ ] **Step 2: Failing tests** — `test_search_maps_fields` (license URL `http://creativecommons.org/publicdomain/zero/1.0/` → `license='CC0'`, `free=True`, `sample_url` = preview-hq-mp3, `ext='mp3'`, `page_url` = `url`); `test_free_only_filter` (request URL contains `filter=license:(` with `"Creative Commons 0"`, `"Attribution"`, `"Attribution NonCommercial"`; patch `http_get`, inspect URL); `test_no_key` (`key=None` → raises `SourceError(KEY_MISSING)`, no request made); `test_bad_key` (HTTP 401 → `SourceError("Freesound key not accepted")`); `test_key_not_in_public` (`settings.public({'freesound_key':'abc'})` has no `'abc'` anywhere); `test_settings_file_mode_600`.
- [ ] **Step 3: Run, expect failures. Step 4: Implement** — endpoint `https://freesound.org/apiv2/search/text/`, params `query, page, page_size=20, fields=id,name,username,license,duration,previews,url`, header `Authorization: Token <key>`. License names: CC0, CC BY, CC BY-NC, Sampling+ (from URL).
- [ ] **Step 5: Run, expect pass. Commit** — `"Online sounds: Freesound source and settings"`

### Task 4: Internet Archive source

**Files:**
- Create: `builder/app/online/archive.py`, `builder/tests/fixtures/ia_search.json`, `builder/tests/fixtures/ia_metadata.json`
- Test: `builder/tests/test_online_archive.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `search(q: str, free_only: bool, page: int) -> list[Result]` (one result per item, `sample_kind=None`, extra key `item=True`); `files(identifier: str) -> list[Result]` (audio files in the item: `.mp3 .ogg .flac .wav`, prefer the `.mp3` derivative when both exist; `sample_url` = `https://archive.org/download/<id>/<file>`; `id` = `<identifier>/<file>`).

- [ ] **Step 1: Save fixtures** live: `https://archive.org/advancedsearch.php?q=tavern+AND+mediatype:audio&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=licenseurl&rows=5&output=json` and `https://archive.org/metadata/<one identifier>`.
- [ ] **Step 2: Failing tests** — `test_search_query` (free_only → query contains `licenseurl:*creativecommons*`; page 2 → `page=2`); `test_search_maps_item`; `test_files_prefers_mp3`; `test_files_skips_non_audio`; `test_file_duration` (from `length` field, `"3:05"` → 185.0 and `"185.4"` → 185.4).
- [ ] **Step 3: Run, expect failures. Step 4: Implement. Step 5: Run, expect pass. Commit** — `"Online sounds: Internet Archive source"`

### Task 5: YouTube and SoundCloud via yt-dlp

**Files:**
- Create: `builder/app/online/ytdlp.py`, `builder/tests/fixtures/yt_flat.json`, `builder/tests/fixtures/sc_flat.json`
- Test: `builder/tests/test_online_ytdlp.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `binary(data_dir) -> list[str]` (command prefix: newer copy under `<data>/tools/yt-dlp` via `python -m yt_dlp` with `PYTHONPATH`, else the image's `yt-dlp`); `search(data_dir, site: "youtube"|"soundcloud", q: str, page: int) -> list[Result]`; `page_url(site, id) -> str` (validates id, raises `SourceError("bad id")`); `info(data_dir, site, id) -> dict` (`license`, `duration`, `embeddable`); `sample_stream(data_dir, site, id) -> subprocess.Popen` (yt-dlp `-o - -f bestaudio` piped into ffmpeg `-f mp3 -b:a 128k pipe:1`); `download(data_dir, site, id, dest_mp3: str, progress: callable) -> None`; `update(data_dir) -> str` (pip install `--target <data>/tools/yt-dlp -U yt-dlp`, returns version).

- [ ] **Step 1: Save fixtures** — output of `yt-dlp --flat-playlist -J "ytsearch5:tavern ambience"` and `"scsearch5:tavern ambience"` (run once in the built 1.1.0 image or a venv).
- [ ] **Step 2: Failing tests** — `test_search_command` (patch `subprocess.run`, assert args contain `--flat-playlist`, `-J`, `ytsearch20:tavern` for page 1 and `ytsearch40:` with results 21-40 kept for page 2); `test_search_maps_youtube` (`sample_kind='youtube'`, `page_url` built from id, `license='unknown'`, `free=False`); `test_search_maps_soundcloud` (`sample_kind='server'`); `test_page_url_rejects_bad_id` (`'abc;rm -rf /'` → SourceError); `test_save_refuses_long` (`info` duration 3 h + 1 s → `download` raises `SourceError` containing `"longer than 3 hours"` before running yt-dlp); `test_license_badge` (info license `"Creative Commons Attribution license (reuse allowed)"` → `license='CC BY'`, `free=True`).
- [ ] **Step 3: Run, expect failures. Step 4: Implement.** All subprocess calls use argument lists (no shell), timeout 60 s for search/info.
- [ ] **Step 5: Run, expect pass. Commit** — `"Online sounds: YouTube and SoundCloud via yt-dlp"`

### Task 6: Save jobs and API routes

**Files:**
- Create: `builder/app/online/save.py`
- Modify: `builder/app/server.py` (routes + `Sound library` root comes from env, no code change for roots)
- Test: `builder/tests/test_online_routes.py` (Flask test client; sources patched)

**Interfaces:**
- Consumes: Tasks 1-5.
- Produces (HTTP):
  - `GET /api/online/search?q=&sources=tta,freesound,archive,youtube,soundcloud&free=0|1&page=1` → `{"results": {source: [Result]}, "errors": {source: message}}`
  - `GET /api/online/archive-files?id=<identifier>` → `[Result]`
  - `GET /api/online/sample-audio?source=youtube|soundcloud&id=` → streamed `audio/mpeg`; process killed when the client disconnects
  - `GET /api/online/info?source=youtube|soundcloud&id=` → `{license, free, duration, embeddable}`
  - `POST /api/online/save` JSON `{result, setting, type, subfolder}` → `{"job": id}`; `GET /api/online/job/<id>` → `{state: "running"|"done"|"error", percent, message, saved: {src, name, duration, path}|null, existing: bool}`
  - `GET /api/online/settings` → `settings.public`; `PUT /api/online/settings` JSON `{freesound_key: str|null}`; `POST /api/online/update-ytdlp` → `{version}`
  - `GET /api/library-folders` → `library_folders("/library")`
- `save.start(job_store, result, target_dir) -> str` runs in a thread: size/duration guard → download to `<target>/.part-<job>` (urllib with `host_allowed` check for direct sources, `ytdlp.download` for yt sources) → ffmpeg to MP3 if `ext != "mp3"` → `unique_path` → rename → chmod 664 → `append_credits`. Any failure removes the `.part` file.
- `saved.src` = `"dir:Sound library/<path relative to /library>"`.

- [ ] **Step 1: Failing tests** — `test_search_one_source_fails` (tta raises SourceError → response has freesound results and `errors["tta"]`); `test_search_timeout` (a source sleeping past 15 s is cut off and reported, total response < 17 s; run sources in a thread pool); `test_save_flow` (fake download writes bytes → job `done`, file `Fantasy/Ambience/X - Tabletop Audio.mp3` exists with mode 664, credits line appended); `test_save_twice` (same result again → `existing: true`, no second file); `test_save_rejects_bad_target` (`setting='../etc'` → 400); `test_failed_save_leaves_nothing` (download raises → job `error`, target folder has no `.part-*`); `test_settings_never_returns_key`; `test_sample_audio_rejects_other_sources` (`source=tta` → 400).
- [ ] **Step 2: Run, expect failures. Step 3: Implement** `save.py` and routes. `setting` must be an existing top folder of `/library` (or the six types for `type`), `subfolder` cleaned with `clean_name`-style rules (no `/`, no `..`).
- [ ] **Step 4: Run all tests** — `cd builder && python3 -m unittest discover -s tests -p 'test_*.py' -v` → all pass.
- [ ] **Step 5: Commit** — `"Online sounds: save jobs and API routes"`

### Task 7: Front end — Find online tab and Find sounds screen

**Files:**
- Modify: `builder/app/static/index.html` (nav button `data-tab="find"` labelled `Find sounds`; `<section id="tab-find">`; picker button `data-ptab="online"` labelled `Find online`; `#ptab-online` container), `builder/app/static/app.js`, `builder/app/static/style.css`

**Interfaces:**
- Consumes: Task 6 routes; existing `h`, `api`, `jpost`, `picked`, `secs`, `showPTab`.
- Produces: `FindOnline(container: HTMLElement, opts: {useHere: bool}) -> {open()}` used by both the picker tab (`useHere: true`) and the screen (`useHere: false`).

- [ ] **Step 1: Build the component** to the spec's sketch: search box + Search on Enter; five source tick boxes (Freesound greyed with "add your free key" when `freesound_key_set` false); Show all / only free; results grouped per source with ▶, title, source, `secs(duration)`, license badge (green when `free`), Save; per-source error line; "More results"; Internet Archive item rows expand to their files; "Save to" setting/type selects + subfolder input (from `/api/library-folders`, last choice kept in `localStorage`); "also use it here" tick box only when `useHere`.
- [ ] **Step 2: Sample playback** — one shared `Audio` element; `sample_kind` `audio` → play `sample_url`; `youtube` → show `https://www.youtube-nocookie.com/embed/<id>?autoplay=1` iframe in a small box, and on `info.embeddable === false` fall back to `server`; `server` → play `/api/online/sample-audio?source=&id=`. Pressing another ▶ or closing stops the previous.
- [ ] **Step 3: Save** — POST, poll job every 700 ms, show percent then "Saved to …" or the error; when `existing`, show "already in your library" with a "Use it" button; when "also use it here" is ticked call `picked([{src, name, duration}])`.
- [ ] **Step 4: Sources box** on the Find sounds screen: Freesound key input (shown as `••••` once set, Replace / Remove), "Update YouTube tool" button showing the version.
- [ ] **Step 5: Check by hand** in the running dev server (`cd builder/app && DATA_DIR=/tmp/claude-1001/s/357904396929/scratchpad/devdata BOARD_DIR="../../soundboard/NeoTrellis M4" SOUND_ROOTS="Sound library=/tmp/claude-1001/s/357904396929/scratchpad/devlib" python3 server.py` on a free port): search "tavern" with Tabletop Audio and Internet Archive, ▶ plays, Save writes into the dev library, picker "also use it here" fills the button. `node --check builder/app/static/app.js` passes.
- [ ] **Step 6: Commit** — `"Online sounds: Find online tab and Find sounds screen"`

### Task 8: Image, compose and deploy

**Files:**
- Modify: `builder/requirements.txt` (add `yt-dlp==<latest at build time>`), `builder/Dockerfile` (install requirements; add deno only if `yt-dlp` warns it needs a JS runtime for YouTube during the smoke test), `/portainer/Files/AppData/Config/soundboard-builder/compose.yml` (image `soundboard-builder:1.1.0`; volume `"/srv/mergerfs/storage/storage/media/Library/rpg's/gm resources/sounds:/library"`; `SOUND_ROOTS: "Sound folder=/data/sound-folder;Repo samples=/board/samples;Sound library=/library"`), `builder/compose.example.yml` (same), `builder/README.md` (Find sounds section, sources and licenses, Freesound key how-to, Update YouTube tool), `CLAUDE.md` (online sources line)

- [ ] **Step 1: Back up** — tag current image `soundboard-builder:1.0.0-before-findonline`, copy `compose.yml` to `/portainer/Files/AppData/Config/hal9000-ops/backups/soundboard-builder-compose-<timestamp>.yml`, write undo lines to a new `hal9000-ops/tmp/cc/<id>/undo.txt`.
- [ ] **Step 2: Build and start** — `docker compose -f /portainer/Files/AppData/Config/soundboard-builder/compose.yml up -d --build soundboard-builder`; expect healthy within 60 s.
- [ ] **Step 3: Smoke test live** (LAN URL): search `tavern` returns Tabletop Audio, Internet Archive, YouTube and SoundCloud results; one sample plays per kind (direct, YouTube embed, server stream); save one Tabletop Audio track into `Fantasy/Ambience/_test`; file mode 664, folder 2775, credits line present; then move the test folder to the backup folder (not delete).
- [ ] **Step 4: Commit and push** — `git add builder docs CLAUDE.md && git commit -m "Find sounds online: deploy (image 1.1.0, library mount)"`; push `soundboard-fixes` after Ed's OK.
