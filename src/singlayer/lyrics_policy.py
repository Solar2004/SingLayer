"""Choose lyric authority without confusing recording identity with timing."""
import re
import unicodedata

# Only edits that change which words are sung. Speed, pitch and room (sped up,
# slowed, nightcore, reverb, 8D, bass boosted) keep the catalog lyric: the audio
# is then used for the clock, never as the text.
STRUCTURAL_EDIT = re.compile(
    r"\b(?:remix|mashup|bootleg|medley|loop(?:ed)?|cut|snippet|excerpt)\b|\bbest\s+part\b",
    re.I,
)


def lyric_policy(track, source="auto", engine="auto", catalog_available=None):
    title = unicodedata.normalize("NFKC", (track or {}).get("title", ""))
    if source == "catalog":
        return {"route": "catalog", "engine": engine}
    if source == "transcript":
        return {"route": "transcript", "engine": engine}
    if STRUCTURAL_EDIT.search(title):
        return {"route": "transcript", "engine": "whisper"}
    if catalog_available is False:
        # Measured 2026-11-08 on sped-up singing: CrisperWhisper small decoded no
        # words in 5 of 7 windows where Whisper large-v3-turbo decoded 60+. Let
        # the runtime pick the installed GPU engine; CPU Crisper stays the fallback.
        return {"route": "transcript", "engine": engine}
    return {"route": "alignment", "engine": engine}
