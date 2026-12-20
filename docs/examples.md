# Prompt Examples

Copy-paste prompts for `agy`, `claude`, or `opencode` (passive RX-only). German version: [examples.de.md](examples.de.md). Back to [README](../README.md).

> [!WARNING]
> **DO NOT swap antennas while the HackRF One is powered on!**
> Always disconnect the USB cable before attaching, removing, or changing an antenna.
> - **ESD risk:** The RF front-end (RF switches, LNA/amp) has minimal ESD protection and is easily damaged by static discharge on the SMA center pin. Touch a grounded metal surface (and the SMA outer body first) before connecting an antenna.
> - **Bias-Tee / short-circuit risk:** This server never enables the amp (`-a 0`) or antenna port power (bias-tee), but hot-swapping can still short the SMA port if bias-tee was enabled externally, or destroy the TX amplifier when used with TX tools outside this server.

### Antenna Selection Guide

| Antenna | Frequency Range | Best Use Cases |
|---|---|---|
| **40MHz-860MHz Antenna** | 40-860 MHz | EMI hunting (30-500 MHz), FM (88-108 MHz), Airband (118-137 MHz), DAB+ (174-230 MHz), 433 MHz ISM |
| **40MHz-6GHz Telescopic Antenna** | 40-6000 MHz | Multi-band sweeps without swapping; adjust rod length to band (long for VHF/FM, medium for 433/868 MHz, short for 2.4-6 GHz / 5G n78) |
| **700MHz-2700MHz Antenna** | 700-2700 MHz | 868 MHz ISM (LoRa/Smart Home), LTE/GSM B20/B8/B3/B7, 2.4 GHz ISM/Wi-Fi fallback |
| **35dBi GSM/3G/4G Antenna** | ~700-2700 MHz | Weak indoor cellular downlink survey (LTE/GSM B20, B8, B3, B7); start with `gain_mode="safe"` to avoid 8-bit ADC overload |
| **2.4/5/5.8GHz Antenna** | 2.4 / 5 / 5.8 GHz | 2.4 GHz & 5 GHz Wi-Fi channel scans, Zigbee/BLE coexistence analysis |

### 1. RF Interference & EMI Hunting

- **Antenna:** `40MHz-860MHz Antenna` (alternative: `40MHz-6GHz Telescopic Antenna`, fully extended).

Compare a baseline sweep against an active device (e.g. switching power supply, LED driver, USB-C hub, inverter) to isolate broadband noise or spurious peaks:

```text
Run a 5-second baseline sweep from 30 to 500 MHz (bin_mhz=0.5, snr_threshold_db=10.0) and report the noise floor and top peaks. Then pause and ask me to switch the suspected power supply on. Once I confirm, run the exact same sweep again, compare both runs via get_run, and list the noise floor delta (dB) plus any newly appeared peaks and their duty cycles.
```

### 2. Wi-Fi Channel Occupancy Scan - 2.4 GHz & 5 GHz

- **Antenna:** `2.4/5/5.8GHz Antenna` (for 2.4 GHz only, `700MHz-2700MHz Antenna` also works).

Find the least congested Wi-Fi channel and check 2.4 GHz coexistence with Zigbee/BLE:

```text
Run a 10-second sweep across the 2.4 GHz Wi-Fi band (2400-2485 MHz, bin_mhz=1.0, snr_threshold_db=8.0). Map the detected peaks and duty_cycle values onto Wi-Fi channels 1 (2412 MHz), 6 (2437 MHz), 11 (2462 MHz), and 13 (2472 MHz), highlight continuous vs. bursty activity (avg_db vs. max_db), and recommend the cleanest Wi-Fi and Zigbee channel.
```

For 5 GHz:

```text
Sweep the 5 GHz Wi-Fi spectrum (5150-5850 MHz, seconds=10, bin_mhz=2.0, snr_threshold_db=8.0). Group active bins by U-NII-1 (Ch 36-48), U-NII-2/2e DFS (Ch 52-144), and U-NII-3 (Ch 149-165), and recommend the quietest 40/80 MHz channel block.
```

### 3. ISM / IoT Band Survey - 433 MHz & 868 MHz

- **Antenna:** `40MHz-860MHz Antenna` for 433 MHz and `700MHz-2700MHz Antenna` for 868 MHz - or `40MHz-6GHz Telescopic Antenna` for both without unplugging.

Detect wireless sensors, weather stations, key fobs, Homematic, or LoRaWAN activity in EU ISM bands:

