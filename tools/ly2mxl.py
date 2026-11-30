#!/usr/bin/env python3
"""Convert a simple two-stave LilyPond score with a FiguredBass context
(flute/recorder + basso continuo, as in the Earlilypond Bellinzani "Follia")
into MusicXML with <figured-bass> elements that Dorico imports.

It understands only the LilyPond subset used by those files:
\\relative, notes/rests/spacers with durations and dots, ties, slurs, beams
(ignored), -| (staccatissimo), \\trill, \\time, \\key, \\clef, \\stdClef/\\altClef,
\\mark \\markup "N", \\tempo "text", \\bar "...", and figure mode <4 6+ _!>.

usage: ly2mxl.py FOLLIA_DIR/follia.ly -o out.musicxml [--mxl out.mxl]
"""
import argparse
import re
import sys
import zipfile
from fractions import Fraction as F
from pathlib import Path
from xml.sax.saxutils import escape

STEPS = "cdefgab"
DIV = 4  # divisions per quarter (smallest value used: 16th)


# ---------------------------------------------------------------- tokenizer
def strip_comments(text):
    out = []
    for line in text.splitlines():
        # % starts a comment unless inside a string (no strings contain % here)
        i = line.find("%")
        out.append(line if i < 0 else line[:i])
    return "\n".join(out)


TOKEN = re.compile(r'''
    (?P<cmd>\\[a-zA-Z]+)
  | (?P<str>"[^"]*")
  | (?P<fig><[^>]*>(?:\d+\.*)?)
  | (?P<note>(?:[a-g](?:isis|eses|is|es)?|r|s)[',]*!?(?:\d+\.*)?)
  | (?P<punct>-\||~|\(|\)|\[|\]|\{|\}|=)
  | (?P<ws>\s+)
''', re.X)


