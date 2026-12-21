# Find sounds online (soundboard builder) — design

Date: 2026-12-20. Status: reviewed by a builder check; for Ed's approval.

## Intent

Ed wants to grow his RPG sound library and fill soundboard buttons without leaving the builder app:
type a search, hear a sample in the browser, and only then save the ones he likes. Nothing is
downloaded in bulk or in advance. Saved sounds land in his sorted sounds library on the server
(setting-first layout: `Fantasy/`, `Horror/`, `Sci-fi/`, `Pirate & Nautical/`, `Modern/`,
`Any setting/`, each with `Music/ Ambience/ Effects/ Creatures/ Voices/ Scene packs/`) and, when
he is picking a sound for a button, also go on that button.

## Goals

- Search five sources from one search box: Tabletop Audio, Freesound, Internet Archive, YouTube,
  SoundCloud. Each can be switched on or off per search.
- Play a sample of any result in the browser before saving. Playing a sample stores nothing.
- Save one result at a time into the library folder Ed picks (setting + type, optional subfolder),
  with a `credits.txt` line recording source, title, creator, license and link.
- When the search was opened from a button's sound picker: a tick box "also use it here" puts the
  saved sound on that button (or scene line / welcome sound — whatever opened the picker).
- The sorted library becomes pickable in the app ("Sound library" in the Server folder tab).

## Non-goals

- Bulk or background downloading, mirroring a whole site, scheduled syncing.
- Freesound "original file" downloads (needs a daily OAuth login). We save Freesound's
  high-quality preview MP3 (about 128 kbps), which is more than the board needs (22 kHz mono).
- Editing, trimming or tagging audio. Moving/renaming files in the library (Ed uses the file share).
- Sending files to the board.

## Anti-goals (failure even if it works)

- Ed has to type commands, edit config files or restart containers to use it. (Exception: the
  one-time setup Claude does.)
- The Freesound key or any secret is shown in the page, logs, or command output.
- The app fetches arbitrary URLs a page hands it (the server only downloads from the sources'
  own hosts).
- Saving silently overwrites a file in the library.

## Constraints

- App: Flask + waitress in container `soundboard-builder` (Python 3.13, ffmpeg inside), plain-JS
  front end (`builder/app/static/app.js`). Runs as uid 1000 = `deepdivered`. The library tree is
  `deepdivered:users`, folders 2775, files 664 (the Dec 20 reorganize left 466 folders owned by
  `claude-code` 2755; fixed the same day, list kept in the backup folder), so the app can write.
  New folders the app makes use the same owner and 2775 / files 664.
- Library on the host: `/srv/mergerfs/storage/storage/media/Library/rpg's/gm resources/sounds`.
  Must be mounted read-write into the container (compose change, back up first, per Ed's server
  recipe). Protected containers are not touched.
- Internet works from the container (checked).
- Licenses differ per source and are shown on every result:
  - Tabletop Audio: CC BY-NC-ND 4.0 (10-minute ambiences). Its SoundPad sounds are excluded (not for download).
  - Freesound: per sound (CC0, CC BY, CC BY-NC, older Sampling+). API use is free for non-commercial use.
  - Internet Archive: per item (`licenseurl`); the search is limited to Creative Commons items by default.
  - YouTube / SoundCloud: license only when the uploader declared one (YouTube "Creative Commons");
    otherwise shown as "unknown — check before sharing". YouTube's terms forbid downloading
    without its own download button; Ed has been told and chose to include it.
- Tabletop Audio has no official API. Its home page carries the full track list (title, tags,
  direct MP3 links on `sounds.tabletopaudio.com`) in a script (`SongList`) and in the track
  cards. The app reads that page at most once a day and caches the parsed list. If the site
  changes, this source shows "can't read Tabletop Audio right now" and the others keep working.
- YouTube changes often; yt-dlp needs updating every few weeks. The app needs an "Update YouTube
  tool" button (pip-installs the newest yt-dlp into a folder under `/data`, used on next search).

## Approaches considered

1. **Server does the searching and saving (chosen).** New server routes call each source,
   return one common result format, stream nothing themselves for samples (the browser plays the
   source's own sample URL, or the YouTube embed), and do the saving. Keeps the Freesound key on
   the server, avoids sites that refuse browser calls, one place to add sources.
2. Browser calls the sources directly. Rejected: the key would sit in the page; Tabletop Audio and
   yt-dlp can't be used from a browser.
3. A separate "sound finder" app/container. Rejected: one more thing to run and back up, and the
   picker integration (use it on this button) is the point.

## Design

### Where Ed sees it

- **Picker tab "Find online"** (4th tab next to Upload / Uploaded before / Server folder), with the
  "also use it here" tick box (on by default).
- **New screen "Find sounds"** in the top menu: the same search, without the tick box, for growing
  the library outside of a build.

```
Find online   [ tavern brawl          ] [Search]
Sources: [x] Tabletop Audio [x] Freesound [x] Internet Archive [x] YouTube [x] SoundCloud
Show: (•) all  ( ) only free to reuse (CC0 / CC BY / CC BY-NC / Tabletop Audio)

▶  Tavern Brawl            Tabletop Audio   10:00  CC BY-NC-ND        [Save]
▶  Bar fight crowd 03      Freesound        0:12   CC0  (user: joe)   [Save]
▶  Medieval tavern music   YouTube          1:02:11 unknown license    [Save]
   …  [More results]

Save to: [Fantasy ▾] / [Ambience ▾] / [new or existing subfolder…]   [x] also use it here
```

- Results are grouped by source in the order above, up to 20 per source, with "More results".
- ▶ plays the sample in the page; pressing another ▶ stops the first.
  - Tabletop Audio, Freesound, Internet Archive, SoundCloud: a normal audio player on the source's
    sample/stream URL (SoundCloud stream URL comes from yt-dlp, fetched when ▶ is pressed).
  - YouTube: the YouTube embed player in a small box (sound plays, video shown small).
  - When a sample can't play that way (YouTube video that blocks embedding, SoundCloud HLS
    streams), the server makes the sample: `GET /api/online/sample-audio?source=&id=` runs yt-dlp
    + ffmpeg and streams MP3 to the browser while ▶ is playing (starts at the beginning; stops
    when Ed stops or presses another ▶). Nothing is stored. (Builder's call, from Ed's
    "search, sample, then download".)
