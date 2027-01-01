#!/usr/bin/env python3
"""Compare a mix against a reference track and report the difference as EQ moves.

This is steps 1, 3 and 4 of the approach in the README: normalize, difference,
translate. Step 2 (extract) is here only as far as the comparison needs it —
band energy. Step 5 (validate) is separate and not started.

The output is deliberately not "this sounds different". It names the band, the
direction and the size, because that is the gap the project exists to close:
a beginner can hear that something is wrong but not where it lives.

Usage:
    python src/compare.py data/audio/m01_mine.wav data/audio/m01_ref.wav
"""

import sys
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import pyloudnorm as pyln

REPO = Path(__file__).resolve().parent.parent
FIGDIR = REPO / "results" / "figures"

# Analysis is capped below the codec rolloff of lossy reference material, so
# that a comparison never attributes a codec artifact to a mixing decision.
FMAX = 16000

# Both files are brought to the same integrated loudness before anything is
# compared. A mastered reference is typically 8-12 dB louder than a rough mix,
# and without this every band would read as "too quiet".
TARGET_LUFS = -23.0

# A difference smaller than this is not worth acting on. Below roughly 1.5 dB a
# broad EQ move is inside the range where two engineers would disagree anyway,
# so reporting it would be false precision.
THRESHOLD_DB = 1.5

# Band edges follow the vocabulary mixing engineers actually use, not equal
# divisions of the spectrum. A suggestion is only useful if it names a region
# the person already has a word for.
BANDS = [
    ("sub",        20,    60),
    ("low",        60,   120),
    ("low-mid",   120,   250),
    ("mud",       250,   500),
    ("mid",       500,  1000),
    ("upper-mid", 1000, 2000),
    ("presence",  2000, 4000),
    ("brilliance", 4000, 8000),
    ("air",       8000, FMAX),
]

# What a build-up in each band usually sounds like. Used to turn a number into
# a sentence; these are the standard descriptions, not findings of this project.
CHARACTER = {
    "sub":        "rumble and room noise",
    "low":        "weight and body",
    "low-mid":    "boxiness",
    "mud":        "muddiness — the most common complaint in an untreated mix",
    "mid":        "the honky, nasal region",
    "upper-mid":  "attack and intelligibility, and listener fatigue if overdone",
    "presence":   "clarity and definition",
    "brilliance": "detail and sibilance",
    "air":        "openness",
}


def load(path):
    """Load as mono at the file's own sample rate.

    Same as inspect_audio.load: librosa resamples to 22050 Hz by default, which
    would throw away everything above 11 kHz. Mono because spectral balance is
    the question here; stereo width comes later.
    """
    y, sr = librosa.load(path, sr=None, mono=True)
    return y, sr


def normalize_loudness(y, sr, target=TARGET_LUFS):
    """Bring the signal to a fixed integrated loudness (ITU-R BS.1770 / EBU R128).

    Returns the normalized signal and the loudness it started at, because the
    starting value is worth printing: it shows how much of an apparent
    difference was only level.
    """
    meter = pyln.Meter(sr)
    loudness = meter.integrated_loudness(y)
    if not np.isfinite(loudness):
        raise ValueError("could not measure loudness — the file may be silent")
    return pyln.normalize.loudness(y, loudness, target), loudness


def average_power_spectrum(y, sr, n_fft=8192):
    """Mean power in each frequency bin over the whole file.

    inspect_audio.average_spectrum normalizes to each file's own peak, which is
    right for looking at one file and wrong here: it would erase exactly the
    difference we are trying to measure. After loudness matching the absolute
    levels are comparable, so they are kept.
    """
    S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=n_fft // 4))
    power = (S ** 2).mean(axis=1)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    return freqs, power


def band_levels(freqs, power):
    """Total energy in each band, in dB.

    Summing power rather than averaging dB: a band is the energy it contains,
    and averaging decibels would weight a narrow spike the same as a wide shelf.
    """
    out = {}
    for name, lo, hi in BANDS:
        sel = (freqs >= lo) & (freqs < hi)
        if not sel.any():
            out[name] = np.nan
            continue
        out[name] = 10 * np.log10(power[sel].sum() + 1e-20)
    return out


def compare(mix_path, ref_path):
    y_mix, sr_mix = load(mix_path)
    y_ref, sr_ref = load(ref_path)

    for path, sr in ((mix_path, sr_mix), (ref_path, sr_ref)):
        if sr / 2 < FMAX:
            print(f"  ! {Path(path).name} has no content above {sr // 2} Hz; "
                  f"the top band is incomplete")

    y_mix, lufs_mix = normalize_loudness(y_mix, sr_mix)
    y_ref, lufs_ref = normalize_loudness(y_ref, sr_ref)

    f_mix, p_mix = average_power_spectrum(y_mix, sr_mix)
    f_ref, p_ref = average_power_spectrum(y_ref, sr_ref)

    lv_mix = band_levels(f_mix, p_mix)
    lv_ref = band_levels(f_ref, p_ref)

    # Positive means the mix carries more energy there than the reference does.
    diffs = {name: lv_mix[name] - lv_ref[name] for name, _, _ in BANDS}

    # Loudness matching applies a single gain to the whole file, so energy added
    # in one band raises the measured loudness and the compensating gain lowers
    # every other band. A single 350 Hz boost would come out as "muddy, and also
    # lift six other bands", which is not what an engineer would say. Subtracting
    # the median isolates the shape of the imbalance from that shift, and the
    # median itself is reported as the overall level offset.
    # Verified against plain broadband RMS matching on a synthetic pair: the same
    # spurious bands appear, so K-weighting changes the size of the shift (and
    # reverses its sign below ~100 Hz) but is not what causes it. An earlier
    # version of this comment blamed K-weighting for the effect itself.
    # Not a "tilt": in audio that word means a low-to-high slope, and what the median
    # removes is a constant offset across bands.
    offset = float(np.median(list(diffs.values())))
    shape = {name: d - offset for name, d in diffs.items()}

    return {
        "lufs": (lufs_mix, lufs_ref),
        "diffs": diffs,
        "shape": shape,
        "offset": offset,
        "spectra": ((f_mix, p_mix), (f_ref, p_ref)),
        "names": (Path(mix_path).stem, Path(ref_path).stem),
    }


