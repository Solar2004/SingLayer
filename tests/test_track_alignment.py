import pytest

from singlayer.track_alignment import compile_track, evaluate, fit_clock

WORDS = ["amber", "birch", "cedar", "dawn", "elm", "fern", "grove", "hazel", "iris", "juniper", "kelp", "lotus"]


def catalog(count=12, step=10, duration=130):
    # Twelve distinct phrases, one every ten seconds, as a synced catalog would carry.
    return {"source": "lrclib", "duration": duration, "lines": [
        {"index": i, "id": f"c{i}", "text": f"{WORDS[i]} river under {WORDS[-1 - i]} skies tonight {i}",
         "start": step * (i + 1), "end": step * (i + 1) + 4, "translation": "", "words": []}
        for i in range(count)]}


def heard(cat, indices, speed=1.0, offset=0.0, mutate=(), short=()):
    """Transcript of catalog lines played at `speed` with catalog = speed*audio + offset."""
    lines = []
    for i in indices:
        line = cat["lines"][i]
        text = line["text"]
        if i in mutate:
            text = text.replace("river", "liver")
        if i in short:
            text = " ".join(text.split()[:2])
        start = (line["start"] - offset) / speed
        lines.append({"text": text, "start": start, "end": start + 3 / speed, "words": []})
    lines.sort(key=lambda line: line["start"])
    return {"lines": lines}


def test_fit_clock_is_robust_to_a_wrong_anchor_and_needs_span():
    points = [(a, a * 1.25 + 2) for a in (8, 24, 40, 56)]
    clock = fit_clock(points + [(32, 90)])
    assert clock["speed"] == pytest.approx(1.25) and clock["offset"] == pytest.approx(2)
    assert clock["anchors"] == 4
    assert fit_clock([(8, 12), (10, 14.5), (12, 17)]) is None


def test_sped_up_track_places_every_catalog_line_on_the_audio_clock():
    cat = catalog()
    raw = heard(cat, [0, 1, 2, 4, 5, 6, 8, 9, 10, 11], speed=1.2, mutate=(1, 5), short=(2, 9))
    doc = compile_track(raw, [cat], duration=130 / 1.2)
    assert doc["clock"]["speed"] == pytest.approx(1.2, abs=.01)
    assert doc["structure"] == "continuous" and doc["coverage"] == 1
    assert len(doc["lines"]) == 12
    by_text = {line["text"]: line for line in doc["lines"]}
    assert by_text[cat["lines"][3]["text"]]["confidence"] == "estimated"
    assert by_text[cat["lines"][3]["text"]]["start"] == pytest.approx(40 / 1.2, abs=.1)
    # Two-word phrases qualify only through the clock's single candidate line.
    assert by_text[cat["lines"][2]["text"]]["confidence"] == "verified"
    assert doc["duration_ratio"] == pytest.approx(1.2)
    assert all(a["end"] <= b["start"] for a, b in zip(doc["lines"], doc["lines"][1:]))


def test_looped_best_part_becomes_two_segments_with_repeated_lines():
    cat = catalog()
    first_pass = heard(cat, [3, 4, 5, 6], offset=40)          # catalog 40-70 heard at 0-30
    rest = heard(cat, [3, 4, 5, 6, 7, 8, 9, 10], offset=0)     # then 40-110 heard at 40-110
    raw = {"lines": first_pass["lines"] + rest["lines"]}
    doc = compile_track(raw, [cat], duration=120)
    assert doc["structure"] == "loop-or-cut" and doc["segments"] == 2
    texts = [line["text"] for line in doc["lines"]]
    assert texts.count(cat["lines"][4]["text"]) == 2
    assert cat["lines"][0]["text"] not in texts
    assert doc["coverage"] == 1


def test_catalog_that_explains_more_voice_wins_and_unrelated_catalog_is_never_forced():
    right = catalog()
    wrong = {"source": "lrclib", "lines": [{**line, "text": f"different {j} song entirely {WORDS[j]} words {j}"}
                                           for j, line in enumerate(right["lines"])]}
    raw = heard(right, range(12))
    assert compile_track(raw, [wrong, right], duration=130)["title"] if "title" in right else True
    assert compile_track(raw, [wrong, right], duration=130)["lines"][0]["text"] == right["lines"][0]["text"]
    assert evaluate(raw, wrong, 130) is None
    assert compile_track(raw, [wrong], duration=130) is None
    assert compile_track(None, [right], duration=130) is None


def test_low_coverage_keeps_the_catalog_lyric_on_an_estimated_clock():
    # Four lines heard, then many words the catalog never explains: without
    # "remix" in the title the song is still this one; the clock is estimated.
    cat = catalog()
    known = heard(cat, [0, 1, 2, 3], speed=1.25)
    new = {"lines": [{"text": f"brand new vocal phrase {i} unrelated", "start": 60 + 8 * i,
                      "end": 63 + 8 * i, "words": []} for i in range(12)]}
    raw = {"lines": known["lines"] + new["lines"]}
    assert evaluate(raw, cat, 160)["coverage"] < .6
    doc = compile_track(raw, [cat], duration=160)
    assert doc["verification"] == "estimated" and doc["clock"]["speed"] == pytest.approx(1.25, abs=.01)
    assert [line["text"] for line in doc["lines"]] == [line["text"] for line in cat["lines"]]
    assert not any(line["confidence"] == "transcribed" for line in doc["lines"])
    assert doc["lines"][4]["confidence"] == "estimated" and doc["lines"][4]["start"] == pytest.approx(50 / 1.25, abs=.1)
    assert compile_track(raw, [cat], duration=160, partial=True)["verification"] == "estimated"


