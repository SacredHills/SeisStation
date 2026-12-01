# Calibration

SeisStation keeps three things separate.

1. **Raw ADC counts** – what the instrument sends. Stored and exported unchanged.
2. **Instrument-calibrated values** – `(counts − zero offset) / sensitivity × calibration factor`.
3. **Display-only gain** – stylus gain, needle sensitivity, amplitude gain. These only change drawings.

## Nominal sensitivities

The station model selects nominal values (counts per m/s, m/s² or Pa) taken from the Raspberry Shake
[technical specifications](https://raspberryshake.org/media/global-technical-specifications.pdf), which
state a tolerance of about ±10 %. Choose model `Custom` to enter values from your station's response file.

The conversion is a flat-band sensitivity conversion. It is only meaningful within the flat part of the
instrument response and is **not** a deconvolution. Do not derive magnitudes from it.

## Drum scaling

Profiles are edited in **Settings → Drum Calibration**.

| Input units | Pen travel |
|---|---|
| Raw counts | `(counts − offset) × mm per count` |
| Physical | `(counts − offset) / sensitivity × factor × mm per unit` |

Then, in order: optional auto-zero (subtracts the mean of the preceding *auto-zero window*), display gains,
optional pen dynamics (second-order low-pass with a natural frequency and damping ratio), needle zero
adjustment, and limiting. With **Full needle travel** (the default) only the edges of the paper stop the
needle; with it off, the maximum deflection does (a limited trace is flat: reduce the gain).

Chart geometry: period `60 / RPM` s; paper speed `circumference × RPM / 60` mm/s; the number of rows on a
sheet is `(width − 24 mm margins) / advance`.

Drum circumference, RPM, advance and damping are drum settings; units, sensitivity, scales, zero offset and
gains belong to the named profile. **New copy** creates your own preset; **Restore profile defaults** and
**Restore defaults for this page** reset them. The same data and settings always produce the same trace.

## Checking your calibration

Compare against a known reference: record a signal of known amplitude, switch the waveform to physical
units and compare. Put any correction into *Calibration factor*, and note how you measured it.