def report(result):
    lufs_mix, lufs_ref = result["lufs"]
    diffs, shape, offset = result["diffs"], result["shape"], result["offset"]

    print("\nloudness before matching")
    print(f"  mix         {lufs_mix:7.1f} LUFS")
    print(f"  reference   {lufs_ref:7.1f} LUFS")
    print(f"  both normalized to {TARGET_LUFS:.1f} LUFS before comparison")

    if abs(offset) > 0.5:
        where = "above" if offset > 0 else "below"
        note = (f"across the band set the mix sits {where} the reference "
                f"even after loudness matching")
    else:
        note = "the band set already matches the reference closely"
    print(f"\noverall level offset   {offset:+.1f} dB   ({note})")
    print("suggestions below are relative to that offset, not to zero")

    print("\nband balance — mix relative to reference")
    print(f"  {'band':<14} {'':<11} {'raw':>7}  {'vs offset':>10}")
    for name, lo, hi in BANDS:
        d, s = diffs[name], shape[name]
        mark = ""
        if s > THRESHOLD_DB:
            mark = "cut"
        elif s < -THRESHOLD_DB:
            mark = "boost"
        span = f"{lo}-{hi} Hz"
        print(f"  {span:<14} {name:<11} {d:+6.1f}  {s:+7.1f} dB   {mark}")

    actionable = sorted(
        (abs(s), n, s) for n, s in shape.items() if abs(s) > THRESHOLD_DB
    )[::-1]

    print("\nsuggestions")
    if not actionable:
        print(f"  No band differs from the reference by more than "
              f"{THRESHOLD_DB} dB. The balance already matches.")
        return

    for _, name, s in actionable:
        lo, hi = next((l, h) for n, l, h in BANDS if n == name)
        direction = "above" if s > 0 else "below"
        move = "Cutting" if s > 0 else "Boosting"
        print(f"  {lo}-{hi} Hz stands {abs(s):.1f} dB {direction} where the rest "
              f"of this mix sits against the reference.")
        print(f"    This is {CHARACTER[name]}. {move} here is the move to try first.\n")


def plot(result):
    FIGDIR.mkdir(parents=True, exist_ok=True)
    (f_mix, p_mix), (f_ref, p_ref) = result["spectra"]
    mix_name, ref_name = result["names"]
    diffs = result["diffs"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 8))

    for freqs, power, label, style in (
        (f_mix, p_mix, f"mix — {mix_name}", "-"),
        (f_ref, p_ref, f"reference — {ref_name}", "--"),
    ):
        keep = (freqs >= 20) & (freqs <= FMAX)
        db = 10 * np.log10(power[keep] + 1e-20)
        ax1.semilogx(freqs[keep], db, style, linewidth=1, label=label)

    ax1.set_xlim(20, FMAX)
    ax1.set_xlabel("Frequency (Hz)")
    ax1.set_ylabel("Power (dB, loudness-matched)")
    ax1.set_title("Long-term average spectrum")
    ax1.grid(True, which="both", alpha=0.3)
    ax1.legend(fontsize=9)
    ax1.axvspan(250, 500, alpha=0.1, color="tab:orange")

    names = [n for n, _, _ in BANDS]
    vals = [result["shape"][n] for n in names]
    colors = ["tab:red" if v > THRESHOLD_DB
              else "tab:blue" if v < -THRESHOLD_DB
              else "tab:gray" for v in vals]
    ax2.bar(names, vals, color=colors)
    ax2.axhline(0, color="black", linewidth=0.8)
    for s in (THRESHOLD_DB, -THRESHOLD_DB):
        ax2.axhline(s, color="gray", linestyle=":", linewidth=0.8)
    ax2.set_ylabel("Deviation from the overall level offset (dB)")
    ax2.set_title(f"Band difference — red = cut, blue = boost, "
                  f"gray = within {THRESHOLD_DB} dB")
    ax2.tick_params(axis="x", rotation=30)
    ax2.grid(True, axis="y", alpha=0.3)

    fig.tight_layout()
    out = FIGDIR / f"{mix_name}_vs_{ref_name}.png"
    fig.savefig(out, dpi=140)
    print(f"wrote {out.relative_to(REPO)}")


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: python src/compare.py <mix> <reference>")

    mix_path, ref_path = sys.argv[1], sys.argv[2]
    for p in (mix_path, ref_path):
        if not Path(p).is_file():
            sys.exit(f"not a file: {p}")

    result = compare(mix_path, ref_path)
    report(result)
    plot(result)


if __name__ == "__main__":
    main()
