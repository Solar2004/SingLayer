"""Place catalog lyrics on the measured audio of a whole track, by verified segments.

The transcript is the evidence; every catalog is a hypothesis. The transcript
becomes one stream of timed words, so the engine's own phrase cuts do not
matter. For each catalog: every catalog line is searched in the stream ->
lines found once give a playback clock (speed, offset) -> the clock resolves
repeated lines and short lines near their predicted time -> anchors are
grouped into segments where one clock holds (a cut, or a loop of the same
part, changes the offset) -> the share of sung words inside some segment is
the catalog's coverage. The best covered catalog is the lyric; coverage decides
only how it is placed (verified by segments, estimated on one clock, or with
its own times when nothing could be heard). Transcribed words replace a catalog
line only in a verified track, where no segment explains them. A speed change
or reverb never turns a song into a remix with other words: only hearing many
words and not one catalog line does. Nothing verified is placed further than
REACH seconds beyond a segment's measured anchors.
"""

import math
import statistics
from difflib import SequenceMatcher

from .alignment import tokenize
from .shape_clock import fit_shape_clock

MIN_ANCHORS = 3
MIN_SPAN = 15
RESIDUAL = 1.5
CONTEXT_WINDOW = 2.5
MIN_COVERAGE = .6
GAP = 4
REACH = 30
MATCH = .8
DOUBT_WORDS = 40


def word_stream(raw):
    """(token, time) for every transcribed word; untimed words are spread over their line."""
    stream = []
    for line in raw["lines"]:
        words = [w for w in line.get("words") or [] if isinstance(w.get("start"), (int, float))]
        if words:
            for word in words:
                stream.extend((token, word["start"]) for token in tokenize(word["text"]))
            continue
        tokens = tokenize(line["text"])
        span = max(line["end"] - line["start"], 0)
        stream.extend((token, line["start"] + span * i / len(tokens)) for i, token in enumerate(tokens))
    stream.sort(key=lambda item: item[1])
    return stream


def _score(query, window):
    matcher = SequenceMatcher(None, query, window, autojunk=False)
    blocks = [block for block in matcher.get_matching_blocks() if block.size]
    if not blocks:
        return 0, 0
    return sum(block.size for block in blocks) / len(query), blocks[0].b


def _occurrences(query, stream, index):
    """Every stream position where the catalog line is heard, with its first matched word."""
    if len(query) < 2:
        return []
    positions = sorted({p for token in set(query) for p in index.get(token, ())})
    found = []
    for position in positions:
        for start in (position, position - 1):
            if start < 0:
                continue
            window = [token for token, _ in stream[start:start + len(query) + 1]]
            score, first = _score(query, window)
            if score >= (1 if len(query) == 2 else MATCH):
                found.append((score, stream[start + first][1]))
    found.sort(key=lambda item: item[1])
    distinct = []
    for score, time in found:
        # Several windows over the same words are one hearing; keep its best score.
        if distinct and time - distinct[-1][1] < 3:
            if score > distinct[-1][0]:
                distinct[-1] = (score, time)
        else:
            distinct.append((score, time))
    return distinct


def fit_clock(points):
    """Robust constant clock from (audio second, catalog second) points.

    Theil-Sen slope and median offset survive wrong anchors and a repeated
    section; the worst point is then dropped until every remaining one is
    within RESIDUAL seconds.
    """
    points = sorted(points)
    while len(points) >= MIN_ANCHORS:
        slopes = [(c2 - c1) / (a2 - a1) for i, (a1, c1) in enumerate(points) for a2, c2 in points[i + 1:]
                  if a2 - a1 >= 1]
        if not slopes or points[-1][0] - points[0][0] < MIN_SPAN:
            return None
        speed = statistics.median(slopes)
        if not .25 <= speed <= 2:
            return None
        offset = statistics.median(catalog - speed * audio for audio, catalog in points)
        residuals = [abs((catalog - offset) / speed - audio) for audio, catalog in points]
        if max(residuals) <= RESIDUAL:
            return {"offset": offset, "speed": speed, "anchors": len(points)}
        points.pop(residuals.index(max(residuals)))
    return None


def _predicted(clock, catalog_second):
    return (catalog_second - clock["offset"]) / clock["speed"]


def _end(line):
    end = line.get("end")
    return end if isinstance(end, (int, float)) and math.isfinite(end) and end >= line["start"] else line["start"]