def tokenize(text):
    text = strip_comments(text)
    pos = 0
    toks = []
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise SyntaxError(f"cannot parse at: {text[pos:pos+40]!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind != "ws":
            toks.append((kind, m.group()))
    return toks


def parse_dur(s, last):
    m = re.fullmatch(r"(\d+)(\.*)", s) if s else None
    if not m:
        return last
    base = F(4, int(m.group(1)))  # in quarters
    d = base
    add = base
    for _ in m.group(2):
        add /= 2
        d += add
    return d


# ---------------------------------------------------------------- staff parsing
class Event:
    def __init__(self, kind, dur, **kw):
        self.kind = kind  # note | rest | attr
        self.dur = dur
        self.__dict__.update(kw)


def pitch_from(name, ticks, ref):
    """LilyPond \\relative: nearest octave to ref (by step), then ticks."""
    step = STEPS.index(name[0])
    alter = 0
    if name[1:].startswith("isis"):
        alter = 2
    elif name[1:].startswith("eses"):
        alter = -2
    elif name[1:].startswith("is"):
        alter = 1
    elif name[1:].startswith("es"):
        alter = -1
    ref_step, ref_oct = ref
    ref_abs = ref_oct * 7 + ref_step
    best = None
    for octv in (ref_oct - 1, ref_oct, ref_oct + 1):
        cand = octv * 7 + step
        if abs(cand - ref_abs) <= 3:
            best = octv
            break
    octv = best + ticks.count("'") - ticks.count(",")
    return step, alter, octv


def abs_ref(spec):
    # "c''" -> (0, 5) ; "c" -> (0, 3)
    return STEPS.index(spec[0]), 3 + spec.count("'") - spec.count(",")


# ---------------------------------------------------------------- staff parsing
_TIME = re.compile(r"\\time\s+(\d+)/(\d+)")


def staff_events(files, clef_alias):
    """Wrapper that resolves \\time before tokenizing (tokenizer can't see '/')."""
    events = []
    last = F(1)
    ref = None
    pending = {}
    for f in files:
        text = Path(f).read_text(encoding="utf-8")
        text = _TIME.sub(lambda m: f'\\timesig "{m.group(1)}/{m.group(2)}"', text)
        text = re.sub(r'\\clef\s+([a-z]+)', r'\\clef "\1"', text)
        toks = tokenize(text)
        i = 0
        while i < len(toks):
            kind, t = toks[i]
            i += 1
            if kind == "cmd":
                if t == "\\relative":
                    ref = abs_ref(toks[i][1])
                    i += 1
                elif t == "\\version":
                    i += 1
                elif t == "\\timesig":
                    n, d = toks[i][1].strip('"').split("/")
                    pending["time"] = (int(n), int(d))
                    i += 1
                elif t == "\\key":
                    i += 2
                    pending["key"] = -1
                elif t == "\\clef":
                    pending["clef"] = toks[i][1].strip('"')
                    i += 1
                elif t in clef_alias:
                    pending["clef"] = clef_alias[t]
                elif t == "\\mark":
                    i += 1
                    pending["mark"] = toks[i][1].strip('"')
                    i += 1
                elif t == "\\tempo":
                    pending["tempo"] = toks[i][1].strip('"')
                    i += 1
                elif t == "\\bar":
                    pending.setdefault("bars", []).append(toks[i][1].strip('"'))
                    i += 1
                elif t == "\\trill":
                    events[-1].trill = True
                elif t in ("\\break", "\\bassFigureExtendersOn", "\\bassFigureExtendersOff"):
                    pass
                else:
                    raise SyntaxError(f"unknown command {t} in {f}")
            elif kind == "note":
                m = re.fullmatch(r"([a-g](?:isis|eses|is|es)?|r|s)([',]*)(!?)(\d+\.*)?", t)
                name, ticks, force, dstr = m.groups()
                last = parse_dur(dstr, last)
                if name in ("r", "s"):
                    ev = Event("rest", last, spacer=(name == "s"))
                else:
                    step, alter, octv = pitch_from(name, ticks, ref)
                    ref = (step, octv)
                    ev = Event("note", last, step=step, alter=alter, octave=octv,
                               force_acc=bool(force))
                ev.attrs, pending = pending, {}
                events.append(ev)
            elif kind == "fig":
                m = re.fullmatch(r"<([^>]*)>(\d+\.*)?", t)
                last = parse_dur(m.group(2), last)
                ev = Event("fig", last, figs=m.group(1).split())
                ev.attrs, pending = pending, {}
                events.append(ev)
            elif kind == "punct":
                if t == "~":
                    events[-1].tie_start = True
                elif t == "(":
                    events[-1].slur_start = True
                elif t == ")":
                    events[-1].slur_stop = True
                elif t == "-|":
                    events[-1].staccatissimo = True
        if pending.get("bars"):
            # attach trailing \bar to the last event of this file
            events[-1].bar_after = pending.pop("bars")[-1]
    return events


# ---------------------------------------------------------------- measures
def to_measures(events, time_by_measure=None):
    """Split events into measures. Returns list of dicts {events:[(onset,ev)], time:(n,d)}"""
    measures = []
    time = None
    cur = None
    pos = F(0)
    for ev in events:
        if "time" in ev.attrs:
            time = ev.attrs["time"]
        mlen = F(time[0] * 4, time[1])
        if cur is None or pos >= mlen:
            cur = {"events": [], "time": time, "len": mlen}
            measures.append(cur)
            pos = F(0)
        if pos + ev.dur > mlen:
            raise ValueError(f"event crosses barline in measure {len(measures)}")
        cur["events"].append((pos, ev))
        pos += ev.dur
        if getattr(ev, "bar_after", None):
            cur["bar"] = ev.bar_after
    return measures


# ---------------------------------------------------------------- figures -> MusicXML
def figure_xml(fig):
    """LilyPond figure token -> <figure> XML. '_' = no number, + sharp, - flat, ! natural."""
    m = re.fullmatch(r"(_|\d+)([+\-!]?)", fig)
    num, acc = m.groups()
    accname = {"+": "sharp", "-": "flat", "!": "natural", "": None}[acc]
    parts = []
    if accname:
        parts.append(f"<prefix>{accname}</prefix>")
    if num != "_":
        parts.append(f"<figure-number>{num}</figure-number>")
    return "<figure>" + "".join(parts) + "</figure>"


def figured_bass_xml(figs, dur_div=None):
    # LilyPond lists bottom-to-top; MusicXML lists top-to-bottom
    inner = "".join(figure_xml(f) for f in reversed(figs))
    d = f"<duration>{dur_div}</duration>" if dur_div else ""
    return f"<figured-bass>{inner}{d}</figured-bass>"


# ---------------------------------------------------------------- MusicXML writer
NOTE_TYPES = {F(4): "whole", F(2): "half", F(1): "quarter", F(1, 2): "eighth",
              F(1, 4): "16th", F(1, 8): "32nd"}


def type_and_dots(d):
    for base, name in NOTE_TYPES.items():
        if d == base:
            return name, 0
        if d == base * F(3, 2):
            return name, 1
        if d == base * F(7, 4):
            return name, 2
    raise ValueError(f"unsupported duration {d}")


CLEFS = {"treble": ("G", 2), "bass": ("F", 4), "tenor": ("C", 4)}


KEY_ALTER = {6: -1}  # D minor: B flat
ACC_NAME = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}


