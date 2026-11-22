# Real-Time MCU Audio Processing on Renesas RA6E2
### Target Microcontroller: Renesas RA6E2 (ARM Cortex-M33 @ 200 MHz, 40 KB SRAM, 256 KB Flash)
### Development Board: Renesas QuickConnect Beginners Kit V2.0 (BGK-RA6E2 / QC-BEKITPOC2Z)
### Authors: Krishnamrut Ajay Eyunni [2024A3PS0400G] & Aryan Varma [2024A3PS0380G] (Embedded System Design - ESD Course)

---

## 1. Project Overview

This project is about running real-time digital audio processing and neural network-based speech enhancement directly on physical microcontroller hardware. 

We take noisy audio from a PC, send it chunk-by-chunk over a USB-UART serial connection to the Renesas RA6E2 microcontroller, let the microcontroller process and clean the audio in real time using pure bare-metal C, and send the clean audio back to the PC to be saved as a standard `.wav` file.

Everything on the microcontroller is written in **pure bare-metal C with zero HAL and zero RTOS**. This gives us complete control over the registers, minimizes memory usage, and lets us measure the exact number of clock cycles taken by the hardware to clean every audio chunk.

---

## 2. Modes of Operation

The system is designed with four distinct operating modes that can be selected when streaming audio:

* **Mode 0: Bypass (Diagnostic Mode)**
  * The microcontroller takes the incoming audio chunk and loops it straight back without applying any filtering.
  * Used to test the UART connection, measure round-trip transport latency, and make sure no audio data gets corrupted over the wire.

* **Mode 1: Classical FIR Bandpass Filter**
  * A 129-tap digital finite impulse response filter running in fixed-point math (Q1.15).
  * Designed to cut out predictable out-of-band noise, like high-frequency whine (above 3.4 kHz) or low-frequency electrical hum, attenuating unwanted frequencies by more than 65 dB.

* **Mode 3: TinyML Speech Enhancement (Currently Implemented & Verified)**
  * A lightweight deep learning neural network (MLP) trained to distinguish between human speech and background noise.
  * Instead of cutting out fixed frequency bands, it dynamically estimates how much speech versus noise is in each band and applies spectral masks to suppress random background noise (fan hum, typing clicks, ambient chatter) during pauses while keeping speech clear.

* **Mode 4: Cascaded Mode (FIR + TinyML)**
  * Combines both methods in series: the FIR filter first strips out harsh out-of-band whine, and the TinyML model cleans up the remaining in-band noise.

---

## 3. High-Level System Workflow

Here is how audio moves between the PC and the physical microcontroller:

```
[Host PC: stream_uart.py]
       │
       ▼ (Slices 16 kHz audio into 256-sample chunks: 16 ms per chunk)
[Stop-and-Wait Binary Packetizer]
       │
       ▼ (Sends 530-byte packet with 0xAA55 header & CRC-16 over USB-UART)
[Renesas BGK-RA6E2 Board (COM10 @ 115200 baud)]
       │
       ▼ (On-board J-Link OB routes serial data directly to MCU pins P410/P411)
[Renesas RA6E2 MCU (ARM Cortex-M33 @ 200 MHz)]
       │
       ├─► Direct Register Polling receives the chunk into SRAM
       ├─► Executes selected mode (e.g. TinyML noise suppression)
       ├─► Measures execution time using ARM Cortex-M33 hardware cycle counter (DWT)
       └─► Packs clean audio chunk and cycle telemetry into reply packet
       │
       ▼ (Sends 530-byte reply with CRC-16 back over UART)
[Host PC: stream_uart.py]
       │
       ▼ (Verifies CRC, logs cycle count, and stitches chunks together)
[Output Audio: clean .wav file saved on PC]
```

---

## 4. Planned Repository Structure

This repository is organized into self-contained folders for each mode of operation, the hardware port for the Renesas board, and the host PC tools:

```text
MCU Audio Processing _ Github/
│
├── README.md                          # Main project overview (this file)
│
├── tinyML/                            # TinyML Speech Enhancement (Done & Verified)
│   ├── TINYML_SYSTEM_GUIDE.md         # Detailed guide, bare-metal rationale & math
│   ├── model_training/                # Model architecture, training script & outputs
│   │   ├── MODEL_TRAINING_ARCHITECTURE.md  # Training math & architecture specification
│   │   ├── train_tinyml_model.py      # Python / Keras training pipeline
│   │   ├── tinyml_weights_int8.h      # Exported INT8 quantized weights header
│   │   └── colab_training_output.log  # Training execution log & metrics
│   ├── firmware_c/                    # C source files and quantized INT8 weights
│   └── results/                       # Audio inputs, outputs, telemetry logs & plots
│
├── fir_filter/                        # Classical FIR Filter Mode (Placeholder)
│   ├── README.md                      # Filter design specs and Q1.15 math
│   ├── filter_design/                 # Filter coefficient generation scripts
│   ├── firmware_c/                    # FIR C implementation files
│   └── results/                       # Filtered audio samples and frequency response plots
│
├── cascaded_mode/                     # Cascaded FIR + TinyML Mode (Placeholder)
│   ├── README.md                      # Dual-stage pipeline explanation
│   ├── firmware_c/                    # Pipeline dispatch source files
│   └── results/                       # Dual-stage audio results
│
├── mcu_ra6e2_hardware_port/           # Renesas RA6E2 e² studio Hardware Project
│   ├── README.md                      # Board pinout, register mapping, and flashing guide
│   └── src/                           # Hardware startup, SCI0 register driver, and hal_entry
│
└── pc_tools/                          # Python PC Streaming & Test Tools
    ├── stream_uart.py                 # Chunker, UART streamer, and WAV stitcher
    └── requirements.txt               # Required Python packages
```

---

## 5. Current Progress Summary

* **TinyML Mode Status:** Fully working and verified on physical hardware!
  * Tested on the **Renesas BGK-RA6E2** board over **COM10**.
  * Processed all **188 audio chunks (3.0 seconds)** with **0 retries** and **0 CRC errors**.
  * Hardware execution time measured at **4.08 ms per chunk**, running comfortably within the 16 ms real-time deadline (~25.5% CPU load).
  * Consumed only **11.1 KB of Flash** (4.3%) and **13.1 KB of SRAM** (leaving over 67% of RAM free).
* Detailed explanations of the neural network math, quantized INT8 weights, and bare-metal implementation can be found inside [`tinyML/TINYML_SYSTEM_GUIDE.md`](tinyML/TINYML_SYSTEM_GUIDE.md).
