# Prompt-Beispiele

Prompts zum Kopieren für `agy`, `claude` oder `opencode` (passiv, nur RX). English version: [examples.md](examples.md). Zurück zur [README](../README.md).

> [!WARNING]
> **Antenne NIEMALS im eingeschalteten Betrieb wechseln!**
> Trenne immer zuerst das USB-Kabel des HackRF One, bevor du eine Antenne an- oder abschraubst.
> - **ESD-Risiko:** Das RF-Frontend (RF-Switches, LNA/Amp) hat kaum ESD-Schutz und wird durch statische Entladung am SMA-Innenleiter leicht zerstört. Vorher ein geerdetes Metallteil (und zuerst den SMA-Außenkörper) berühren.
> - **Bias-Tee / Kurzschluss:** Dieser Server aktiviert weder Amp (`-a 0`) noch Antennen-Speisespannung (Bias-Tee). Beim Hot-Swap drohen dennoch Kurzschlüsse bei extern aktivem Bias-Tee oder Schäden am TX-Verstärker bei TX-Betrieb außerhalb dieses Servers.

### Antennen-Übersicht

| Antenne | Frequenzbereich | Einsatz |
|---|---|---|
| **40MHz-860MHz Antenna** | 40-860 MHz | EMI hunting (30-500 MHz), FM (88-108 MHz), Airband (118-137 MHz), DAB+ (174-230 MHz), 433 MHz ISM |
| **40MHz-6GHz Telescopic Antenna** | 40-6000 MHz | Multi-band sweeps without swapping; adjust rod length to band (long for VHF/FM, medium for 433/868 MHz, short for 2.4-6 GHz / 5G n78) |
| **700MHz-2700MHz Antenna** | 700-2700 MHz | 868 MHz ISM (LoRa/Smart Home), LTE/GSM B20/B8/B3/B7, 2.4 GHz ISM/Wi-Fi fallback |
| **35dBi GSM/3G/4G Antenna** | ~700-2700 MHz | Weak indoor cellular downlink survey (LTE/GSM B20, B8, B3, B7); start with `gain_mode="safe"` to avoid 8-bit ADC overload |
| **2.4/5/5.8GHz Antenna** | 2.4 / 5 / 5.8 GHz | 2.4 GHz & 5 GHz Wi-Fi channel scans, Zigbee/BLE coexistence analysis |

### 1. Störersuche / EMV-Check

- **Antenne:** `40MHz-860MHz Antenna` (alternativ `40MHz-6GHz Telescopic Antenna`, voll ausgezogen).

Baseline-Sweep mit aktivem Gerät vergleichen (z. B. Schaltnetzteil, LED-Treiber, USB-C-Hub, Wechselrichter), um Breitbandrauschen oder Störpeaks zu isolieren:

```text
Führe einen 5-Sekunden-Baseline-Sweep von 30 bis 500 MHz durch (`bin_mhz=0.5`, `snr_threshold_db=10.0`) und nenne Rauschpegel sowie Top-Peaks. Pausiere danach und bitte mich, das verdächtige Netzteil einzuschalten. Nach meiner Bestätigung wiederhole den identischen Sweep, vergleiche beide Läufe via `get_run` und liste die Änderung des Rauschpegels (dB) sowie neue Peaks und deren Duty-Cycle auf.
```

### 2. WLAN-Kanal-Scan

- **Antenne:** `2.4/5/5.8GHz Antenna` (nur 2,4 GHz: alternativ `700MHz-2700MHz Antenna`).

Freiesten WLAN-Kanal finden und 2,4-GHz-Koexistenz mit Zigbee/BLE prüfen:

```text
Führe einen 10-Sekunden-Sweep im 2,4-GHz-WLAN-Band durch (2400-2485 MHz, `bin_mhz=1.0`, `snr_threshold_db=8.0`). Ordne Peaks und `duty_cycle` den WLAN-Kanälen 1 (2412 MHz), 6 (2437 MHz), 11 (2462 MHz) und 13 (2472 MHz) zu, unterscheide Dauer- vs. Burst-Signale (`avg_db` vs. `max_db`) und empfiehl den freiesten WLAN- und Zigbee-Kanal.
```

Für 5 GHz:

```text
Scanne das 5-GHz-WLAN-Spektrum (5150-5850 MHz, `seconds=10`, `bin_mhz=2.0`, `snr_threshold_db=8.0`). Gruppiere aktive Bins nach U-NII-1 (Kanal 36-48), U-NII-2/2e DFS (Kanal 52-144) und U-NII-3 (Kanal 149-165) und empfiehl den ruhigsten 40/80-MHz-Kanalblock.
```

### 3. Smart-Home- & LoRa-Analyse

- **Antenne:** 433 MHz: `40MHz-860MHz Antenna`, 868 MHz: `700MHz-2700MHz Antenna` - oder beide ohne Umstecken mit `40MHz-6GHz Telescopic Antenna`.

Funksensoren, Wetterstationen, Funkschlüssel, Homematic oder LoRaWAN in EU-ISM-Bändern erkennen:

```text
Führe hochauflösende 10-Sekunden-Sweeps für 432-436 MHz und 863-870 MHz mit `bin_mhz=0.25` und `snr_threshold_db=8.0` durch. Fasse aktive Frequenzen, Peak-Pegel und `duty_cycle` je Band zusammen. Bei einem klaren Peak prüfe die Disk-Quota via `get_sdr_status` und starte eine 3-Sekunden-IQ-Aufnahme auf der Mittenfrequenz (`sample_rate_mhz=2.0`, `gain_mode="safe"`) für die Offline-Analyse (z. B. `inspectrum` oder `rtl_433`).
```