def note_xml(ev, tie_stop, slur_open, acc_state=None):
    dur = int(ev.dur * DIV)
    typ, dots = type_and_dots(ev.dur)
    x = ["<note>"]
    if ev.kind == "rest":
        full = getattr(ev, "full_measure", False)
        x.append('<rest measure="yes"/>' if full else "<rest/>")
    else:
        x.append(f"<pitch><step>{STEPS[ev.step].upper()}</step>"
                 + (f"<alter>{ev.alter}</alter>" if ev.alter else "")
                 + f"<octave>{ev.octave}</octave></pitch>")
    x.append(f"<duration>{dur}</duration>")
    if tie_stop:
        x.append('<tie type="stop"/>')
    acc = None
    if ev.kind == "note" and acc_state is not None:
        k = (ev.step, ev.octave)
        cur = acc_state.get(k, KEY_ALTER.get(ev.step, 0))
        if not tie_stop and (ev.alter != cur or getattr(ev, "force_acc", False)):
            acc = ACC_NAME[ev.alter]
        acc_state[k] = ev.alter
    if getattr(ev, "tie_start", False):
        x.append('<tie type="start"/>')
    x.append("<voice>1</voice>")
    if not getattr(ev, "full_measure", False):
        x.append(f"<type>{typ}</type>" + "<dot/>" * dots)
    if acc:
        x.append(f"<accidental>{acc}</accidental>")
    nots = []
    if tie_stop:
        nots.append('<tied type="stop"/>')
    if getattr(ev, "tie_start", False):
        nots.append('<tied type="start"/>')
    if getattr(ev, "slur_start", False):
        nots.append('<slur type="start" number="1"/>')
    if getattr(ev, "slur_stop", False):
        nots.append('<slur type="stop" number="1"/>')
    if getattr(ev, "trill", False):
        nots.append("<ornaments><trill-mark/></ornaments>")
    if getattr(ev, "staccatissimo", False):
        nots.append("<articulations><staccatissimo/></articulations>")
    if nots:
        x.append("<notations>" + "".join(nots) + "</notations>")
    x.append("</note>")
    return "".join(x)


