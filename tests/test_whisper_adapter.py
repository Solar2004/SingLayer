import pytest

from singlayer.transcription import whisper_document


def payload(words=None, **overrides):
    segment = {"text": " Good morning", "start": 1, "end": 3, "no_speech_prob": .1,
               "words": words or [{"word": " Good", "start": 1, "end": 1.5},
                                   {"word": " mor", "start": 1.5, "end": 2},
                                   {"word": "ning", "start": 2, "end": 3}]}
    return {"segments": [{**segment, **overrides}]}


def test_subword_tokens_join_without_inventing_spaces_or_times():
    doc = whisper_document(payload(), 40, 12)
    line = doc["lines"][0]
    assert (line["start"], line["end"]) == (41, 43)
    assert [w["text"] for w in line["words"]] == [" Good", " morning"]
    assert (line["words"][1]["start"], line["words"][1]["end"]) == (41.5, 43)


def test_invalid_token_timing_keeps_only_measured_segment():
    doc = whisper_document(payload([{ "word": " Good morning", "start": -1, "end": 30}]), 0, 12)
    assert doc["timing"] == "Line"
    assert doc["lines"][0]["words"] == []
    assert doc["lines"][0]["end"] == 3


def test_silence_and_invalid_segments_never_become_lyrics():
    assert whisper_document(payload(no_speech_prob=.9), 0, 12) is None
    for change in ({"end": .5}, {"start": float("nan")}, {"text": "bad\x00text"}):
        with pytest.raises(ValueError):
            whisper_document(payload(**change), 0, 12)


def test_segments_over_padding_are_clipped_or_dropped_not_fatal():
    doc = whisper_document(payload(end=40), 0, 12)
    assert (doc["lines"][0]["start"], doc["lines"][0]["end"]) == (1, 12)
    assert whisper_document(payload(start=13, end=15), 0, 12) is None


def test_dtw_envelope_excludes_leading_music_without_claiming_word_boundaries():
    data = payload()
    data["segments"][0]["start"] = 0
    for token, center in zip(data["segments"][0]["words"], [125, 220, 280]):
        token["t_dtw"] = center
    doc = whisper_document(data, 40, 12)
    assert doc["timing"] == "Line"
    assert doc["lines"][0]["start"] == 41.25
    assert doc["lines"][0]["end"] == 42.8
    assert doc["lines"][0]["words"] == []


@pytest.mark.parametrize("text", ["...", "♪♫", "[Music]", "(instrumental)"])
def test_nonvocal_tokens_are_not_lyrics(text):
    assert whisper_document(payload(text=text), 0, 12) is None


def test_low_confidence_segment_is_not_accepted_as_voice():
    assert whisper_document(payload(avg_logprob=-1.5), 0, 12) is None


def test_small_dtw_overlap_clamps_instead_of_discarding_the_window():
    # Real whisper.cpp output: the DTW envelope of one segment ended at 6.26 s
    # while the next segment nominally started at 6.0 s. Whole windows were lost.
    first = {"text": " Verse one here", "start": 4, "end": 6, "no_speech_prob": 0, "avg_logprob": -.1,
             "words": [{"word": " Verse", "start": 4, "end": 4.7, "t_dtw": 520},
                       {"word": " one", "start": 4.7, "end": 5.3, "t_dtw": 580},
                       {"word": " here", "start": 5.3, "end": 6, "t_dtw": 626}]}
    second = {"text": " Oh", "start": 6, "end": 8, "no_speech_prob": 0, "avg_logprob": -.4,
              "words": [{"word": " Oh", "start": 6, "end": 8, "t_dtw": 794}]}
    doc = whisper_document({"segments": [first, second]}, 80, 24)
    assert [(line["start"], line["end"]) for line in doc["lines"]] == [(85.2, 86.26), (86.26, 88)]
    # A segment swallowed entirely by the previous envelope is dropped, not fatal.
    swallowed = {**second, "start": 5, "end": 6.2}
    doc = whisper_document({"segments": [first, swallowed]}, 80, 24)
    assert len(doc["lines"]) == 1
    # A gross inversion is still a broken response, not a measurement.
    with pytest.raises(ValueError):
        whisper_document({"segments": [first, {**second, "start": 1, "end": 3}]}, 80, 24)
