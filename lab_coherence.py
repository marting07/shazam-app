"""Check whether the aligned frequency bands change together through time."""

import numpy as np

from lab_tuning import FRAME, RATE, STEPS, shift_bands, spectrum


VERSION = 1
THRESHOLD = 16  # hundredths, fixed before the independent run


def aligned(query, reference, candidate):
    t = np.arange(len(query))
    positions = candidate["offset"]*RATE/FRAME + t*(1+candidate["speed"]/100)
    indices = np.rint(positions).astype(int)
    valid = (indices >= 0) & (indices < len(reference))
    shift = round(candidate["semitones"]*STEPS/12)
    return shift_bands(query[valid], shift), reference[indices[valid]]


def correlation(x, y):
    if len(x) < 80:
        return 0.
    x = x-x.mean(axis=0)
    y = y-y.mean(axis=0)
    norm = np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.clip((x*y).sum()/norm, -1., 1.)) if norm > 1e-6 else 0.


def verify(index, audio, spectral, decision):
    if not spectral["candidates"]:
        return dict(score=0., correlation=0., accepted=False)
    leader = spectral["candidates"][0]
    ref = index.track(index.names.index(leader["name"]))
    change = correlation(*aligned(spectrum(audio), ref, leader))
    # Either a clear lead or strong shared dynamics supports the spectral match.
    score = max(0., spectral["gap"], change/2)
    accept = decision["accepted"] and (decision["reason"] == "confirmed" or score >= THRESHOLD/100)
    return dict(score=score, correlation=change, accepted=accept)
