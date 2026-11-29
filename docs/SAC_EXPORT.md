# Recording, SAC export and import

## What is recorded

Original samples are stored; display filters, calibration and gains are never applied to files.

```
Recordings/
├── continuous/YYYY/MM/DD/AM.R0000.00.EHZ.YYYYMMDDTHH.mseed   hourly miniSEED per channel
├── continuous_SIMULATED/…                                    simulation data, kept apart
└── YYYY/MM/Event_YYYY-MM-DD_HHMMSS/        (Manual_… or SIM_…)
    ├── waveform.mseed
    ├── EHZ.sac, …                           one per channel and continuous stretch
    └── event_info.json
```

Event recordings include the configured pre-trigger and post-trigger time. While a recording is active it is
written to `waveform.mseed.part`; after a crash it is finalised at the next start and marked *interrupted*.
Continuous files older than the retention period are removed only if you set one. Continuous recording stops
when free disk space falls below the configured minimum.

## Exporting

*Recordings* or *Earthquake Events* → **Export…**: choose SAC, miniSEED or CSV, channels, and a time range.
The last N minutes of the live buffer can also be exported. Gaps are never filled: each stretch becomes its
own SAC file (`EHZ.sac`, `EHZ_02.sac`). Existing files are not overwritten.

## SAC headers

| Header | Content |
|---|---|
| `knetwk kstnm khole kcmpnm`, reference time, `delta npts b` | from the data |
| `stla stlo stel` | only if station coordinates are set |
| `kuser0 = COUNTS` | data are raw counts |
| `user0`, `kuser1 = CNTPERSI` | nominal sensitivity (counts per SI unit), when known |
| `evla evlo evdp mag o kevnm` | only when exporting an event with an associated USGS entry |
| `kuser2 = UNCONFRM` | that association is automatic and unconfirmed |
| `kuser2 = SIMULATD` | simulated data |

SAC stores 32-bit floats; 24-bit counts are represented exactly. Check headers with
**Inspect SAC headers**.

## Opening a SAC file as raw audio

For audio programs that only import raw data: **32-bit float, little-endian, mono, skip 632 bytes**. The file
holds one sample per recorded sample (usually 100 per second), so the import sample rate sets the speed
(8000 Hz is 80× faster). Values are raw counts, not −1 to 1: remove the DC offset and normalise. If the
program clips on import, export a WAV from the Audio Playback page instead.

## Importing

**Import files…** lists SAC or miniSEED files (they stay where they are; removing them from the list does not
delete them). Open them as waveform, spectrogram, drum replay or audio.

## WAV

WAV export on the Audio page is a sonification: 16-bit mono at the chosen sample rate, peak-normalised
before the gain is applied.
