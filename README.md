# score-to-mxl

Toolchain + transcription that turns a scanned score (here: Jan Bach, *Concert Variations* for euphonium and piano)
into MusicXML (`.mxl`) that Dorico can import.

* `output/Concert_Variations.mxl` / `.musicxml` – the current result (rebuild with `./build.sh`).
* `transcription/*.smx` – the hand-checked transcription in a compact text notation (`docs/NOTATION.md` is the cheat-sheet inside `docs/HANDOFF.md`).
* `tools/` – page splitter, staff/notehead finders, barline detector, Audiveris wrapper, SMX→MusicXML converter, renderer, QA.
* `docs/FINDINGS.md` – what worked / didn't. `docs/HANDOFF.md` – how to continue and what is still open.

## Status (see docs/STATUS.md for the page-by-page table)
All 29 pages are transcribed from the scan (pages 22–29 re-read in the latest pass). Remaining uncertain spots, mainly page 21 piano and some dense fugue chords, are marked `#?`.

## Bellinzani – Follia (Sonata op. 3 no. 12)
* `output/Bellinzani_Follia.mxl` – recorder + basso continuo with figured bass, 18 variations (288 bars).
* Built directly from the Earlilypond LilyPond sources in `sources/bellinzani_follia/` (no OCR):
  `python3 tools/ly2mxl.py sources/bellinzani_follia/follia.ly -o output/Bellinzani_Follia.musicxml --mxl output/Bellinzani_Follia.mxl`
* Source fix: in `diciottesimo_continuo.ly` (var. 18, bars 7 and 15) two figures had quarter instead of eighth
  durations, which made those bars too long and shifted the figures in the original PDF.
