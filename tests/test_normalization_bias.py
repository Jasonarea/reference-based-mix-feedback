"""Why a single-band boost made every other band read as too quiet.

The first version of the suggestion logic reported a +5 dB bell at 350 Hz and
then recommended boosting six bands that had not been touched. The comment in
`compare.py` originally blamed K-weighting in the ITU-R BS.1770 loudness
measure. That explanation was wrong.

This test isolates the cause. It builds one synthetic pair, matches it twice --
once by BS.1770 integrated loudness, once by plain broadband RMS with no
weighting at all -- and compares the resulting band differences.

    If K-weighting were the cause, the RMS-matched pair would not show the
    spurious bands.

It does. The cause is that loudness matching applies a single gain to the whole
file: energy added in one band raises the measured level, and the gain that
compensates for it lowers every other band. K-weighting only changes the size of
that shift, and below roughly 100 Hz it reverses its sign, because the
K-weighting high-pass makes low-frequency energy count for less.

Run:  python -m pytest tests/ -s
"""
import sys
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from compare import BANDS, THRESHOLD_DB, average_power_spectrum, band_levels  # noqa: E402

SR = 48000
DURATION_S = 20.0
SEED = 7


def pink_noise(n, rng):
    """Noise with a 1/f magnitude slope, as a stand-in for a music spectrum."""
    w = rng.standard_normal(n)
    W = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1 / SR)
    W[1:] /= np.sqrt(f[1:])
    W[0] = 0.0
    y = np.fft.irfft(W, n=n)
    return y / (np.max(np.abs(y)) * 1.05)


def peaking_bell(y, fc, gain_db, q):
    """RBJ peaking EQ -- the one control we change between the two files."""
    A = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * fc / SR
    alpha = np.sin(w0) / (2 * q)
    b = np.array([1 + alpha * A, -2 * np.cos(w0), 1 - alpha * A])
    a = np.array([1 + alpha / A, -2 * np.cos(w0), 1 - alpha / A])
    return signal.lfilter(b / a[0], a / a[0], y)


def band_diff(mix, ref):
    f_mix, p_mix = average_power_spectrum(mix, SR)
    f_ref, p_ref = average_power_spectrum(ref, SR)
    lv_mix = band_levels(f_mix, p_mix)
    lv_ref = band_levels(f_ref, p_ref)
    return np.array([lv_mix[name] - lv_ref[name] for name, _, _ in BANDS])


def match_lufs(y, target=-23.0):
    meter = pyln.Meter(SR)
    return y * 10 ** ((target - meter.integrated_loudness(y)) / 20)


def match_rms(y, target=-23.0):
    level = 20 * np.log10(np.sqrt(np.mean(y ** 2)))
    return y * 10 ** ((target - level) / 20)


def _pair(fc, gain_db, q):
    rng = np.random.default_rng(SEED)
    ref = pink_noise(int(SR * DURATION_S), rng)
    return peaking_bell(ref, fc, gain_db, q), ref


def test_spurious_bands_survive_unweighted_matching():
    """The effect is present with plain RMS matching, so K-weighting is not the cause."""
    mix, ref = _pair(fc=350, gain_db=6.0, q=0.4)
    d_lufs = band_diff(match_lufs(mix), match_lufs(ref))
    d_rms = band_diff(match_rms(mix), match_rms(ref))

    print(f"\n{'band':<12}{'BS.1770':>10}{'plain RMS':>12}")
    print("-" * 34)
    for (name, _, _), a, b in zip(BANDS, d_lufs, d_rms):
        print(f"{name:<12}{a:>+9.2f}{b:>+11.2f}")

    over_lufs = int((np.abs(d_lufs) > THRESHOLD_DB).sum())
    over_rms = int((np.abs(d_rms) > THRESHOLD_DB).sum())
    print(f"\nbands over the {THRESHOLD_DB} dB threshold: "
          f"BS.1770 {over_lufs}, plain RMS {over_rms}")

    # One band was modified. Anything beyond it is an artefact of the matching.
    assert over_rms > 1, "expected the unweighted case to show spurious bands too"
    assert abs(over_lufs - over_rms) <= 1, (
        "K-weighting should change the size of the effect, not create it"
    )


def test_median_correction_works_under_both_measures():
    """The fix is independent of the measure, which is the point: it removes a gain."""
    mix, ref = _pair(fc=350, gain_db=6.0, q=0.4)
    names = [name for name, _, _ in BANDS]
    for label, matcher in (("BS.1770", match_lufs), ("plain RMS", match_rms)):
        d = band_diff(matcher(mix), matcher(ref))
        shape = d - np.median(d)
        flagged = {n for n, v in zip(names, shape) if abs(v) > THRESHOLD_DB}
        print(f"{label:<10} after median correction: {sorted(flagged)}")
        assert "mud" in flagged, f"{label}: the injected band should survive correction"
        assert "sub" not in flagged and "low" not in flagged, (
            f"{label}: untouched low bands should not be flagged"
        )


def test_kweighting_contribution_varies_with_frequency():
    """Quantify what K-weighting actually does: it scales the shift, and can flip it."""
    meter = pyln.Meter(SR)
    print(f"\n{'boost at':<12}{'BS.1770':>10}{'RMS':>9}{'difference':>13}")
    print("-" * 44)
    contributions = {}
    for fc in (40, 350, 1000, 8000):
        mix, ref = _pair(fc=fc, gain_db=5.0, q=1.0)
        g_lufs = meter.integrated_loudness(ref) - meter.integrated_loudness(mix)
        rms = lambda y: 20 * np.log10(np.sqrt(np.mean(y ** 2)))  # noqa: E731
        g_rms = rms(ref) - rms(mix)
        contributions[fc] = g_lufs - g_rms
        print(f"{str(fc) + ' Hz':<12}{g_lufs:>+9.3f}{g_rms:>+8.3f}{g_lufs - g_rms:>+12.3f}")

    # Below the K-weighting high-pass, low-frequency energy counts for less, so the
    # required gain is smaller than the unweighted one -- the contribution changes sign.
    assert contributions[40] > 0 > contributions[8000], (
        "expected the K-weighting contribution to reverse sign between 40 Hz and 8 kHz"
    )