def _anchors(catalog, stream):
    """Hearings of every catalog line: those heard exactly once can set the clock."""
    index = {}
    for position, (token, _) in enumerate(stream):
        index.setdefault(token, []).append(position)
    hearings = {}
    for i, line in enumerate(catalog["lines"]):
        found = _occurrences(tokenize(line["text"]), stream, index)
        if found:
            hearings[i] = found
    return hearings


def _partial_hearings(catalog, stream, clock, anchored):
    """Lines the engine only half heard: at the predicted time, two consecutive
    words including one distinctive of this line (in at most two catalog lines)
    verify it. Phrases shared by many lines ("in the") never do.
    """
    frequency = {}
    for line in catalog["lines"]:
        for token in set(tokenize(line["text"])):
            frequency[token] = frequency.get(token, 0) + 1
    found = []
    for i, line in enumerate(catalog["lines"]):
        query = tokenize(line["text"])
        if i in anchored or len(query) < 2:
            continue
        start = _predicted(clock, line["start"])
        end = _predicted(clock, _end(line))
        window = [(token, time) for token, time in stream if start - CONTEXT_WINDOW <= time <= end + CONTEXT_WINDOW]
        blocks = [block for block in SequenceMatcher(None, query, [token for token, _ in window], autojunk=False)
                  .get_matching_blocks()
                  if block.size >= 2 and any(frequency[token] <= 2 for token in query[block.a:block.a + block.size])]
        if blocks:
            first = min(blocks, key=lambda block: block.b)
            # Anchor at where the line would start, given where its matched words are.
            found.append((i, window[first.b][1] - (first.a / len(query)) * max(end - start, 0)))
    return found


def _segments(catalog, pairs, speed):
    """Group anchors by offset: a cut, or a loop of the same part, changes the offset only."""
    remaining = sorted(pairs, key=lambda pair: pair[1])
    segments = []
    while len(remaining) >= 2:
        offsets = [catalog["lines"][c]["start"] - speed * time for c, time in remaining]
        center = statistics.median(offsets)
        members = [pair for pair, o in zip(remaining, offsets) if abs(o - center) <= RESIDUAL * speed]
        if len(members) < 2:
            remaining.pop(max(range(len(offsets)), key=lambda i: abs(offsets[i] - center)))
            continue
        offset = statistics.median(catalog["lines"][c]["start"] - speed * time for c, time in members)
        segments.append({"offset": offset, "speed": speed, "pairs": members,
                         "first": members[0][1], "last": members[-1][1]})
        remaining = [pair for pair in remaining if pair not in members]
    return segments


def _bound(segments, duration):
    """Audio range each segment's clock may place lines in, within the audio.

    One audio second plays under one clock, so two segments can never share
    time: where anchor spans overlap, the group with fewer anchors is noise (a
    chorus heard where another verse of it is), not a new section.
    """
    kept = []
    for segment in sorted(segments, key=lambda s: -len(s["pairs"])):
        if not any(k["first"] - GAP <= segment["last"] and segment["first"] <= k["last"] + GAP for k in kept):
            kept.append(segment)
    segments = sorted(kept, key=lambda s: s["first"])
    for i, segment in enumerate(segments):
        # The clock reaches up to REACH s past its anchors, never into a neighbour.
        start = max(segment["first"] - REACH, 0 if i == 0 else (segments[i - 1]["last"] + segment["first"]) / 2)
        end = min(segment["last"] + REACH, duration) if i == len(segments) - 1 else min(
            segment["last"] + REACH, (segment["last"] + segments[i + 1]["first"]) / 2)
        segment.update(audio_start=min(start, segment["first"]), audio_end=max(end, segment["last"]))
    return segments


def _explained(time, segments):
    return any(s["first"] - GAP <= time <= s["last"] + GAP for s in segments)


def _place(catalog, segments):
    """Catalog lines on each segment's clock; anchored lines keep their heard times."""
    placed = []
    for segment in segments:
        heard = {}
        for catalog_index, time in segment["pairs"]:
            heard.setdefault(catalog_index, time)
        for index, line in enumerate(catalog["lines"]):
            start = _predicted(segment, line["start"])
            if not segment["audio_start"] <= start <= segment["audio_end"]:
                continue
            end = _predicted(segment, _end(line))
            if index in heard:
                end, start, confidence = end + heard[index] - start, heard[index], "verified"
            else:
                confidence = "estimated"
            placed.append({**line, "start": start, "end": max(end, start + .5), "words": [],
                           "translation": "", "confidence": confidence})
    return placed


