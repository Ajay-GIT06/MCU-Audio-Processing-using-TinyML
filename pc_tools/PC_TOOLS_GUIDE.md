# PC Tools & Python Streaming Utilities

This folder contains the host-side Python tools used to stream audio to and from the Renesas RA6E2 microcontroller, synthesize test benchmarks, and analyze the resulting audio quality.

---

## 1. What Each Script Does

* **[`stream_uart.py`](stream_uart.py)**:
  * The main streaming bridge between your computer and the microcontroller.
  * Reads a 16 kHz `.wav` audio file and chops it into 256-sample chunks (16 ms of audio per chunk).
  * Wraps each chunk into a binary packet with a `0xAA55` magic header, sequence number, operating mode command, and a CRC-16 checksum.
  * Sends the packet to the MCU over USB-UART using a reliable **Stop-and-Wait protocol**.
  * Receives the processed clean chunk back from the MCU along with hardware cycle count telemetry, verifies the CRC-16, and stitches all received chunks back into an output `.wav` file.
  * Logs the measured hardware cycle counts, round-trip latency, and timing jitter to a CSV file (`uart_latency_log.csv`).

* **[`generate_audio_and_filter.py`](generate_audio_and_filter.py)**:
  * Generates clean synthetic speech formants, in-band noise (fan drone, keyboard chatter), and harsh out-of-band tonal whine (6 kHz).
  * Creates standard test benchmark files (`speech_noisy.wav`, `speech_clean.wav`, `two_tone_noisy.wav`).
  * Computes reference filtered audio using standard SciPy filters for software verification.

* **[`verify_spectral_results.py`](verify_spectral_results.py)**:
  * Analyzes the audio output received from the MCU compared to the noisy input.
  * Calculates Power Spectral Density (Welch PSD) and SNR improvements.
  * Generates comparison spectrogram plots (`tinyml_uart_spectral_verification.png`).

* **[`play_and_compare.py`](play_and_compare.py)**:
  * Quick command-line utility to play noisy input audio and clean MCU output audio back-to-back through your computer speakers for subjective listening comparisons.

---

## 2. Requirements & Installation

The Python tools require Python 3.8+ and standard scientific packages. Install them using the included [`requirements.txt`](requirements.txt):

```bash
pip install -r requirements.txt
```

Required packages:
* `pyserial`: For serial port communication with the microcontroller over COM ports.
* `numpy`: For PCM sample array manipulation and fixed-point math.
* `scipy`: For WAV file I/O and spectral analysis.
* `matplotlib`: For generating spectrogram and latency verification plots.

---

## 3. How to Stream Audio to the Microcontroller

Connect your Renesas board via USB (verify the port in Windows Device Manager, typically **`COM10`**), then run `stream_uart.py`:

### Streaming in TinyML Mode (Mode 3)
```bash
python stream_uart.py --port COM10 --baud 115200 --mode tinyml --input ../tinyML/results/input_audio/speech_noisy.wav --output output_tinyml.wav
```

### Streaming in Bypass Mode (Mode 0 - Loopback Test)
```bash
python stream_uart.py --port COM10 --baud 115200 --mode bypass --input ../tinyML/results/input_audio/speech_noisy.wav --output output_bypass.wav
```

### Key Command-Line Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--port` | `COM10` | Serial COM port connected to the board (e.g. `COM10` on Windows or `/dev/ttyACM0` on Linux). |
| `--baud` | `115200` | UART communication speed (115200 baud). |
| `--mode` | `tinyml` | Processing mode: `bypass` (0), `fir` (1), `tinyml` (3), or `cascaded` (4). |
| `--input` | *required* | Path to input 16 kHz 16-bit mono `.wav` or raw `.pcm` file. |
| `--output` | `output.wav` | Path where the cleaned output audio file will be saved. |
| `--csv` | `uart_latency_log.csv` | Output file path for recording hardware execution cycles and timing telemetry. |