def build_part(measures, figures_by_measure, part_id, is_bass, warn):
    out = []
    tie_pending = False
    cur_time = None
    cur_clef = None
    for mi, m in enumerate(measures):
        out.append(f'<measure number="{mi + 1}">')
        evs = m["events"]
        attrs = {}
        for _, ev in evs:
            attrs.update(ev.attrs)
        first_attrs = evs[0][1].attrs
        a = []
        if mi == 0:
            a.append(f"<divisions>{DIV}</divisions>")
        if "key" in first_attrs and mi == 0:
            a.append("<key><fifths>-1</fifths><mode>minor</mode></key>")
        if m["time"] != cur_time:
            a.append(f"<time><beats>{m['time'][0]}</beats><beat-type>{m['time'][1]}</beat-type></time>")
            cur_time = m["time"]
        if mi == 0:
            clef = first_attrs.get("clef", "bass" if is_bass else "treble")
            s, l = CLEFS[clef]
            a.append(f"<clef><sign>{s}</sign><line>{l}</line></clef>")
            cur_clef = clef
        elif "clef" in first_attrs and first_attrs["clef"] != cur_clef:
            s, l = CLEFS[first_attrs["clef"]]
            a.append(f"<clef><sign>{s}</sign><line>{l}</line></clef>")
            cur_clef = first_attrs["clef"]
        if a:
            out.append("<attributes>" + "".join(a) + "</attributes>")
        if "mark" in first_attrs:
            out.append('<direction placement="above"><direction-type>'
                       f'<rehearsal enclosure="square">{escape(first_attrs["mark"])}</rehearsal>'
                       "</direction-type></direction>")
        if "tempo" in first_attrs:
            out.append('<direction placement="above"><direction-type>'
                       f'<words font-weight="bold">{escape(first_attrs["tempo"])}</words>'
                       "</direction-type></direction>")
        figs = list(figures_by_measure.get(mi, [])) if is_bass else []
        acc_state = {}
        # merge consecutive all-rest/spacer events into proper rests
        for k, (on, ev) in enumerate(evs):
            if k > 0 and "clef" in ev.attrs and ev.attrs["clef"] != cur_clef:
                s, l = CLEFS[ev.attrs["clef"]]
                out.append(f"<attributes><clef><sign>{s}</sign><line>{l}</line></clef></attributes>")
                cur_clef = ev.attrs["clef"]
            end = on + ev.dur
            here = [f for f in figs if on <= f[0] < end]
            if here:
                # figures that start inside this note: pad with an empty figure if needed
                pieces = []
                t = on
                for fon, fdur, ff in here:
                    if fon > t:
                        pieces.append((None, fon - t))
                    pieces.append((ff, min(fdur, end - fon)))
                    t = fon + min(fdur, end - fon)
                if len(pieces) == 1 and pieces[0][0] is not None and pieces[0][1] == ev.dur:
                    out.append(figured_bass_xml(pieces[0][0]))
                else:
                    for ff, d in pieces:
                        if ff is None:
                            warn(f"bass m{mi+1}: figure starts inside a note; placeholder used")
                            out.append(f"<figured-bass><figure/><duration>{int(d*DIV)}</duration></figured-bass>")
                        else:
                            out.append(figured_bass_xml(ff, int(d * DIV)))
            out.append(note_xml(ev, tie_pending, False, acc_state))
            tie_pending = getattr(ev, "tie_start", False)
        bar = m.get("bar")
        if bar:
            style = {"||": "light-light", "|.": "light-heavy"}.get(bar)
            if style:
                out.append(f'<barline location="right"><bar-style>{style}</bar-style></barline>')
        if mi == len(measures) - 1 and not bar:
            out.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
        out.append("</measure>")
    return "\n".join(out)