def evaluate(raw, catalog, duration):
    """One catalog hypothesis: clock, segments and the voice coverage it achieves."""
    if not raw or not raw.get("lines") or not catalog or not catalog.get("lines"):
        return None
    if not all(isinstance(line.get("start"), (int, float)) and math.isfinite(line["start"])
               for line in catalog["lines"]):
        return None
    stream = word_stream(raw)
    if not stream:
        return None
    hearings = _anchors(catalog, stream)
    lengths = {i: len(tokenize(line["text"])) for i, line in enumerate(catalog["lines"])}
    unique = [(found[0][1], catalog["lines"][i]["start"])
              for i, found in hearings.items() if len(found) == 1 and lengths[i] >= 3]
    clock = fit_clock(unique)
    if clock is None:
        return None
    pairs, spare = [], []
    for i, found in hearings.items():
        predicted = _predicted(clock, catalog["lines"][i]["start"])
        near = [time for _, time in found if abs(time - predicted) <= CONTEXT_WINDOW]
        if near:
            pairs.append((i, min(near, key=lambda time: abs(time - predicted))))
        elif len(found) == 1 and lengths[i] >= 3:
            pairs.append((i, found[0][1]))
        if lengths[i] >= 3:
            # Other hearings of a full line: a loop of this part, a chorus
            # heard where another verse of it is, or noise. Decided below.
            spare.extend((i, time) for _, time in found if (i, time) not in pairs)
    pairs.extend(_partial_hearings(catalog, stream, clock, {i for i, _ in pairs}))
    segments = _bound(_segments(catalog, pairs, clock["speed"]), duration)
    # Spare hearings inside a known segment are a chorus already explained by
    # its other verse; outside every segment they can only be a repeated part.
    outside = [pair for pair in spare if not _explained(pair[1], segments)]
    segments = _bound(segments + _segments(catalog, outside, clock["speed"]), duration)
    if not segments or sum(len(s["pairs"]) for s in segments) < MIN_ANCHORS:
        return None
    explained = sum(1 for _, time in stream if _explained(time, segments))
    ratio = catalog["duration"] / duration if isinstance(catalog.get("duration"), (int, float)) and catalog["duration"] > 0 else None
    return {"clock": clock, "segments": segments, "anchors": sum(len(s["pairs"]) for s in segments),
            "coverage": explained / len(stream), "duration_ratio": ratio,
            "structure": "loop-or-cut" if len(segments) > 1 else "continuous"}


def _timed(catalog):
    return bool(catalog and catalog.get("lines")) and all(
        isinstance(line.get("start"), (int, float)) and math.isfinite(line["start"]) for line in catalog["lines"])


def hearing_count(raw, catalog):
    """How many catalog lines the engine heard anywhere in the track (evidence it is this song)."""
    if not raw or not raw.get("lines") or not catalog or not catalog.get("lines"):
        return 0
    stream = word_stream(raw)
    return len(_anchors(catalog, stream)) if stream else 0


def _finish(catalog, lines, duration, **fields):
    lines.sort(key=lambda line: line["start"])
    for current, following in zip(lines, lines[1:]):
        current["end"] = min(current["end"], following["start"])
    lines = [{**line, "index": i, "id": f"track-{i}", "words": [], "translation": line.get("translation", "")}
             for i, line in enumerate(lines) if line["end"] > line["start"]]
    ratio = catalog["duration"] / duration if isinstance(catalog.get("duration"), (int, float)) and catalog["duration"] > 0 else None
    return {**catalog, "lines": lines, "timing": "Line", "source": "full-audio", "duration_ratio": ratio, **fields}


