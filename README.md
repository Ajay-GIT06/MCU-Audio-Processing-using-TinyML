# Real-Time MCU Audio Processing on Renesas RA6E2
### Target Microcontroller: Renesas RA6E2 (ARM Cortex-M33 @ 200 MHz, 40 KB SRAM, 256 KB Flash)
### Development Board: Renesas QuickConnect Beginners Kit V2.0 (BGK-RA6E2 / QC-BEKITPOC2Z)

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

## 4. Current Repository Structure

This repository is organized into self-contained modules covering the TinyML processing engine, the physical microcontroller hardware port, and the host PC streaming tools:

```text
MCU Audio Processing _ Github/
│
├── README.md                          # Main repository overview (this file)
│
├── tinyML/                            # TinyML Speech Enhancement Module
│   ├── TINYML_SYSTEM_GUIDE.md         # Full algorithmic breakdown, bare-metal rationale & math
│   ├── model_training/                # Model architecture, training script & outputs
│   │   ├── MODEL_TRAINING_ARCHITECTURE.md  # Training math & network specification
│   │   ├── train_tinyml_model.py      # Python / Keras training pipeline
│   │   ├── tinyml_weights_int8.h      # Exported INT8 quantized weights C header
│   │   └── colab_training_output.log  # Training execution log & epoch metrics
│   ├── firmware_c/                    # Hardware-independent C algorithms & INT8 weights
│   └── results/                       # Verified audio inputs, outputs, telemetry & plots
│
├── mcu_ra6e2_hardware_port/           # Renesas RA6E2 Hardware Driver & Board Port
│   ├── RA6E2_HARDWARE_PORT_GUIDE.md   # Pinout, SCI0 register configuration & flashing guide
│   ├── configuration.xml              # e² studio board configuration
│   └── src/                           # Low-level hardware drivers
│       ├── ra6e2_baremetal_main.c     # Polling SCI0 UART driver & DWT cycle counter
│       ├── hal_entry.c                # Application entry transfer
│       └── ra6e2_registers.h          # Peripheral register definitions
│
└── pc_tools/                          # Python PC Streaming & Test Infrastructure
    ├── PC_TOOLS_GUIDE.md              # Guide to streaming audio and testing over serial
    ├── stream_uart.py                 # Stop-and-Wait packet streamer & WAV stitcher
    ├── generate_audio_and_filter.py   # Benchmark audio generator & reference filters
    ├── verify_spectral_results.py     # Spectrogram and PSD analysis
    ├── play_and_compare.py            # Audio playback comparison tool
    └── requirements.txt               # Required Python packages
```

*(Note: Additional modes such as the standalone classical FIR filter and cascaded mode will be added in upcoming modules).*

---

## 5. Current Progress Summary

* **TinyML Mode Status:** Fully working and verified on physical hardware!
  * Tested on the **Renesas BGK-RA6E2** board over **COM10**.
  * Processed all **188 audio chunks (3.0 seconds)** with **0 retries** and **0 CRC errors**.
  * Hardware execution time measured at **4.08 ms per chunk**, running comfortably within the 16 ms real-time deadline (~25.5% CPU load).
  * Consumed only **11.1 KB of Flash** (4.3%) and **13.1 KB of SRAM** (leaving over 67% of RAM free).
* Detailed explanations of the neural network math, quantized INT8 weights, and bare-metal implementation can be found inside [`tinyML/TINYML_SYSTEM_GUIDE.md`](tinyML/TINYML_SYSTEM_GUIDE.md).
