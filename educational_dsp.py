"""Readable signal processing for the lab. Only the Python standard library."""

from cmath import exp, phase
from functools import lru_cache
from math import cos, log10, tau


def dft(samples):
    """Direct, unnormalized forward transform. Quadratic: use short inputs."""
    size = len(samples)
    if not size:
        raise ValueError("The DFT needs at least one sample")
    return [
        sum(value * exp(-1j * tau * k * n / size) for n, value in enumerate(samples))
        for k in range(size)
    ]


def real_components(spectrum):
    """Cosine amplitude and phase per nonnegative bin of a real signal's DFT."""
    size = len(spectrum)
    if not size:
        raise ValueError("Expected a nonempty spectrum")
    for k in range(size // 2 + 1):
        # DC and (for even lengths) Nyquist have no distinct conjugate partner.
        factor = 1 if k == 0 or 2 * k == size else 2
        yield k, factor * abs(spectrum[k]) / size, phase(spectrum[k])


@lru_cache(maxsize=8)
def _plan(size):
    """Reuse the permutation and complex rotations across overlapping frames."""
    if size < 1 or size & (size - 1):
        raise ValueError("Radix-2 FFT length must be a positive power of two")
    order = [0]
    stride = size
    while stride > 1:
        stride //= 2
        order += [index + stride for index in order]
    roots = tuple(exp(-1j * tau * i / size) for i in range(size // 2))
    return order, roots


def fft(samples, *, trace=None):
    """Radix-2 FFT. Optionally capture bit reversal and each completed stage."""
    size = len(samples)
    order, roots = _plan(size)
    result = [complex(samples[i]) for i in order]
    if trace is not None:
        trace["order"] = list(order)
        trace["stages"] = [result.copy()]
    half = 1
    while half < size:
        width = 2 * half
        rotations = roots[::size // width]
        for start in range(0, size, width):
            for j, rotation in enumerate(rotations, start):
                even = result[j]
                odd = rotation * result[j + half]
                result[j] = even + odd
                result[j + half] = even - odd
        if trace is not None:
            trace["stages"].append(result.copy())
        half = width
    return result


def hann(size):
    """Periodic Hann, not the symmetric window used in filter design."""
    if size < 2:
        raise ValueError("Hann window needs at least two samples")
    return [0.5 - 0.5 * cos(tau * n / size) for n in range(size)]


def stft(samples, size, hop):
    """Yield one-sided complex spectra, centered at 0, hop, ..., ceil(L/hop)*hop."""
    if not len(samples) or not 1 <= hop <= size:
        raise ValueError("Expected nonempty input and a hop between 1 and window size")
    _plan(size)
    window = hann(size)
    scale = 1 / sum(window)
    # Zero extension at both ends, then pad to a whole number of hops.
    half = size // 2
    padded = [0.0] * half + list(samples) + [0.0] * (half + (-len(samples)) % hop)
    for start in range(0, len(padded) - size + 1, hop):
        frame = [value * weight for value, weight in zip(padded[start:start + size], window)]
        yield [z * scale for z in fft(frame)[:half + 1]]


def decibels(spectrum):
    return [20 * log10(abs(z) + 1e-10) for z in spectrum]


def local_peaks(columns, threshold):
    """Thresholded 3x3 maxima minus their erosion, in frequency-major order."""
    if not len(columns):
        return []
    frames, bins = len(columns), len(columns[0])
    if any(len(column) != bins for column in columns):
        raise ValueError("All spectra must have the same number of bins")
    maxima = set()
    for t, column in enumerate(columns):
        for f, value in enumerate(column):
            if value <= threshold:
                continue
            # Repeating a boundary value cannot change a neighbourhood maximum.
            if all(value >= columns[i][j]
                   for i in range(max(0, t - 1), min(frames, t + 2))
                   for j in range(max(0, f - 1), min(bins, f + 2))):
                maxima.add((t, f))

    # Erosion uses a false border. Keep the outside rim of flat plateaus.
    peaks = [(t, f) for t, f in maxima
             if not all((i, j) in maxima for i in range(t - 1, t + 2)
                        for j in range(f - 1, f + 2))]
    # Pairing uses the input order to break ties between simultaneous peaks.
    return sorted(peaks, key=lambda point: (point[1], point[0]))