### 4. Breitband-Spektrum-Inventur

- **Antenne:** `40MHz-6GHz Telescopic Antenna` (deckt 88-870 MHz ab; alternativ `40MHz-860MHz Antenna` für 88-436 MHz).

Mehrere Bänder getrennt vermessen (damit jedes Band einen eigenen 10.-Perzentil-Rauschpegel erhält):

```text
Prüfe Hardware und Speicher mit `get_sdr_status` und führe danach getrennte 5-Sekunden-Sweeps durch für: UKW (88-108 MHz, `bin_mhz=0.25`), Flugfunk (118-137 MHz, `bin_mhz=0.25`), DAB+ (174-230 MHz, `bin_mhz=0.5`), 433-MHz-ISM (432-436 MHz, `bin_mhz=0.25`) und 868-MHz-ISM (863-870 MHz, `bin_mhz=0.25`). Erstelle eine Markdown-Tabelle mit `noise_floor_db`, `active_bin_count`, stärkstem Peak und wahrscheinlichem Funkdienst je Band.
```

### 5. Antennen- & Empfangsvergleich

- **Antenne:** `40MHz-860MHz Antenna` (alternativ `40MHz-6GHz Telescopic Antenna`, ca. 30-35 cm ausgezogen für DAB+ Band III). Vor Antennenwechsel HackRF One abstecken.

SNR-Verbesserung zwischen zwei Antennenpositionen oder zwei Antennen bei UKW oder DAB+ quantifizieren:

```text
Führe einen 5-Sekunden-DAB+-Sweep (174-230 MHz, `bin_mhz=0.5`, `snr_threshold_db=8.0`) als Position A durch. Warte danach, bis ich die Antenne umgestellt habe, wiederhole den Sweep als Position B und vergleiche `noise_floor_db`, `active_bin_count` sowie Peak-SNR (`max_db - noise_floor_db`) beider Run-IDs.
```

### 6. Mobilfunk-Band-Check

- **Antenne:** `35dBi GSM/3G/4G Antenna` (`gain_mode="safe"` beibehalten) oder `700MHz-2700MHz Antenna` für B20/B8/B3/B7. Für 5G n78 (3400-3800 MHz) HackRF One abstecken und `40MHz-6GHz Telescopic Antenna` (kurz eingeschoben) verwenden.

Prüfen, welche EU-LTE/5G-Downlink-Bänder indoor nutzbar sind, bevor eine Außenantenne gewählt oder ausgerichtet wird:

```text
Führe getrennte 4-Sekunden-Sweeps (`bin_mhz=1.0`, `snr_threshold_db=8.0`) über gängige EU-Mobilfunk-Downlink-Bänder durch: B20 (791-821 MHz), B8 (925-960 MHz), B3 (1805-1880 MHz), B7 (2620-2690 MHz) und n78 (3400-3800 MHz). Sortiere die Bänder nach Pegelreserve über dem Rauschpegel und Belegung der aktiven Bins.
```

### 7. Peak-Zoom & IQ-Aufzeichnung

- **Antenne:** `40MHz-860MHz Antenna` (alternativ `40MHz-6GHz Telescopic Antenna`, voll ausgezogen).

Suche, Fein-Zoom und passive `.cs8`-Aufnahme verketten:

```text
Scanne 88-108 MHz (`seconds=3`, `bin_mhz=0.5`), um den stärksten UKW-Sender zu finden. Zoome +/-2 MHz um diesen Peak mit `bin_mhz=0.25` für 3 Sekunden hinein, starte anschließend eine 2-Sekunden-IQ-Aufnahme (`capture_iq`, `sample_rate_mhz=2.0`, `gain_mode="safe"`) auf dieser Frequenz und gib Pfad und Dateigröße der `.cs8`-Datei zurück.
```

### 8. Verlaufsvergleich

- **Antenne:** Keine erforderlich (liest nur gespeicherte Läufe aus `runs.db`).

Gespeicherte Läufe in `runs.db` ohne Hardwarezugriff auswerten:

```text
Nutze `list_runs(limit=10)` für die letzten Sweeps und IQ-Aufnahmen. Wähle die beiden neuesten Sweeps mit identischem Frequenzbereich, lade die Details mit `get_run` und berichte neue Peaks, verschwundene Signale und Verschiebungen des Rauschpegels.
```

### Hinweise

- **Bänder getrennt messen:** `noise_floor_db` ist das 10. Perzentil über die gesamte Sweep-Spanne. Besser pro Band sweepen als einmal 1-6000 MHz.
- **`bin_mhz` an die Signalbandbreite anpassen:** `0.25-0.5 MHz` für Schmalband (UKW, Flugfunk, 433/868 MHz ISM), `1.0-2.0 MHz` für Breitband (WLAN, LTE/5G).
- **Mit `gain_mode="safe"` starten:** Der HackRF One hat einen 8-Bit-ADC; Gain konservativ halten (besonders mit der 35dBi-Antenne), um Übersteuerung und Intermodulation zu vermeiden.
- **`snr_threshold_db` (Schwellenwert) anpassen:** `6-8 dB` für schwache oder bursty Signale, `12-15 dB` in lauten Innenräumen.
- **Lokale Funkvorschriften beachten**, wenn empfangene Signale dekodiert werden.
