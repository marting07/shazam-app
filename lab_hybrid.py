"""A spectral first pass with a conditional, independent fingerprint check."""

from time import perf_counter

import fingerprint as fp
from lab_catalog import RATE
from lab_confidence import accepts, features


VERSION = 1
MIN_SCORE = .20
MIN_GAP = .06
MIN_VOTES = 40
RULE = (50, .5)


def decide(spectral, lookup):
    """Never consult the source ID, expected answer or test condition."""
    rows = spectral["candidates"]
    if not rows or rows[0]["score"] < MIN_SCORE or spectral["gap"] < MIN_GAP:
        return dict(accepted=False, reason="weak")
    if spectral["accepted"]:
        return dict(accepted=True, reason="spectral")
    result = lookup()
    if "error" in result:
        return dict(accepted=False, reason="unavailable")
    candidates = result["candidates"]
    row = features(dict(candidates=candidates, expected=None))
    leader = candidates[0]["name"] if candidates else None
    strong = row["score"] >= MIN_VOTES and accepts(row, RULE)
    match = strong and leader == rows[0]["name"]
    return dict(accepted=match, reason="confirmed" if match else "conflict" if strong else "votes",
                evidence=dict(leader=leader, score=row["score"], second=row["second"], votes=row["votes"]))


def search(index, catalog, audio):
    def lookup():
        peaks = fp._compute_constellation_map(audio, RATE)
        if len(peaks) > 25000:
            raise ValueError("Peak limit exceeded")
        return catalog.search(fp._generate_hashes(peaks))

    started = perf_counter()
    spectral = index.search(audio)
    decision = decide(spectral, lookup)
    return dict(**decision, spectral=spectral, totalMs=round(1000*(perf_counter()-started), 2))