def compile_track(raw, catalogs, duration, *, partial=False):
    """The catalog is the lyric; the audio decides only how confidently it is placed.

    verified   coverage >= MIN_COVERAGE: segments on the measured clock, words no
               segment explains stay as transcribed lines (a cut-in, an outro).
    estimated  a clock holds (>= MIN_ANCHORS) but it explains less of the voice:
               every line on that one clock, nothing transcribed replaces it.
    shaped     no words anchored, but the heard phrase starts follow the catalog
               line starts at one speed (shape_clock): every line on that clock.
    approximate only the catalog/audio length ratio gives the speed.
    unadjusted nothing at all: the catalog with its own times. An engine that
               hears little (CPU Crisper on sped-up singing) must never swap the
               lyric for what it guessed.
    None       no timed catalog, or positive evidence of other words: the
               engine heard DOUBT_WORDS or more and not one catalog line.
    Partial (early windows) placement needs a clock, so a catalog never shows
    with wrong times while the first fragments are still arriving.
    """
    if not raw or not raw.get("lines") or not duration or not math.isfinite(duration):
        return None
    timed = [catalog for catalog in catalogs or [] if _timed(catalog)]
    if not timed:
        return None
    evaluated = [(hypothesis, catalog) for catalog in timed if (hypothesis := evaluate(raw, catalog, duration))]
    if evaluated:
        hypothesis, catalog = max(evaluated, key=lambda item: (item[0]["coverage"], item[0]["anchors"]))
        clock = {**hypothesis["clock"], "anchors": hypothesis["anchors"]}
        coverage = round(hypothesis["coverage"], 3)
        if coverage >= MIN_COVERAGE:
            segments = hypothesis["segments"]
            lines = _place(catalog, segments)
            lines += [{**line, "words": [], "confidence": "transcribed"} for line in raw["lines"]
                      if not _explained(line["start"], segments) and not _explained(line["end"], segments)]
            return _finish(catalog, lines, duration, verification="verified", clock=clock, coverage=coverage,
                           structure=hypothesis["structure"], segments=len(segments), catalog_matches=clock["anchors"],
                           sourceName=f"Letra verificada con el audio · {clock['speed']:.2f}× · {clock['anchors']} referencias")
        whole = {**clock, "pairs": [pair for s in hypothesis["segments"] for pair in s["pairs"]],
                 "audio_start": 0, "audio_end": duration}
        return _finish(catalog, _place(catalog, [whole]), duration, verification="estimated", clock=clock,
                       coverage=coverage, structure="continuous", segments=1, catalog_matches=clock["anchors"],
                       sourceName=f"Letra del catálogo · reloj estimado {clock['speed']:.2f}× · {clock['anchors']} referencias")
    if partial:
        return None
    heard = sum(hearing_count(raw, catalog) for catalog in timed)
    if heard == 0 and len(word_stream(raw)) >= DOUBT_WORDS:
        # Many words heard and none from any catalog: other words are being
        # sung. Rhythm cannot tell two songs at one tempo apart, so the shape
        # clock below never overrides this.
        return None
    catalog = timed[0]
    shaped = [(clock, candidate) for candidate in timed if (clock := fit_shape_clock(raw, candidate, duration))]
    by_onsets = [item for item in shaped if item[0]["basis"] == "onsets"]
    if by_onsets:
        clock, catalog = max(by_onsets, key=lambda item: item[0]["score"])
        segment = {**clock, "pairs": [], "audio_start": 0, "audio_end": duration}
        lines = [{**line, "confidence": "shaped"} for line in _place(catalog, [segment])]
        return _finish(catalog, lines, duration, verification="shaped", clock={**clock, "anchors": 0}, coverage=0,
                       structure="continuous", segments=1, catalog_matches=heard,
                       sourceName=f"Letra del catálogo · reloj por la forma de la voz {clock['speed']:.2f}×")
    if shaped:
        clock, catalog = shaped[0]
        segment = {**clock, "pairs": [], "audio_start": 0, "audio_end": duration}
        lines = [{**line, "confidence": "approximate"} for line in _place(catalog, [segment])]
        return _finish(catalog, lines, duration, verification="approximate", clock={**clock, "anchors": 0}, coverage=0,
                       structure="continuous", segments=1, catalog_matches=heard,
                       sourceName=f"Letra del catálogo · reloj aproximado por duración {clock['speed']:.2f}×")
    lines = [{**line, "end": max(_end(line), line["start"] + .5), "confidence": "unadjusted"} for line in catalog["lines"]]
    return _finish(catalog, lines, duration, verification="unadjusted", clock=None, coverage=0, structure="unknown",
                   segments=0, catalog_matches=heard,
                   sourceName="Letra del catálogo · tiempos sin ajustar al audio")