```text
Run high-resolution 10-second sweeps on 432-436 MHz and 863-870 MHz with bin_mhz=0.25 and snr_threshold_db=8.0. Summarize active frequencies, peak power, and duty_cycle for each band. If a clear peak appears, check disk quota with get_sdr_status and capture a 3-second IQ recording at that center frequency (sample_rate_mhz=2.0, gain_mode="safe") for offline inspection (e.g. inspectrum or rtl_433).
```

### 4. Multi-Band Spectrum Inventory

- **Antenna:** `40MHz-6GHz Telescopic Antenna` (covers 88-870 MHz in one run; alternative: `40MHz-860MHz Antenna` for 88-436 MHz).

Survey multiple bands separately (so each band gets an accurate local 10th-percentile noise floor):

```text
Check hardware and quota with get_sdr_status, then run separate 5-second sweeps for: FM broadcast (88-108 MHz, bin_mhz=0.25), Airband (118-137 MHz, bin_mhz=0.25), DAB+ (174-230 MHz, bin_mhz=0.5), 433 MHz ISM (432-436 MHz, bin_mhz=0.25), and 868 MHz ISM (863-870 MHz, bin_mhz=0.25). Present a markdown table with noise_floor_db, active_bin_count, strongest peak, and likely service per band.
```

### 5. Antenna Placement & Reception A/B Test

- **Antenna:** `40MHz-860MHz Antenna` (alternative: `40MHz-6GHz Telescopic Antenna`, extended ~30-35 cm for DAB+ Band III). Unplug the HackRF One before swapping antennas.

Quantify signal-to-noise improvement across two antenna positions or two antennas on FM or DAB+:

```text
Run a 5-second DAB+ sweep (174-230 MHz, bin_mhz=0.5, snr_threshold_db=8.0) as position A. Then wait for me to reposition the antenna, run the same sweep as position B, and compare noise_floor_db, active_bin_count, and top-peak SNR (max_db - noise_floor_db) between both run IDs.
```

### 6. Cellular Downlink Site Survey

- **Antenna:** `35dBi GSM/3G/4G Antenna` (keep `gain_mode="safe"`) or `700MHz-2700MHz Antenna` for B20/B8/B3/B7. For 5G n78 (3400-3800 MHz), unplug the HackRF One and switch to `40MHz-6GHz Telescopic Antenna` (collapsed short).

Check which EU LTE/5G downlink bands have usable indoor signal before choosing or aiming an external antenna:

```text
Run separate 4-second sweeps (bin_mhz=1.0, snr_threshold_db=8.0) across common EU cellular downlink bands: B20 (791-821 MHz), B8 (925-960 MHz), B3 (1805-1880 MHz), B7 (2620-2690 MHz), and n78 (3400-3800 MHz). Rank the bands by peak margin above noise floor and active bin coverage.
```

### 7. Coarse-to-Fine Peak Zoom & Raw IQ Capture

- **Antenna:** `40MHz-860MHz Antenna` (alternative: `40MHz-6GHz Telescopic Antenna`, fully extended).

Chain discovery, fine resolution zoom, and passive `.cs8` recording:

```text
Sweep 88-108 MHz (seconds=3, bin_mhz=0.5) to find the strongest FM station. Zoom in +/-2 MHz around that peak with bin_mhz=0.25 for 3 seconds, then record a 2-second IQ capture (capture_iq, sample_rate_mhz=2.0, gain_mode="safe") centered on that frequency and return the .cs8 path and file size.
```

### 8. Run History Diff & Baseline Audit

- **Antenna:** None required (reads stored runs from `runs.db` only).

Inspect stored runs in `runs.db` without touching the hardware:

```text
Use list_runs(limit=10) to show my recent sweeps and IQ captures. Pick the two latest sweeps covering the same frequency range, fetch their full summaries with get_run, and report any new peaks, disappeared signals, or noise floor shifts.
```

### Tips

- **Separate bands for accurate noise floors:** `noise_floor_db` is the 10th percentile across the full sweep span. Prefer per-band sweeps over one 1-6000 MHz sweep.
- **Match `bin_mhz` to signal bandwidth:** `0.25-0.5 MHz` for narrowband (FM, Airband, 433/868 MHz ISM), `1.0-2.0 MHz` for wideband (Wi-Fi, LTE/5G).
- **Start with `gain_mode="safe"`:** The HackRF One has an 8-bit ADC; keep gain conservative (especially with the 35dBi antenna) to avoid overload and intermodulation.
- **Adjust `snr_threshold_db`:** `6-8 dB` for weak or bursty signals, `12-15 dB` in noisy indoor environments.
- **Observe local radio regulations** when decoding received signals.
