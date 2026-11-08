"""Playback clock from the shape of the singing, with the words ignored.

A sped-up, slowed or reverbed upload is the same song: the catalog is the
lyric, only its clock changed. When the engine heard too few words to anchor
lines by text, the moments it heard singing START still carry the song's
rhythm. The catalog line starts, scaled by a candidate speed and shifted,
are compared with those heard onsets; the speed/shift pair where most
catalog onsets land on a heard onset is the clock.

Measured 2026-11-08 on real uploads: with Whisper phrase starts the shape
clock lands within 0.003 of the word-anchor clock; with CPU Crisper (few,
late phrases) its best score stays low and it must not be trusted. The
score gate below keeps only the first kind. Failing that, the ratio of the
catalog recording length to the audio length is still a far better speed
than 1.0 (about 5 % off on edits that trim silence, 20 % off otherwise).
"""

import math

import numpy as np

SIGMA = 0.4        # s: an onset counts fully when within about this of a heard one
MAX_LAG = 25.0     # s: how far the edit may shift the start of the song
LAG_STEP = 0.1
SPEED_STEP = 0.0025
PRIOR_SPAN = (0.85, 1.12)   # speed search around the duration ratio
FULL_SPAN = (0.6, 1.6)      # without a catalog duration
MIN_SCORE = 0.45
MIN_MARGIN = 0.10
DISTINCT_SPEED = 0.04
MIN_ONSETS = 6


def heard_onsets(raw, duration):
    """Start of every heard phrase inside the audio, deduplicated within a second."""
    starts = sorted(line["start"] for line in (raw or {}).get("lines", [])
                    if isinstance(line.get("start"), (int, float)) and math.isfinite(line["start"])
                    and 0 <= line["start"] <= duration)
    kept = []
    for start in starts:
        if not kept or start - kept[-1] >= 1:
            kept.append(float(start))
    return np.array(kept, dtype=float)


def catalog_onsets(catalog):
    return np.array(sorted(float(line["start"]) for line in catalog["lines"]), dtype=float)


def _agreement(predicted, heard):
    """Mean Gaussian agreement of predicted onsets (lags x onsets) with their nearest heard onset."""
    index = np.searchsorted(heard, predicted)
    left = heard[np.clip(index - 1, 0, len(heard) - 1)]
    right = heard[np.clip(index, 0, len(heard) - 1)]
    distance = np.minimum(np.abs(predicted - left), np.abs(predicted - right))
    return np.exp(-(distance ** 2) / (2 * SIGMA ** 2))


def fit_shape_clock(raw, catalog, duration):
    """Clock {speed, offset, score, margin, basis} or None.

    Convention as in track_alignment: catalog_second = speed * audio_second + offset.
    basis "onsets" passed the score gate; basis "duration" is the length ratio only.
    """
    if not catalog or not catalog.get("lines") or not duration or not math.isfinite(duration) or duration <= 0:
        return None
    ratio = None
    if isinstance(catalog.get("duration"), (int, float)) and catalog["duration"] > 0:
        ratio = catalog["duration"] / duration
    heard = heard_onsets(raw, duration)
    onsets = catalog_onsets(catalog)
    if len(heard) >= MIN_ONSETS and len(onsets) >= MIN_ONSETS:
        low, high = (ratio * PRIOR_SPAN[0], ratio * PRIOR_SPAN[1]) if ratio else FULL_SPAN
        lags = np.arange(-MAX_LAG, MAX_LAG + 1e-9, LAG_STEP)
        results = []
        for speed in np.arange(low, high, SPEED_STEP):
            predicted = onsets[None, :] / speed + lags[:, None]
            inside = (predicted >= 0) & (predicted <= duration)
            counts = inside.sum(axis=1)
            agreement = np.where(inside, _agreement(predicted, heard), 0).sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                scores = np.where(counts >= MIN_ONSETS, agreement / counts, 0)
            best = int(np.argmax(scores))
            results.append((float(scores[best]), float(speed), float(lags[best])))
        results.sort(reverse=True)
        score, speed, lag = results[0]
        rival = next((r[0] for r in results if abs(r[1] - speed) > DISTINCT_SPEED), 0.0)
        if score >= MIN_SCORE and score - rival >= MIN_MARGIN:
            return {"speed": round(speed, 4), "offset": round(-lag * speed, 3), "score": round(score, 3),
                    "margin": round(score - rival, 3), "basis": "onsets"}
    if ratio and FULL_SPAN[0] <= ratio <= FULL_SPAN[1]:
        return {"speed": round(ratio, 4), "offset": 0.0, "score": None, "margin": None, "basis": "duration"}
    return None