def test_deaf_engine_keeps_the_catalog_with_its_own_times():
    cat = catalog()
    raw = {"lines": [{"text": "amber river", "start": 9, "end": 10, "words": []}]}
    doc = compile_track(raw, [cat], duration=130 / 1.2)
    # One heard phrase cannot shape a clock; the recording length ratio still can.
    assert doc["verification"] == "approximate" and doc["clock"]["speed"] == pytest.approx(1.2, abs=.001)
    assert [line["text"] for line in doc["lines"]] == [line["text"] for line in cat["lines"]]
    assert doc["lines"][3]["start"] == pytest.approx(40 / 1.2, abs=.05)
    assert all(line["confidence"] == "approximate" for line in doc["lines"])
    undated = {**cat, "duration": None}
    doc = compile_track(raw, [undated], duration=130 / 1.2)
    assert doc["verification"] == "unadjusted" and doc["clock"] is None
    assert doc["lines"][0]["start"] == cat["lines"][0]["start"]
    assert all(line["confidence"] == "unadjusted" for line in doc["lines"])
    assert "sin ajustar" in doc["sourceName"]
    # Early windows never show a catalog on unknown times.
    assert compile_track(raw, [cat], duration=130, partial=True) is None
    # A catalog without times cannot be placed at all.
    untimed = {"lines": [{"text": line["text"]} for line in cat["lines"]]}
    assert compile_track(raw, [untimed], duration=130) is None


def test_many_heard_words_and_no_catalog_line_is_another_song():
    cat = catalog()
    other = {"lines": [{"text": f"completely other song phrase {i} nothing shared", "start": 5 * i,
                        "end": 5 * i + 3, "words": []} for i in range(10)]}
    assert compile_track(other, [cat], duration=130) is None
    few = {"lines": other["lines"][:3]}
    assert compile_track(few, [cat], duration=130)["verification"] == "approximate"


def test_chorus_heard_at_another_verse_is_not_a_new_section():
    cat = catalog()
    # Lines 2 and 8 are the same chorus text; both verses are sung in order.
    cat["lines"][8]["text"] = cat["lines"][2]["text"]
    raw = heard(cat, range(12), speed=1.1)
    doc = compile_track(raw, [cat], duration=130 / 1.1)
    assert doc["structure"] == "continuous" and doc["segments"] == 1
    assert [line["text"] for line in doc["lines"]] == [line["text"] for line in cat["lines"]]
    assert all(line["confidence"] == "verified" for line in doc["lines"])


def test_verified_document_survives_overlay_protocol():
    from kotonoha.lyrics.protocol import AdapterProtocolDecoder

    from singlayer.overlay_link import snapshot

    cat = {**catalog(), "title": "Demo", "artist": "Singer", "source": "lrclib", "sourceName": "lrclib"}
    doc = compile_track(heard(cat, range(12), speed=1.2), [cat], duration=130 / 1.2)
    track = {"id": "demo", "title": "Demo", "position": 20, "playing": True, "duration": 109}
    AdapterProtocolDecoder().decode(snapshot(track, doc, 1), observed_at=0)


def test_transcribed_words_fill_audio_no_segment_reaches():
    cat = catalog()
    raw = heard(cat, [0, 1, 2, 3, 4])
    raw["lines"].append({"text": "late outro words nobody wrote down", "start": 118, "end": 121, "words": []})
    doc = compile_track(raw, [cat], duration=125)
    assert doc is not None
    tail = doc["lines"][-1]
    assert tail["confidence"] == "transcribed" and tail["start"] == 118
    assert cat["lines"][11]["text"] not in [line["text"] for line in doc["lines"]]


def test_phrase_starts_shape_the_clock_when_no_word_is_recognised():
    import random

    from singlayer.shape_clock import fit_shape_clock

    rng = random.Random(7)
    starts, t = [], 8.0
    while t < 200:
        starts.append(round(t, 2))
        t += rng.choice([2.5, 3, 3.5, 4, 6, 9])
    cat = {"source": "lrclib", "duration": 210, "lines": [
        {"index": i, "id": f"c{i}", "text": f"{WORDS[i % 12]} line {i} {WORDS[(i * 5) % 12]}", "start": s,
         "end": s + 2, "translation": "", "words": []} for i, s in enumerate(starts)]}
    speed, lag = 1.25, 3.0
    # A deaf engine: one doubtful syllable per phrase, no catalog word at all.
    heard = {"lines": [{"text": "mm", "start": round(s / speed + lag + rng.uniform(-.15, .15), 2),
                        "end": round(s / speed + lag + 1.5, 2), "words": []}
                       for s in starts if rng.random() > .4]}
    duration = 210 / speed + lag
    clock = fit_shape_clock(heard, cat, duration)
    assert clock["basis"] == "onsets" and clock["speed"] == pytest.approx(speed, abs=.01)
    assert clock["offset"] == pytest.approx(-lag * speed, abs=.6)
    doc = compile_track(heard, [cat], duration=duration)
    assert doc["verification"] == "shaped" and doc["clock"]["speed"] == pytest.approx(speed, abs=.01)
    assert [line["text"] for line in doc["lines"]] == [line["text"] for line in cat["lines"]]
    assert doc["lines"][10]["start"] == pytest.approx(starts[10] / speed + lag, abs=.6)
    assert all(line["confidence"] == "shaped" for line in doc["lines"])
    # Too few heard phrases: only the length ratio remains.
    deaf = {"lines": heard["lines"][:3]}
    assert fit_shape_clock(deaf, cat, duration)["basis"] == "duration"
    assert fit_shape_clock(deaf, {**cat, "duration": None}, duration) is None