def normalise_rests(measures):
    for m in measures:
        evs = m["events"]
        if len(evs) == 1 and evs[0][1].kind == "rest" and evs[0][1].dur == m["len"]:
            evs[0][1].full_measure = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("score", help="follia.ly (the file with the \\include lists)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--mxl")
    a = ap.parse_args()

    score = Path(a.score)
    src = score.read_text(encoding="utf-8")
    inc = re.findall(r'\\include\s+"([^"]+)"', src)
    d = score.parent
    flute = [d / f for f in inc if f.endswith("_flauto.ly")]
    cont = [d / f for f in inc if f.endswith("_continuo.ly")]
    bass = [d / f for f in inc if f.endswith("_basso.ly")]
    title = re.search(r'title\s*=\s*"([^"]+)"', src).group(1)

    warnings = []
    warn = warnings.append
    alias = {"\\stdClef": "bass", "\\altClef": "tenor"}

    # figures: concatenated per variation, time signature taken from the bass
    # (some continuo files omit \time). Measure-aligned per variation file.
    bs_meas_all = []
    fl_meas_all = []
    fig_by_measure = {}
    # Do it per variation so lengths can be checked.
    fl_v = [staff_events([f], alias) for f in flute]
    bs_v = [staff_events([f], alias) for f in bass]
    cn_v = [staff_events([f], alias) for f in cont]
    time = None
    for vi, (fe, be, ce) in enumerate(zip(fl_v, bs_v, cn_v)):
        # carry the time signature into files that don't set it
        for evs in (fe, be, ce):
            if "time" in evs[0].attrs:
                time = evs[0].attrs["time"]
        for evs in (fe, be, ce):
            evs[0].attrs.setdefault("time", time)
        try:
            fm, bm, cm = to_measures(fe), to_measures(be), to_measures(ce)
        except ValueError as e:
            sys.exit(f"variation {vi+1}: {e}")
        if not (len(fm) == len(bm) == len(cm)):
            warn(f"variation {vi+1}: measure counts flute {len(fm)} bass {len(bm)} figures {len(cm)}")
        for k, m in enumerate(fm):
            used = sum(e.dur for _, e in m["events"])
            if used != m["len"]:
                warn(f"variation {vi+1} flute bar {k+1}: {used} of {m['len']} quarters")
        for k, m in enumerate(bm):
            used = sum(e.dur for _, e in m["events"])
            if used != m["len"]:
                warn(f"variation {vi+1} bass bar {k+1}: {used} of {m['len']} quarters")
        base = len(bs_meas_all)
        for k, m in enumerate(cm):
            for on, ev in m["events"]:
                if ev.kind == "fig":
                    fig_by_measure.setdefault(base + k, []).append((on, ev.dur, ev.figs))
        # mark the double bar at the end of each variation also in the bass
        if fm and fm[-1].get("bar"):
            bm[-1]["bar"] = fm[-1]["bar"]
        fl_meas_all += fm
        bs_meas_all += bm

    for ms in (fl_meas_all, bs_meas_all):
        normalise_rests(ms)

    p1 = build_part(fl_meas_all, {}, "P1", False, warn)
    p2 = build_part(bs_meas_all, fig_by_measure, "P2", True, warn)

    xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">
<score-partwise version="4.0">
<work><work-title>{escape(title)}</work-title></work>
<movement-title>{escape(title)} – dalla Sonata XII in re minore</movement-title>
<identification>
<creator type="composer">Paolo Benedetto Bellinzani</creator>
<rights>Source: Earlilypond, Benjamin Coudrin (2011-2013)</rights>
<encoding><software>score-to-mxl ly2mxl.py</software></encoding>
</identification>
<part-list>
<part-group type="start" number="1"><group-symbol>bracket</group-symbol></part-group>
<score-part id="P1"><part-name>Flauto</part-name><score-instrument id="P1-I1"><instrument-name>Alto Recorder</instrument-name><instrument-sound>wind.flutes.recorder.alto</instrument-sound></score-instrument></score-part>
<score-part id="P2"><part-name>Basso continuo</part-name><score-instrument id="P2-I1"><instrument-name>Violoncello</instrument-name><instrument-sound>strings.cello</instrument-sound></score-instrument></score-part>
<part-group type="stop" number="1"/>
</part-list>
<part id="P1">
{p1}
</part>
<part id="P2">
{p2}
</part>
</score-partwise>
'''
    Path(a.out).write_text(xml, encoding="utf-8")
    if a.mxl:
        name = Path(a.out).name
        with zipfile.ZipFile(a.mxl, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.recordare.musicxml")
            z.writestr("META-INF/container.xml",
                       '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                       f'<rootfile full-path="{name}" media-type="application/vnd.recordare.musicxml+xml"/>'
                       "</rootfiles></container>")
            z.writestr(name, xml)
    for w in warnings:
        print("WARN", w, file=sys.stderr)
    print(f"{len(fl_meas_all)} measures, {sum(len(v) for v in fig_by_measure.values())} figures",
          file=sys.stderr)


if __name__ == "__main__":
    main()
