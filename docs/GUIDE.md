# transcript-normalizer: the guide

For three readers at once: you want cleaner transcripts and nothing else; you study another field and want to teach the tool your vocabulary (biomedicine is the running example); you are a developer. Each section is short. Decision numbers like (D-020) point into [DECISIONS.md](DECISIONS.md), where the reasons and the measurements live.

**Start here** (section 2 has the details):
- *I just want to use it:* download the program for your system from [Releases](https://github.com/Tatiwel/transcript-normalizer/releases) and double-click it.
- *I use Python:* `pip install "transcript-normalizer[ingest] @ git+https://github.com/Tatiwel/transcript-normalizer@v0.8.9"`.
- *I want to contribute:* `git clone https://github.com/Tatiwel/transcript-normalizer`, then [CONTRIBUTING.md](../CONTRIBUTING.md).

## 1. What it does, and what it does not

Automatic captions and speech recognition mishear the vocabulary of a field. A finance video gets `SEMIG` for CEMIG and `evitida` for EBITDA; a pharmacology lecture gets `metiformina` for metformina. The tool knows the terms you give it, a **pack**, and finds the places where the transcript got one of them wrong. Text that resembles nothing in the pack is never touched, so a finance pack cannot damage a biology lecture (D-001).

It never changes what the speaker said; it fixes what the recognizer heard. That is the difference between a **correction** (the caption garbled the term: `SEMIG` becomes `CEMIG`) and an **alias** (the speaker really said it another way, such as the ticker `CMIG4` or a plural; it is recognized and left exactly as said, D-020). The original caption and its timestamps are never modified: every change is a separate record that points at the text (D-004). It is not a spell checker, it does not summarize, and it does not ask an AI to rewrite anything.

## 2. Install

**I just want to use it.** Download the program for your system from [Releases](https://github.com/Tatiwel/transcript-normalizer/releases). `lite` (about 40 MB) gets the platform's captions; `full` (several hundred MB) can also transcribe audio on your computer; the first time it does, it downloads a 1.5 GB speech model. The Release page has a table of which file is which. `lite` is one file. `full` on Windows comes as an installer (`-setup.exe`: it asks where to install, for you only or for all users, and adds a Start menu shortcut; uninstall it from "Add or remove programs", which removes the program and keeps your files) or as a portable zip (below). On macOS, `full` is a zip with a folder inside: unzip it, then open `transcript-normalizer` inside the folder, and keep the folder together, since the program loads its parts from it (D-063, D-070). Windows: double-click the `.exe`; the file is not signed, so if Windows says it protected your PC, choose *More info*, then *Run anyway*. macOS (Apple silicon): unzip, then right-click and *Open* the first time. Linux: extract it and run it from a terminal; `full` is a folder, so run `transcript-normalizer` inside it, and keep the folder together (D-076). It opens the menu (section 3). Your files go to `Documents/transcript-normalizer/` (`runs/` and `packs/`), and the menu's first screen says where (D-052). To keep them somewhere else, choose Settings in the menu, then "Where to save your files": a folder dialog opens (or, where there is none, you type the path), and the choice is kept in `config.toml` in your user settings folder (D-061).

**I use Python.**

```
pip install "transcript-normalizer[ingest] @ git+https://github.com/Tatiwel/transcript-normalizer@v0.8.9"
```

It installs two commands that do the same thing: `transcript-normalizer` and its short name, `tn` (D-104). `tn update` says whether a newer release exists and what it changed; `tn upgrade` installs it the way this copy was installed (in a project that lists the tool as a dependency, it moves the project's pin and `uv.lock` to the new tag; the executable cannot replace itself and says where to download the new one).

Without an extra you get the normalizer alone (a few MB): call it from your own program, or normalize caption files you already have. `[captions]` adds `fetch` with platform captions (yt-dlp); `[ingest]` adds local speech recognition (faster-whisper) too. Files go under the current directory, unless the menu's Settings chose a folder. The package is not on PyPI yet; the wheel is also attached to each Release.

**I want to contribute.**

```
git clone https://github.com/Tatiwel/transcript-normalizer
cd transcript-normalizer
uv sync
uv run pytest -q
```

`uv sync` installs every extra, through the `dev` group. Then read [CONTRIBUTING.md](../CONTRIBUTING.md).

Whichever way: no ffmpeg is needed (faster-whisper decodes audio itself). To read YouTube, recent yt-dlp versions need a JavaScript runtime such as Deno; if YouTube downloads fail with a message about JavaScript, install one.

### Portable mode

The Windows full build also comes as a portable zip (`-portable.zip`). Unzip it anywhere, a USB drive for instance, and open `transcript-normalizer.exe` inside the folder. Beside it is `portable.txt`: as long as that file is there, the program keeps everything in the `data` folder beside it: your runs and packs, its settings, the speech model it downloads and yt-dlp's cache. Nothing goes to Documents, to your user settings folder or anywhere else on the computer, so deleting the folder removes it completely. Settings says "portable mode: everything stays in <folder>" and offers no other folder; to move your files, move the whole folder. Any build becomes portable the same way: put a `portable.txt` beside `transcript-normalizer.exe` (the lite one too). `TRANSCRIPT_NORMALIZER_HOME`, for scripts, still wins (D-070).

## 3. First run, two ways

**The menu.** Double-click the program, or type `transcript-normalizer` with nothing after it in a terminal. With the `[menu]` extra (every executable has it) you move with the arrow keys:

```
transcript-normalizer 0.7.0
full build: captions and local transcription
Your files: /home/ana/Documents/transcript-normalizer
Typical flow: 1 fetch → 2 normalize → 3 review
No pack installed yet: you will be asked what the video is about.
Keyboard: ↑↓ move · enter confirm · esc back · ? explain
  pick an action; empty input or Esc here quits
◇ What would you like to do? ↑↓ move · enter confirm · esc back · ? explain
 » Fetch a video or file   download a caption, or transcribe audio locally
   Normalize a run         fix domain terms in a fetched caption
   Review pending          answer what the tool was unsure about
   Show a run's outputs    where the files are, first lines of the result
   List runs               everything under runs/
   Packs                   installed, get, create, edit, share
   Settings                where to save your files, sign-in, keep the audio
   Help                    what each action does and its command
   Quit
```

"Fetch a video or file" first asks "Where is it?": a link, or a file on this computer. A file opens your system's file dialog (or, where there is none, you type the path); a caption file (`.srt`, `.vtt`, `legenda.txt`) goes straight to normalizing, and an audio or video file is transcribed on your computer. For a link, the menu reads the video, shows its title, channel and duration, and asks "Use the platform's caption, or transcribe the audio on this computer?" (in the lite build the second option is shown as "full build only"). The caption is then picked by name: in the video's language, the channel's own first ("Portuguese (written by the channel)") when there is one, then "Portuguese, original audio (automatic)", and Enter takes the first of them (D-081); then other languages written by the channel, then "Other languages (automatic translations)…", marked "(translations are rate-limited more often)", since YouTube refuses them with HTTP 429 more often. YouTube now dubs some videos into other languages automatically, and each dubbed audio brings its own automatic caption; the video's own language (as YouTube reports it) is the original, listed first, and the others are named "English (en-US), dubbed audio (automatic)" and listed after it: the original language first, then English, then the rest (D-074). `fetch --list` shows them on a line of their own, `dubbed:`. With no caption at all, the full build offers to transcribe and the lite build says why it cannot (D-062). Each step offers the next one: after a fetch, "Next: normalize this run now?"; then "What is this video about?": your installed packs, then the packs included in the program, marked "(included, not installed)", the packs repository's, marked "(from the packs repository)" when it can be reached, "Create your own from a template…" and "None / another area" (section 6); picking a pack that is not installed installs it, in one line, and goes on normalizing. A first run has no pack installed: the first screen says "No pack installed yet: you will be asked what the video is about." and, once one is, "Pack offered first: <name>" (D-088); after normalizing, the counters and "Next: review the 6 uncertain one(s) now?". The result is usable without the review: the close guesses (medium band) are already in normalized.txt, counted as "applied, please confirm", and the review confirms them or undoes them (D-082); names found only by how they sound (ask band) are counted apart, as "suggested, not applied", and stay out of normalized.txt until you say yes (D-085); reviewing makes the next video better. After the review's summary the menu asks, once each and in this order: "Contribute what you taught the tool?" (section 6), only when that review added to or changed your learned layer; "Add a term you noticed?"; and "Open the folder?", which opens the run's folder in your file manager (D-077). "Normalize a run" also takes a file you already have: choose "A file…" and type its path, a `legenda.txt` or a `.srt` or `.vtt` subtitle. Every list ends with "← Back", which returns to the previous screen (Esc does the same, and so does empty input in a text field), and `?` explains its options. Under the version, the first screen says what this installation can do: "full build: captions and local transcription" or "lite build: platform captions only (no local transcription)" for the program, "captions + local transcription" or "captions only" for a pip install. Each block starts with a rule and its stage (◆ Fetch, ◆ Normalize, ◆ Review, ◆ Settings), and a line such as "── paste below ──" marks where you type. Without the extra, or without a terminal, the same questions come as numbered lines, with ASCII marks (`* Fetch`, `b. <- Back`). Every menu item runs one of the commands below, so anything you do in the menu works in a script (D-051, D-053). What normalizing shows in the menu, for the video below:

```
corrected 24  (semiga → CEMIG, Semig → CEMIG)
recognized 65  (terms already spelled right, left as they are)
applied, please confirm 6  (the tool was unsure; your answer is remembered)
result: runs/<video-id>/normalized.txt
```

`transcript-normalizer help` (or `--help`, or menu item 8) prints the whole reference in sections: USAGE, COMMANDS, MENU, WHAT HAPPENS, THE REVIEW LOOP, EXAMPLES, LEARN MORE. `transcript-normalizer --version` prints only the installed version, the one the menu shows.

**The three commands.**

```
transcript-normalizer fetch https://youtu.be/<video-id>
transcript-normalizer runs/<video-id>/legenda.txt
transcript-normalizer runs/<video-id>/legenda.txt --review
```

`fetch` takes the platform's caption (in the original language, the channel's own track, else the original audio's automatic one; never an automatic translation, D-045, D-081) and falls back to transcribing the audio locally if there is none (D-036). A local audio or video file works too: `transcript-normalizer fetch aula.mp4`. The downloaded `.vtt` or `.srt` is deleted once converted into `legenda.txt`; `--keep-raw` keeps it. The second command normalizes, and takes a `.srt` or `.vtt` as well, which it converts into `runs/<file-name>/legenda.txt` first; the third does the same and then asks you about what it was unsure of. `fetch --list <url>` checks a link without downloading anything: the site, title and duration, the caption tracks (or none), whether there is audio to transcribe, and whether the site asks for a login (D-078); and `fetch --track <code>` takes one exactly (`pt-orig`, `pt`, `en`) instead of the choice `--lang` makes (D-062). Without `--lang`, the caption is in the video's own language, as the site reports it; when the site does not say, the video's only original-audio track, else its only manual track, else Portuguese, with a line saying so (D-080). `transcript-normalizer list` shows what you have. Part of what the second one prints for the video above:

```
runs/<video-id>/legenda.txt: 239 caption lines, pack 0.4.1
terms:
  Semig, semiga, SEMIG, Semiga (21 occurrences) -> CEMIG
  evitida (1 occurrence) -> EBITDA
  dividendio (1 occurrence) -> dividend yield
  dívida alíquida (1 occurrence) -> dívida líquida

recognized (not changed):
  CEMIG (14 occurrences) -> CEMIG
  bilhões, Bilhões (8 occurrences) -> bilhão

applied, please confirm:
  dividido (2 occurrences) -> dividendo
  preço alto (1 occurrence) -> preço alvo
```

### YouTube says I'm a bot

Sometimes reading a YouTube link stops with "YouTube asked to confirm you are not a bot. This depends on your connection, not on the video." YouTube asks this of connections it finds suspicious: a VPN, a university or office network, many requests from one address. The same video usually works from another network, or later. The menu then offers four ways out: sign in with your browser's login, try again later, use a file from this computer, or go back.

**Sign in through your browser.** Be signed in to YouTube in the browser, then choose it in Settings → Sign-in (your browser's login) (or when the menu offers it). The list shows only the browsers found on this computer, in the folders the downloader reads (on Linux, Firefox from snap or flatpak too): Firefox first, which works best; then one row, "Chromium-based browser", naming the ones installed (Chrome, Edge, Brave, Opera, Vivaldi, Chromium), which opens a short list when there are two or more; Safari on macOS; then "A cookies.txt file…", "None", and "How does this work?", which explains this in a few lines and shows the list again. On Windows, Chrome, Edge and the other Chromium-based browsers lock their login so only they can use it (it protects you from programs that steal logins), so the list says they "usually cannot be read" there; on Linux and macOS they usually work, and no warning is shown (D-077). With a browser that cannot be read, export a `cookies.txt` instead:

1. Install a browser extension that exports cookies in the Netscape format, for instance "Get cookies.txt LOCALLY" (Chrome, Edge) or "cookies.txt" (Firefox).
2. Open youtube.com, signed in, and export the cookies for that site to a file.
3. Choose it in Settings → Sign-in (your browser's login) → "A cookies.txt file…".

In a script: `fetch <url> --cookies-from-browser firefox` or `fetch <url> --cookies cookies.txt`; the flag wins over Settings. In portable mode, a `cookies.txt` placed in the `data` folder is used without asking. config.toml keeps only the browser's name or the file's path, and yt-dlp reads the cookies when it fetches; they are never copied into runs/, reports or anything else the tool writes. A cookies.txt is your YouTube login: keep it private, and export a new one when it stops working (D-071).

### Other sites

Links from most video sites work too (Vimeo, TikTok, Instagram, Facebook, X, Twitch, Dailymotion and many more): the downloader recognizes them by their address.

- **Captions: in practice only YouTube has them.** For another site the menu says "Vimeo doesn't provide captions for this video." and goes straight to "Transcribe the audio on this computer instead?". The lite build cannot transcribe, so it says "… The full build can transcribe its audio on this computer." and stops there.
- **What usually works without signing in:** public videos on YouTube, Vimeo, TikTok, Dailymotion, Twitch and X.
- **What usually needs a sign-in:** Instagram (often after a few videos: it limits anonymous visitors), most of Facebook, and on any site private, followers-only, members-only or age-restricted videos. The program then says "Instagram asked you to sign in for this video." and offers the same ways out as for YouTube's bot check. The sign-in you choose in Settings → Sign-in (your browser's login) is used for every site. If one is set and the site still asks, it says "The browser you chose (Firefox) may not be signed in to Instagram. Sign in there, or pick another browser in Settings.": open the site in that browser, sign in, and try again.
- **Not supported: Kwai.** yt-dlp, which the program downloads with, has no extractor for Kwai, so its links cannot be read; download the video another way and use "A file on this computer". The same goes for any site the downloader does not know: the program says "This site isn't supported. Download the video another way and use 'A file on this computer'." (D-079).
- **Duration:** some sites (Instagram) give none; the details say "duration: unknown", and after the audio is transcribed its measured length is shown and kept in meta.yaml.
- **Check a link first:** `transcript-normalizer fetch --list <url>` downloads nothing and prints the site, title, duration, caption tracks (or none), whether there is audio to transcribe, and whether the site asks for a login.
- **The audio:** after transcribing, the downloaded audio is deleted once the text is written. To keep it, turn on Settings → "Keep the audio after transcribing", or use `fetch --keep-audio`; it stays in the run's folder as `<video id>.<ext>` (D-078).

### Fetching or converting again

What is made from a run's `legenda.txt` (`normalized.txt`, the review lists in `needs-review/`, and any note taken by its timestamps) depends on that text, so no command writes over it unasked (D-091). Fetching the same link again, or the same file, with the same model or track, uses the text already there: nothing is downloaded, and the command says "already here, from the same source". Asking for something else there (local transcription where the platform's caption is, another model, another track, another link in the same `--out` folder, or a `.srt` or `.vtt` whose lines differ) stops before anything is downloaded, says what is there, and exits with status 4. Two ways on: `--out <folder>` writes the new text somewhere else and keeps both; `--replace-caption` replaces it, and the current `legenda.txt`, with its `meta.yaml` and everything normalize and the review made from it, moves to `replaced-<date and time>/` inside the run, where it stays. If the replacement fails, they are put back. The menu asks instead: "The run folder already has a text. What now?", with "Keep the one there" (the default) and "Replace it". A `.vtt` or `.srt` kept in a run's folder by `--keep-raw` belongs to that run: normalizing it uses that folder. A local file is the same file by its content: its transcription's header has `# Impressao digital: sha256 <hex>, <n> bytes`, so a file with the same name and other content (another course's `aula1.mp4`) is another source, and the same content in another folder is the same file. A text written before 0.8.3 has no fingerprint and is compared by its file name (D-099).

### Passages written twice

Transcribing a long file, the speech model sometimes writes a passage a second time, and what was said in its place is lost. Measured on a lesson of 2h40: around 44:29, 24 words said at 44:06 came out again, and the same model on a clip of that stretch had it right (D-092). The text cannot show what is missing, but it can show what came out twice, and that is where to listen. After transcribing, fetch looks for a passage of 15 words or more that repeats one from less than a minute before. When it finds one it prints "1 passage(s) came out twice, at 44:29: listen there before using it", lists each one in `needs-review/repeats.txt` with where its first copy was (or copies, when it repeats two stretches back to back), and the header of `legenda.txt` says the same. When it finds none, the header says so, and that this does not guarantee nothing is missing. The text itself is never changed. A speaker who repeats a short phrase is not flagged; one who repeats 15 words within a minute is, and listening settles it.

Then each passage's stretch is transcribed again on its own, with the same model and language: from 15 seconds before its first copy (what was lost may have been said before the passage it repeats) to 10 seconds after it, written to `needs-review/repeats/<time>.txt`, as `44-29.txt` (D-101). On D-092's lesson that is 43:51 to 44:43. It is help for listening: `legenda.txt` is not changed. A loss that wrote nothing twice is not found this way either.

A text already transcribed gets the same with `fetch FILE --recheck` (and `--out` when the run folder is not `runs/<file name>`): it finds the passages in the `legenda.txt` there and transcribes each stretch again from FILE, with the model and language the header names, in seconds rather than the hours of the whole file. FILE is checked against the fingerprint in the header (D-099); another file stops with exit 4 and writes nothing. A `legenda.txt` written before 0.8.3 has no fingerprint: `--recheck` refuses it unless `--unverified-source` is given, and then each stretch's file says that the file was not checked.

## 4. Reading the outputs

Everything goes under `runs/<video-id>/` in the current directory; nothing is written beside your input (D-015, D-022).

Each line starts with its timestamp, written as a video player shows the time: `44:29` before 1 hour, `1:14:14` from 1 hour on (D-103). A text written before 0.8.6 has `74:14` where the player shows `1:14:14`; everything reads both, and `restamp <run folder>` rewrites an old text the new way. It rewrites only the timestamps at the start of each line and in the program's own lines about passages written twice (the header, `repeats.txt`, the stretch files, which it renames too); no word changes, and a time said in the speech ("às 10:30") is left as it is. The text before goes to `replaced-<date and time>/`, and so does whatever `normalize` made from it, to be made again.

| file | what it is |
|---|---|
| `legenda.txt` | the transcript as received, with a header saying where it came from and which moment each timestamp is: the end of the caption (the platform's, or a `.srt`/`.vtt`), or the start of the speech (local transcription) (D-093) |
| `meta.yaml` | title, channel, date, and which step of `fetch` produced the text |
| `normalized.txt` | the transcript with corrections applied, same lines, same timestamps |
| `annotations.json` | every change and recognition, as data |
| `report.txt` | what the command printed |
| `needs-review/pending.txt` | what still needs your answer |
| `needs-review/corrections.csv` | with `--corrections`: the changes as a table to check by hand |
| `needs-review/repeats.txt` | after a local transcription, the passages that came out twice, to listen to (D-092) |
| `needs-review/repeats/<time>.txt` | each such passage's stretch, transcribed again on its own: help for listening; `legenda.txt` is not changed (D-101) |
| `replaced-<date and time>/` | a text replaced with `--replace-caption`, and what was made from it (D-091) |

`needs-review/` holds the files that need a person. If it is empty or missing, nothing is waiting for you.

`normalized.txt` reads like the original. Line 9:36 of the video above, before and after:

```
9:36 lógico indicador de alavancagem, dívida alíquida sobre evitida, cresceu uma vez,
9:36  lógico indicador de alavancagem, dívida líquida sobre EBITDA, cresceu uma vez,
```

`annotations.json` has one record per change, pointing at character offsets in the original:

```json
{"start": 9141, "end": 9156, "original": "dívida alíquida", "replacement": "dívida líquida",
 "term": "dívida líquida", "rule": "term:variant", "kind": "correction", "band": "high",
 "score": 100, "applied": true, "pack_version": "0.4.1"}
```

`kind` is `correction` or `alias`. `band` is how sure the tool is: **high** (a listed form: applied), **medium** (a close guess: applied, and listed in `pending.txt` for you to confirm), **ask** (a name that sounds like a pack name: never applied, only listed in `pending.txt` and asked about, D-050, D-060), **low** (a faint resemblance: only recorded, never applied) (D-011).

## 5. Reviewing what the tool was unsure about

Menu item 3, or `--review`, stops once at each form the tool was unsure about, in the order of the video: the first place the form occurs, with the caption line before it, the line with the form in «guillemets», the line after, the other times where the same form occurs, and, for a YouTube video, a link that opens it at that moment (another platform: its address and the time; a local file: the time only). Each form is asked once, whatever its case (`Klabim`, `klabim`); its later occurrences take the same answer.

```
* 2 of 3  Klabim → Klabin
  1 occurrence in this video
    0:04  hoje a Klabine caiu bastante
  » 0:07  e a «Klabim» subiu depois
    0:10  a Clabine pagou dividendos
  watch: https://youtu.be/<video-id>?t=7
Is «Klabim» Klabin?
  Enter decides later; b ends the review here
   1. Yes, in every video           «Klabim» is never another word
   2. Yes, but only in this video   «Klabim» can also be another word
   3. It is Klabin, said that way   keep the text as it is
   4. No: this is not Klabin        never asked again, in any video
   5. Decide later                  nothing is saved; asked again next time
   b. <- Back
  enter alone: Decide later
```

The question to ask yourself is whether the form, written that way, could be another word in another video. `Klabim` could not: yes, in every video. `emitida`, where the speaker said EBITDA, could: yes, but only in this video (D-106). The choices:

- **Yes, in every video.** The recognizer misheard the term; it is corrected in every video from now on.
- **Yes, but only in this video.** Corrected here, and asked again in the next video that has it: kept in `runs/<id>/local-decisions.yaml`, applied whenever this run is normalized, never added to your learned layer and never part of a contribution (D-073).
- **It is Klabin, said that way.** A ticker, a plural, a nickname: the speaker's own words, recognized and left as said (D-020).
- **No: this is not Klabin.** Rejected, and never proposed again. This is the only way anything is rejected.
- **Decide later.** The default: Enter takes it. Nothing is saved for that form, and it comes back next time. If you have to think more than two seconds, take it; a wrong answer is remembered until you take it back.

`b` (or Esc) ends the review there; what is left stays for later. Nothing is written while you answer. At the end a summary says what would be kept, and only a yes saves it (D-072); "n" discards every answer of that review:

```
* Summary
will remember: Klabine → Klabin
rejected: Clabine is not Klabin
left for later: 1
Save these answers? [Y/n]
```

Saved answers go to `packs/<pack-name>.learned.yaml`, your personal layer, never into the pack (D-013), and this run is written again with them, so `normalized.txt` has what you answered (D-109). If the pack later drops a term your layer has entries for, `normalize` says so: they stay in the file, unused, until the term is back in a pack of your own (`pack copy`, then `pack add-term`) (D-100).

**Taking an answer back.** Packs → Undo an answer lists what you answered, newest first, and removes what you choose, as if it had never been asked; then normalize the run again (D-108). On the command line, `pack forget` lists the answers and `pack forget emitida` takes one back.

`--confirm` asks one form at a time, grouped by term, and saves after each answer (D-037): `y` (it is the term), `o` (it is, but only in this video), `n` (it is not), `l` (it is, said that way), `s` (skip), `a` or `r` (yes or no to the rest of this term's forms):

```
  Osvaldo Cruz  (1 occurrence)
    0:20  a metformina ainda é a primeira escolha, segundo o Osvaldo Cruz
    Osvaldo Cruz -> Oswaldo Cruz? [y]es / [o]nly in this video / [n]o / [s]kip / a[l]ias / [a]ll-yes / [r]est-no:
```

## 6. Packs

**Which pack, and whether it fits.** A pack is for one field. Applied to a video from another field, it can only do harm: it finds the odd short word that looks like one of its terms, and every change it makes there is wrong (D-035). So before applying anything, the tool counts how many of the pack's terms it found with confidence. Fewer than three, and it changes nothing (D-054):

```
pack financas-ptbr does not seem to fit this transcript (1 terms found); nothing applied. Use --force to apply anyway.
```

`normalized.txt` is then the transcript as it was. `--force` applies the pack anyway, for a short clip that really is from the field. In the menu, "What is this video about?" asks first: pick an installed pack, one included in the program or one from the packs repository (installed on the spot), make your own from a template, or "None / another area", which normalizes nothing. When the pack does not fit, the menu ends the sentence with "Pick another pack, or get or create one in Packs." instead of the `--force` advice; Packs → "The pack offered first" puts a pack at the top of that question.

**The Packs menu.** Menu item 6, Packs, is where packs are managed (D-065). Each entry runs a command, so a script can do the same:

| in the menu | the command | what it does |
|---|---|---|
| Installed packs | `pack list --installed` | a table: name, version, language, terms, size (KB), source (`included`, `repository` or `mine`) of the installed packs only; an `↑ update` mark where the program includes a newer version or the packs repository has one (when it answers within 3 seconds) |
| Get a pack | `pack install <name>` | lists the packs that are not installed, those included in the program first, "(included, not installed)", then the packs repository's, "(from the packs repository)", and installs the one you pick into your `packs/`; offline it still lists the included ones |
| Create a pack | `pack create --template <field> --name <n> --lang <l>` | a new pack from a field template, with the field's classes and no terms; the menu then offers to put it first |
| Edit a pack | `pack add-term`, `edit-term`, `remove-term`, `show` | add, edit, remove and show terms; an included or repository pack is read-only, and the menu offers your own copy first (`pack copy`) |
| Import a pack file | `pack import <file> [--name <name>]` | a file dialog on `.yaml` files (or a typed path); the file is checked as `normalize` would load it, then copied into `packs/`. The pack's name is the file's, without a `-<version>` that is the pack's own, so `financas-ptbr-0.4.1.yaml`, as Export writes it, is imported as `financas-ptbr`; a `pack.yaml` takes its folder's name, as the packs repository keeps them; `--name` chooses another (D-096) |
| Export a pack file | `pack export <name> [--to <path>]` | writes `<name>-<version>.yaml` into the folder you choose |
| Remove a pack | `pack remove <name>` | asks twice and shows the file; an included pack stays in the program, to install again |
| Contribute a pack | `pack propose --whole <name>` | proposes the whole pack to the packs repository (below) |
| The pack offered first | (the menu's own setting) | the pack at the top of "What is this video about?"; shown only with a pack installed, and with one installed it is that one, without asking |
| Update packs | `pack update` | the installed packs you have not edited, to their newest version: included in the program (no connection needed) or from the packs repository. Shown when a pack is installed; when this version of the program includes a newer one, the first screen and Packs say so: "financas-ptbr 0.4.1 is included in this version (installed: 0.4.0). Packs → Update packs installs it." A copy of yours is merged instead (below) (D-097) |

```
name           version  language  terms  size (KB)  source   update
financas-ptbr  0.4.1    pt-BR       348       49.1  included
medicina-ptbr  0.1.0    pt-BR         0        0.5  mine
```

Packs live in their own repository, [transcript-normalizer-packs](https://github.com/Tatiwel/transcript-normalizer-packs), one directory per pack, each with the people who maintain it (D-055). The finance pack also ships inside the tool, so it works offline: it is *included*, not installed (D-088). The tool is for any field, so no pack is active until you install one; installing an included pack, from the menu or with `pack install financas-ptbr`, needs no connection, and copies it into your `packs/` with the same record as a download, so `pack update` and `pack merge` treat it alike (`--included` never reads the repository). `pack list` lists your installed packs, then the included ones and the repository's not installed, each with its mark (offline, the included ones still), `pack install <name>` puts a pack in your `packs/` (from the repository, after checking it against the checksum it publishes) (from then on it is the one the tool uses, and the menu lists it), and `pack update` installs newer versions, from the repository or included in a newer program, and leaves alone a pack you edited. On the command line `normalize --pack` still falls back to the included pack, so a script needs no install. `pack remove` deletes the pack's file but keeps its learned layer (`packs/<name>.learned.yaml`), which holds your review answers.

**Your own domain.** A pack is a YAML file. Start from a field template, which gives the pack its classes:

```
transcript-normalizer pack create --template medicina --name biomed-ptbr --lang pt-BR
```

The ten templates are `financas`, `medicina`, `direito`, `tecnologia`, `engenharia`, `educacao-ciencias`, `esportes`, `politica-governo`, `agro` and `geral` (for a field with none of its own). Then add terms. Here is a first biomedicine pack with six terms, one of each kind you are likely to need:

```yaml
# Biomedicina, pt-BR. 0.1.0: first terms, from one lecture.
name: biomed-ptbr
language: pt-BR
version: 0.1.0
classes: [doenca, farmaco, procedimento, anatomia, exame]
terms:
  - term: metformina          # a drug
    class: farmaco
    aliases: [Glifage]
    variants: [metiformina, met forming]
  - term: PCR                 # an acronym
    class: sigla
    aliases: [RT-PCR, reação em cadeia da polimerase]
    variants: [pê cê erre]
  - term: miligrama           # a unit
    class: unidade
    aliases: [mg, miligramas]
  - term: Oswaldo Cruz        # a person
    class: pessoa
    variants: [Oswald Cruise]
  - term: Western blot        # a method
    class: procedimento
    variants: [western blood, uéstern blot]
  - term: Anvisa              # an organization
    class: organizacao
    variants: [Anuvisa, Am visa]
```

- `term` is how it should be written. `aliases` are other correct names (a brand, a plural, the full form of an acronym). `variants` are what the recognizer produced instead.
- `class` must be one of the pack's `classes:`, or one of the four every pack has: `pessoa`, `organizacao`, `sigla`, `unidade` (D-064). A class is a label for whoever reads the output; it does not change what is matched, except that a `unidade` is never matched by similarity (D-028). A pack with no `classes:` line, written before 0.6.0, keeps the eight finance classes of D-021. Names also get phonetic matching, which finds garbles never seen before and asks you about them; it never changes the text by itself (D-050, D-060). Which classes are names is the pack's `phonetic_classes:` (by default `pessoa` and `organizacao`, and `companhia` where the pack has it; the medicina template adds `farmaco` and `doenca`, D-068). It needs a language with a phonetic skeleton: pt-BR has one, English not yet.
- Keep out variants of one or two letters and variants that are ordinary words, even if the caption used them (D-005, D-032).

`pack create` puts the file in your `packs/`; a pack you wrote elsewhere goes there with `pack import <file>`. Point at it:

```
transcript-normalizer aula.txt --pack packs/biomed-ptbr.yaml
```

```
  Anuvisa (1 occurrence) -> Anvisa
  Oswald Cruise (1 occurrence) -> Oswaldo Cruz
  pê cê erre (1 occurrence) -> PCR
  western blood (1 occurrence) -> Western blot
  metiformina (1 occurrence) -> metformina
```

Your answers in the review grow `packs/biomed-ptbr.learned.yaml`. When a learned entry has proven itself, move it into the pack by hand and bump the version; [CONTRIBUTING.md](../CONTRIBUTING.md) section 2 has the curation rules and how to measure a pack. To share a pack, propose it to the packs repository; its README says how.

**Editing a pack.** Packs → Edit a pack picks a pack and offers: Add a term (the term, its class from the pack's classes, then other correct names and the recognizer's versions, one per line, an empty line to finish), Edit a term (type part of it, pick it, then add or remove forms, change its class or rename it), Remove a term (asks once) and Show terms (page by page, or search). An included pack or one from the repository is read-only: the menu offers to make your own copy first, with the same name, which is then used instead. Every change is checked as normalize would load the pack and saved at once with the next patch version (0.1.0 → 0.1.1). A variant under 3 letters is refused (it would match too many words, D-005), and a variant made of ordinary words is saved with a warning (D-032). On the command line:

```
transcript-normalizer pack copy financas-ptbr
transcript-normalizer pack add-term biomed-ptbr metformina --class farmaco --alias Glifage --variant metiformina
transcript-normalizer pack edit-term biomed-ptbr metformina --add-variant "met forming"
transcript-normalizer pack show biomed-ptbr --search metf
```

**Words that are only an error near other words.** Some of the recognizer's mistakes are also ordinary words: `Ox` is OPEX in a video about a company's spending, and the Northeastern `oxe` anywhere else. Such a form can be added with a context, the pack terms that show which meaning is meant: Add a term and Edit a term ask, after each variant, "Is '<form>' also an ordinary word? If so, pick the pack terms that appear in a video when it means <term>", and on the command line `pack add-term financas-ptbr OPEX --variant Ox --context CAPEX`. The form is then corrected only in a video where one of those terms appears at least twice; once, it is asked; never, it is left alone. `--unless-near <terms>` asks instead of correcting within 90 seconds of other terms (D-086).

**When upstream releases a new version.** Your copy remembers what it was copied from (`based_on: financas-ptbr@0.3.7`) and how many changes you saved since (`local_edits`). When a newer version comes out, included in a new release of the program or in the packs repository, the menu says so in one line (it looks in the background, so it never makes you wait; the answer is kept for a day), Packs offers "Merge an update", Installed packs marks it `↑ merge available`, and `pack update` mentions it:

```
financas-ptbr 0.4.1 is available; your copy is based on 0.3.7 with 3 local edits. Packs → Merge an update merges it.
```

A pack whose terms are partly written by a program (financas-ptbr's listed companies, between the comment lines `# >>> início da parte gerada` and `# <<< fim da parte gerada`) keeps that part when you edit it: the markers stay, the generated terms stay together inside them, and a term you add goes before them, among the ones written by hand. A generated term you rename leaves that part, since it is no longer the program's (D-095). Other comments inside the terms are not kept when a pack is saved; the ones at the top are.

Nothing is merged unless you ask. A merge goes term by term: what only upstream changed is taken, what only you changed is kept, and what both changed is combined when it can be. Where it cannot, it asks, one conflict at a time, showing both versions and up to three lines from your own runs where the form occurs (D-069):

```
Conflict 1: Echo: the class differs on both sides
  base      Echo  (farmaco)
  mine      Echo  (exame)
  theirs    Echo  (doenca)
  in your runs:
    fixture0001  3:10 o Echo saiu da lista
Which one?
   m. Keep mine
   t. Take theirs
   l. Decide later
```

"Decide later" keeps yours and notes the conflict in `packs/<name>.merge-pending.yaml`. Before writing, the merge saves your copy as `<name>.yaml.bak-<timestamp>`, and at the end it prints what was added, kept, combined and removed. Your learned layer is never changed; the summary says where it now repeats or contradicts the pack. `pack merge <name> --dry-run` shows all this without writing anything; `--yes-theirs` and `--yes-mine` answer every conflict one way.

**A term you noticed.** After normalizing, and in "Show a run's outputs", the menu asks "Add a term you noticed?". It asks for the wrong form you saw, shows up to five of the run's lines with it so you can check it is the one, then what it should be. If that term is in the pack, it asks whether the recognizer misheard it (a variant, corrected from now on) or the speaker said it that way (an alias, kept as said); if not, it asks for a class and adds the term with the form as a variant. Then it offers to normalize the run again with it (D-066):

```
The wrong form you saw
> mississões
  in 1 line(s) of fixture0001:
    3:22 gestão, tanto as mississões e tal. Então
Is 'mississões' the form you saw? [Y/n]
What it should be
> emissão
+ term     emissão (conceito)
  + variant  mississões -> emissão
Normalize fixture0001 again with it? [Y/n]
```

**Giving back.** What you teach the tool in a review stays in your learned layer. To offer it to everyone who uses the pack:

```
transcript-normalizer pack propose --pack financas-ptbr
```

```
What would be contributed to financas-ptbr 0.4.1 (3), from packs/financas-ptbr.learned.yaml:
  + variant   esse mig -> CEMIG
  + alias     Klabinha -> Klabin
  - rejected  saber se  (not Sabesp)
Only these lines are sent: the term, the form and your decision, never the transcript.
Contribute these? [y/N]
```

On a yes it writes `contributions/financas-ptbr-<date>.yaml` and opens a prefilled issue on the packs repository in your browser (or prints the link); you submit it there, and the pack's maintainers decide what goes in (D-056). The menu offers this after a review. What an earlier contribution offered is left out, read from the files in `contributions/`; `--all` offers it again, for an issue you never submitted (D-107).

A whole pack, yours for a new field or an included one you have improved, is proposed with `pack propose --whole <name>` (menu: Packs → Contribute a pack). For a copy (a pack with `based_on`), it proposes only what you changed since its base, titled "financas-ptbr: 3 additions from <you>". For a pack of your own, it shows the pack's field, classes, number of terms and five of them, and asks; on a yes it writes `contributions/<name>-<version>.yaml` and opens an issue titled "New pack: <name>", or "Update: <name>" when the repository has that pack, with the file in its body, collapsed (or, for a long pack, a note to attach the file). Nothing leaves your computer until you submit the issue yourself (D-067). `pack export <name>` writes the same file anywhere, to share it another way.

## 7. Another language

A pack declares its language (`language: pt-BR`), and a language module supplies what the core must not guess: how text is folded, what a plural looks like, the unit patterns, where a sentence ends, and the phonetic skeleton. There are two: Brazilian Portuguese, and English (plurals in -s, -es and -ies, `bn`/`B` and `mn`/`M` after a number as billion and million, no phonetic skeleton yet; D-068). A pack in another language is matched with a generic module, with no inflections and no unit rules; the menu does that by itself and says so, and a command needs `--allow-generic`. Adding one is a single Python file; [CONTRIBUTING.md](../CONTRIBUTING.md) section 1 walks through it.

## 8. How good is it

Four videos have a hand-checked answer key (a **gold** file) and are re-measured on every change. The numbers below come from `uv run python scripts/measure.py`, which is the source: if they disagree, it is right. With the pack that ships (0.4.1):

| video | rows to get right | right | missed | wrong changes |
|---|---|---|---|---|
| fixture0001 | 167 | 119 | 48 | 12 |
| fixture0002 | 222 | 168 | 54 | 3 |
| fixture0004 | 45 | 40 | 5 | 2 |
| fixture0003 | 119 | 101 | 18 | 3 |

- **fixture0001**: finance, platform captions; the first fixture, where most variants come from.
- **fixture0002**: finance, platform captions; many aliases (tickers, plurals) that must not be changed.
- **fixture0004**: finance, transcribed locally with faster-whisper instead of platform captions.
- **fixture0003**: finance, platform captions, with a company name the pack did not know.

The limits, honestly:

- **Ordinary words are left alone**, even when the recognizer used one for a term (`tira` for TIR, `divide` for dividendo). Telling them apart needs the surrounding words, which the tool does not read yet. For the same reason a close guess never takes in an ordinary word the term does not have: `impressora que` is not taken for `impressora 3D` (D-083).
- **The same garble can mean two terms.** `dividendio` is dividend yield for one speaker and dividendo for the other; the pack can hold it for only one (D-046).
- **Short strings match only exactly.** `RO` for ROE, `sel` for Selic: a form under six letters is never guessed by spelling, and the phonetic check for names needs five consonants.
- **A new field starts from zero.** The fourth video found 4 of 81 corrections before its company name was in the pack.

## 9. Glossary

- **pack**: the YAML list of terms the tool may touch, for one field and one language.
- **pack fit**: whether a pack belongs to a transcript: at least three of its terms found with confidence, or nothing is applied.
- **variant**: a form the recognizer produced instead of the term; it is corrected.
- **alias**: another correct name of the term (ticker, brand, plural); recognized, never changed.
- **band**: how sure a match is: high (applied), medium (applied and asked about), ask (a name by sound: asked about, never applied), low (recorded only).
- **run**: the directory `runs/<video-id>/` holding one video's transcript and everything made from it.
- **fixture**: a video kept in the repository with its transcript, a frozen pack and a gold file, for measuring.
- **gold**: the hand-checked answer key of a fixture: every place that should change, and every place that must not.
- **learned layer**: your answers from the review (`--review` or `--confirm`), in `packs/<pack>.learned.yaml`; personal, never shipped.
- **stand-off**: keeping changes as separate records that point at the original text, instead of editing it.