- **Save** shows progress ("Saving… 40%") and then "Saved to Fantasy/Ambience/Tavern Brawl -
  Tabletop Audio.mp3". A second Save of the same result says "already in your library" and
  offers to use the existing file.
- The "Save to" choice is remembered between searches. Setting and type lists come from the
  library's actual top folders, so a new top folder Ed makes shows up.
- A small "Sources" settings box on the Find sounds screen: Freesound key (shown as •••• once
  saved, with Replace / Remove), "Update YouTube tool" button with the installed version.
  If no Freesound key is set, the Freesound tick box is greyed with "add your free key".

### Saving rules

- File name: `<title> - <source>.<ext>`, cleaned of characters Windows can't use, max ~100
  characters. If the name exists with different content, add ` (2)`, ` (3)`…
- Format: kept as the source gives it when it's MP3 (Tabletop Audio, Freesound HQ preview, most
  Internet Archive). YouTube / SoundCloud / non-MP3 archive files are saved as MP3 (ffmpeg,
  192 kbps stereo, original sample rate) so the library stays MP3. The board conversion
  (22050 Hz) still happens at export, as today.
- `credits.txt` in the target folder gets one line appended:
  `<title> | <source> | <creator> | <license> | <page URL> | saved <date>`.
- Size guard: refuse a single save over 300 MB or longer than 3 hours (long YouTube mixes),
  with a plain message.
- Server only downloads from: `sounds.tabletopaudio.com`, `*.freesound.org`, `archive.org` and
  its `*.us.archive.org` file servers, and whatever yt-dlp fetches for a YouTube/SoundCloud
  result ID (the server passes yt-dlp the canonical page URL built from the ID, never a URL
  from the page).
- When "also use it here" is ticked, the saved file is handed to the picker as
  `dir:Sound library/<path>` (same as picking it from the Server folder tab) with its duration.

### Per source

- **Tabletop Audio**: fetch `https://tabletopaudio.com/` and its player script once a day into
  `/data/cache/tta.json` (title, number, tags/genres, duration if present, MP3 URL). Search =
  match words against title and tags. No key.
- **Freesound**: API v2 text search with token auth (`fields=id,name,username,license,duration,previews,url`),
  `filter` for the "only free to reuse" switch. Save = HQ preview MP3. Key stored in
  `/data/settings.json` (file mode 600), never sent to the browser.
- **Internet Archive**: advanced search JSON, `mediatype:audio` plus (default) Creative Commons
  `licenseurl`. A result is an item; pressing it lists its audio files (metadata API) with ▶ and
  Save per file.
- **YouTube**: yt-dlp `ytsearch20:` flat search (title, channel, duration, ID). License read with a
  full lookup only when a result is expanded or saved; CC ones get a badge. Save = yt-dlp best
  audio → MP3.
- **SoundCloud**: yt-dlp `scsearch20:` the same way; shows whether the uploader allows downloads.

### Server side (my calls)

- New module `builder/app/online.py` with one small class per source (search, sample, save) and a
  shared result shape: `{source, id, title, creator, duration, license, license_url, page_url,
  sample_url | sample_kind, ext}`.
- Routes: `GET /api/online/search?q=&sources=&free=&page=`, `GET /api/online/sample?source=&id=`
  (only for sources that need a lookup), `POST /api/online/save` (source, id, target folder),
  `GET/PUT /api/online/settings`, `POST /api/online/update-ytdlp`, `GET /api/library-folders`.
- Saving runs in a background thread with a job id; the page polls progress.
- Results cached in memory for 10 minutes per (source, query, page).
- yt-dlp: pinned in the image, plus the updatable copy under `/data/tools/yt-dlp` that is used when
  newer. YouTube now needs a JavaScript runtime for some videos; add `deno` to the image if
  yt-dlp asks for it (builder checks at build time).
- Compose: add the library mount at `/library` (rw) and `Sound library=/library` to
  `SOUND_ROOTS`. Image version bump to 1.1.0; keep the old image tagged for undo.

### Tests

- Parsers for each source run against saved sample responses (Tabletop Audio page/script,
  Freesound JSON, archive JSON, yt-dlp JSON) in `builder/tests/`.
- Save logic: name cleaning, `(2)` suffix, credits line, host allow-list, size guard — with fake
  downloads.
- One live smoke test per source after deploy (search "tavern", play one sample, save one file to
  a test folder, then remove the test file).

## Calls made without asking Ed (check these)

- Also a standalone "Find sounds" screen, not only the picker tab.
- Freesound saves the HQ preview MP3, not the original file.
- Saved files are MP3; YouTube/SoundCloud/other formats converted at 192 kbps.
- 300 MB / 3 hour limit per save.
- "Also use it here" is on by default in the picker.
- Server-made samples for YouTube/SoundCloud when the direct sample can't play.
- Type folders offered: Music, Ambience, Effects, Creatures, Voices, Scene packs for every
  setting, made on first save if missing.

## Left to the builder

- Exact parsing of Tabletop Audio's page and script, and which tags it exposes.
- Freesound filter syntax for licenses.
- How many results per page per source if 20 is slow.
- Styling, within the existing app's look.
