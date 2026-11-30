# Board Results & Inference — Classical FIR Filter (`48 kHz` Stereo, `460,800` Baud)

This document summarizes what the physical RA6E2 hardware captures in [`results/board/`](.) establish when running the **129-tap Q1.15 Low-Pass FIR Filter (`4,500 Hz` cutoff)** over the upgraded **`460,800 baud`** UART interface.

---

## 1. Files & Cross-References

* **Board Processed Output Audio:** [`mcu_output.wav`](mcu_output.wav) / [`mcu_output.pcm`](mcu_output.pcm) (`75,840` stereo frames = `1,185` blocks of `64` frames @ `48 kHz`)
* **UART Packet Timing Telemetry:** [`timing.json`](timing.json)
* **Time-Domain & Welch PSD Verification Plot:** [`actual_mcu_waveform_and_spectrum.png`](actual_mcu_waveform_and_spectrum.png)
* **Shared Noisy Stereo Input & PC Oracle Reference:** Located in [`../simulation/`](../simulation) ([`noisy_input.wav`](../simulation/noisy_input.wav), [`noisy_input_meta.json`](../simulation/noisy_input_meta.json), [`reference_output.wav`](../simulation/reference_output.wav)) to avoid duplicating large audio files.

---

## 2. Measured Hardware Transport & Audio Metrics

| Metric | Measured Board Value | Reference / Context |
| :--- | :---: | :--- |
| **Audio Configuration** | `48,000 Hz`, Stereo (2 ch) | `1.580 s` (`75,855` input frames; `75,840` returned across `1,185` full blocks) |
| **Upgraded UART Baud Rate** | **`460,800 baud`** | Upgraded from `115,200` to optimize sending/receiving `269-byte` stereo packets |
| **Total Stream Elapsed Time** | **`38.8346 s`** | Complete `1,185`-packet Stop-and-Wait capture (`0` dropped blocks) |
| **Packet Retries** | **`0 retries`** | 100% reliable Stop-and-Wait framing (`0x5AA5` + CRC-16) |
| **Host Round-Trip Time (RTT)** | **`32.47 ms` mean** | P95: **`35.63 ms`** · Max: **`44.73 ms`** |
| **`6,000 Hz` Whine Attenuation** | **`75.51 dB` drop** | Ch0 `5950–6050 Hz` peak fell from `+51.84 dB` to `-23.66 dB` (Welch PSD `-50` $\to$ `-128 dB/Hz`) |
| **Signal Correlation vs. PC Oracle** | **`1.000000`** | Minor `±20 LSB` max integer delta (`std ≈ 1.95 LSB`) vs. [`reference_output.pcm`](../simulation/reference_output.pcm) |
| **Linear-Phase Group Delay** | **`64` frames (`1.333 ms`)** | Matches $(129 - 1)/2$ symmetric FIR delay at `48 kHz` |

---

## 3. Visual & Engineering Inference (`actual_mcu_waveform_and_spectrum.png`)

Inspecting the board waveform and Welch PSD plot yields three decisive takeaways:

1. **Out-of-Band Whine Is Virtually Eliminated:**
   In the top time-domain plot (`0–30 ms`), the fuzzy high-frequency `6 kHz` sine riding on the raw grey waveform completely vanishes from the smooth navy MCU output curve (which also clearly lags by the expected **`1.333 ms` linear-phase group delay**). In the bottom Welch PSD graph, the sharp `-50 dB/Hz` whine spike at `6,000 Hz` drops into the `-128 dB/Hz` noise floor (**~75.5 dB attenuation**).
2. **Optimized `460,800` Baud Transport Works Cleanly:**
   Upgrading the FSP UART link cut packet turnaround down to **`32.47 ms` mean RTT**—faster than the theoretical minimum single-packet turnaround at `115,200` baud (`~46.7 ms` raw wire time alone)—completing all `1,185` packets with **`0` retries**.
3. **Why FIR Cannot Replace TinyML for Real-World Speech (In-Band Noise Left Intact):**
   Notice the bottom Welch PSD plot between **`0 Hz` and `4,500 Hz`**: the grey (`Input`) and navy (`MCU Output`) curves lie **completely on top of each other**. Because `120 Hz / 240 Hz` fan hum and in-band interference overlap human vocal frequencies inside the `0–4.5 kHz` passband, an LTI low-pass filter passes all in-band noise untouched while cutting high-frequency vocal/consonant spectrum above `4.5 kHz`. This exact visual proof motivates switching to time-varying neural masking in [`../../../tinyML_filters/`](../../../tinyML_filters).
