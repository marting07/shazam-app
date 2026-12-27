import unittest

import numpy as np
from scipy import ndimage, signal
from scipy.fft import fft

import educational_dsp as edu
import fingerprint as fp


class EducationalDSPTests(unittest.TestCase):
    def test_real_cosines_recover_phase_dc_and_nyquist(self):
        for size in (1, 7, 8, 128):
            n = np.arange(size)
            for samples in (np.zeros(size), (-1.)**n, np.full(size, -0.3),
                            np.random.default_rng(19).normal(size=size)):
                terms = list(edu.real_components(edu.dft(samples.tolist())))
                self.assertEqual(len(terms), size // 2 + 1)
                rebuilt = sum(a * np.cos(2*np.pi*k*n/size + phi) for k, a, phi in terms)
                np.testing.assert_allclose(rebuilt, samples, atol=1e-12)

    def test_trace_captures_every_butterfly_and_keeps_cached_order_private(self):
        samples = list(range(128))
        trace = {}
        final = edu.fft(samples, trace=trace)
        self.assertEqual(trace["order"], [int(f"{n:07b}"[::-1], 2) for n in samples])
        stages = trace["stages"]
        self.assertEqual(len(stages), 8)
        self.assertEqual(stages[0], [samples[n] for n in trace["order"]])
        for stage, (before, after) in enumerate(zip(stages, stages[1:])):
            half = 2**stage
            for i in range(len(samples)):
                if i & half:
                    continue
                rotated = before[i + half] * np.exp(-1j*np.pi*(i % half)/half)
                self.assertAlmostEqual(after[i], before[i] + rotated)
                self.assertAlmostEqual(after[i + half], before[i] - rotated)
        self.assertEqual(stages[-1], final)
        trace["order"].clear()
        self.assertEqual(edu.fft(samples), final)

    def test_direct_and_fast_transforms_preserve_phase_and_scale(self):
        rng = np.random.default_rng(42)
        for size in (1, 2, 8, 64, 128):
            samples = (rng.normal(size=size) + 1j * rng.normal(size=size)).tolist()
            with self.subTest(size=size):
                expected = fft(samples)
                np.testing.assert_allclose(edu.dft(samples), expected, atol=1e-11)
                np.testing.assert_allclose(edu.fft(samples), expected, atol=1e-12)
        np.testing.assert_allclose(edu.dft([1, 2, 3]), fft([1, 2, 3]))

    def test_invalid_inputs(self):
        for data in ([], [1, 2, 3]):
            with self.assertRaises(ValueError):
                edu.fft(data)
        for hop in (0, -1, 9):
            with self.assertRaises(ValueError):
                list(edu.stft([0.0] * 9, 8, hop))
        with self.assertRaises(ValueError):
            edu.local_peaks([[1], [1, 2]], 0)

    def test_periodic_hann(self):
        for size in (2, 5, 16, 4096):
            np.testing.assert_allclose(edu.hann(size), signal.windows.hann(size, sym=False),
                                       atol=1e-15)

    def test_padded_complex_spectra_include_first_and_last_samples(self):
        for length, size, hop in [(8, 8, 8), (37, 16, 3), (4411, 4096, 512)]:
            samples = np.random.default_rng(42).normal(size=length)
            samples[0], samples[-1] = 5, -7
            _, _, reference = signal.stft(samples, nperseg=size, noverlap=size-hop)
            actual = list(edu.stft(samples.tolist(), size, hop))
            np.testing.assert_allclose(np.array(actual).T, reference, atol=1e-13)
            np.testing.assert_allclose(edu.decibels(actual[0]),
                                       20 * np.log10(abs(reference[:, 0]) + 1e-10), atol=1e-10)

    def test_maxima_on_borders_plateaus_and_strict_threshold(self):
        for columns in (np.ones((5, 6)), np.zeros((3, 4)),
                        np.random.default_rng(42).integers(-1, 4, (32, 32))):
            mags = columns.T
            mask = (mags == ndimage.maximum_filter(mags, size=3)) & (mags > 0)
            mask ^= ndimage.binary_erosion(mask, structure=np.ones((3, 3)))
            expected = [(t, f) for f, t in np.argwhere(mask)]
            self.assertEqual(edu.local_peaks(columns.tolist(), 0), expected)

    def test_manual_front_end_matches_production_coordinates_and_hashes(self):
        audio = np.random.default_rng(42).normal(size=12000).astype(np.float32)
        expected = fp._compute_constellation_map(audio, fp.FINGERPRINT_SAMPLE_RATE)
        frames = edu.stft(audio.tolist(), fp.FINGERPRINT_WINDOW_SIZE, fp.FINGERPRINT_HOP_LENGTH)
        actual = np.array(edu.local_peaks([edu.decibels(z) for z in frames],
                                          fp.FINGERPRINT_AMP_MIN))
        self.assertGreater(len(actual), 0)
        np.testing.assert_array_equal(actual, expected)
        self.assertEqual(fp._generate_hashes(actual), fp._generate_hashes(expected))
