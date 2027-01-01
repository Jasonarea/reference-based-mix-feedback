# Reference-Based Mix Feedback

Turning the spectral distance between a rough mix and a reference track into
mixing guidance a beginner can act on.

**Status:** steps 1, 3 and 4 implemented in [`src/compare.py`](src/compare.py); step 5 not started (see [Milestones](../../milestones)) · **Last updated:** 1 January 2027

---

## Research question

> Can the spectral difference between an amateur mix and a reference track be
> translated into specific, actionable mixing guidance — and does that guidance
> agree with what an experienced engineer actually does to the same mix?

## Motivation

Getting a mix to sound right seems to require either expensive plugins or an ear
trained well enough to get there with stock tools. Without either, a producer is
stuck knowing something is wrong but not what, or where. Reference tracks are the
standard advice for closing that gap, but comparing by ear is exactly the skill
the beginner doesn't have yet.

This project asks whether the comparison can be made explicit. Not "does this
sound like the reference" but "your 200–500 Hz band sits 4 dB above the
reference; that region is where the muddiness you're hearing lives."

## Approach

1. **Normalize.** ✅ Reference tracks are mastered and will be far louder than a
   rough mix. Without loudness matching, every comparison is dominated by level.
   Implemented with `pyloudnorm` (ITU-R BS.1770 / EBU R128), both files to −23 LUFS.
2. **Extract.** ◐ Band energy distribution is implemented: Welch-averaged STFT
   (8192-point Hann window, 75% overlap), power summed into nine bands named for
   the regions engineers work in. Spectral centroid, rolloff, flatness, dynamic
   range and stereo width are not.
3. **Difference.** ✅ Compare the mix against the reference band by band.
4. **Translate.** ✅ Map differences that exceed a threshold (1.5 dB) onto concrete
   suggestions, with the band, the direction, and the magnitude stated.
5. **Validate.** ✗ Run the system on mixes that an instructor later revised, and
   check whether the suggested direction matches the revision actually made.

Step 5 is what keeps this from being a plausible-sounding heuristic. The
validation pairs are limited in number and that limit is reported, not hidden.

One correction came out of building step 3. Loudness matching applies a single
gain to the whole file, so energy added in one band raises the measured loudness
and the gain that compensates for it lowers every other band: a synthetic pair
with a single +5 dB bell at 350 Hz came out as "muddy, and also lift six other
bands." Matching by plain broadband RMS instead of BS.1770 produces the same
spurious bands, so K-weighting changes the size of the shift — and reverses its
sign below roughly 100 Hz — but is not what causes it. Differences are now reported
twice — raw against the loudness-matched reference, and relative to the median
band difference. The median is reported separately as the overall level offset.
It is not a *tilt*: in audio that word means a low-to-high slope, and what the
median removes is a constant offset across bands.

## Running it

```bash
pip install -r requirements.txt
python src/compare.py data/audio/my_mix.wav data/audio/reference.wav
```

Prints the loudness of each file before matching, the overall level offset, a
per-band table, and the suggestions; writes a two-panel figure to
`results/figures/`. A browser version that needs no install is at
[jasonarea.github.io/mixcheck](https://jasonarea.github.io/mixcheck/) — it runs
the same analysis in the tab, with no upload.

## Data

| Role | Source | Notes |
|---|---|---|
| Mixes under analysis | Own recordings and coursework | TBD |
| Reference tracks | Commercial releases in comparable styles | Not redistributed |
| Validation pairs | Coursework mixes with an instructor's revision | TBD, small n |

**No audio is distributed in this repository.** Reference material is
commercially released, and the coursework contains an instructor's work and the
author's unreleased material. See [`data/README.md`](data/README.md) for what is
published instead.

## Results

Nothing on real material yet. What exists is a synthetic check of the
normalization bias described above, in
[`tests/test_normalization_bias.py`](tests/test_normalization_bias.py). It builds
one pair of files differing by a single peaking bell, matches them twice — once
by BS.1770 integrated loudness and once by plain broadband RMS — and compares the
band differences.

```
$ python -m pytest tests/ -q -s

band           BS.1770   plain RMS        boost at   BS.1770     RMS   difference
----------------------------------        -----------------------------------
sub             -1.45      -1.09           40 Hz      -0.283  -0.671      +0.389
low             -0.00      +0.36          350 Hz      -0.811  -0.654      -0.157
low-mid         +2.44      +2.80            1 kHz     -1.032  -0.647      -0.384
mud             +3.92      +4.28            8 kHz     -1.485  -0.526      -0.959
mid             +2.45      +2.81
upper-mid       +0.03      +0.39          (+5 dB bell, Q=1, at each frequency:
presence        -1.31      -0.96           the gain each measure asks for, and
brilliance      -1.76      -1.41           how much of it K-weighting accounts
air             -1.89      -1.53           for)

bands over the 1.5 dB threshold: BS.1770 5, plain RMS 4
```

Three things follow.

1. **The bias is not caused by K-weighting.** The spurious bands appear under
   unweighted RMS matching too. The cause is that matching applies a single gain
   to the whole file.
2. **K-weighting scales the shift, and can reverse it.** Its contribution grows
   with frequency and changes sign at 40 Hz, where the K-weighting high-pass
   makes low-frequency energy count for less than it does unweighted.
3. **The median correction is independent of the measure**, which is what it
   should be if what it removes is a gain. It does not rescue everything: a wide
   boost genuinely changes the relationship between distant bands, and those
   still register after the correction. Only a constant offset is removed.

This is a test of the arithmetic, not of the suggestions. Whether any of this
corresponds to a useful mixing decision is step 5, and untouched.

## Limitations

Spectral proximity to a reference is not the same as a good mix;
instrumentation differences shift what the target should be; the validation set
is small; agreement in direction is weaker evidence than agreement in magnitude.

## Repository structure

```
data/        manifest and documentation (audio excluded)
src/         normalization, feature extraction, suggestion logic
notebooks/   exploratory analysis
results/     computed metrics and figures
paper/       write-up draft
```

## Reproducing

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

TBD — entry point and usage.

## License

Code: MIT. Analysis of copyrighted reference material is limited to derived
numerical features; no audio is redistributed.
