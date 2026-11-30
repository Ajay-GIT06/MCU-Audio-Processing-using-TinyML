#!/usr/bin/env python3
"""stream_runner.py.

Transmits PCM audio blocks over USB-UART to the MCU using stop-and-wait framing.
Applies startup settling delays to prevent initial block loss on Windows COM
ports.
Logs per-packet RTT and transport metrics to generate benchmark telemetry.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import serial
from uart_protocol import (
    MSG_TYPE_ACK,
    MSG_TYPE_DATA,
    MSG_TYPE_RESET,
    build_packet,
    parse_stream,
)


def stream_audio(
    port: str,
    baud: int,
    pcm_path: Path,
    output_path: Path,
    timing_path: Path = Path("timing.json"),
    block_frames: int = 64,
    channels: int = 2,
) -> None:
  bytes_per_frame = channels * 2  # 16-bit PCM
  block_bytes = block_frames * bytes_per_frame

  if not pcm_path.exists():
    print(f"[!] Error: Input file '{pcm_path}' not found.")
    sys.exit(1)

  with open(pcm_path, "rb") as f:
    raw_pcm = f.read()

  total_frames = len(raw_pcm) // bytes_per_frame
  total_blocks = len(raw_pcm) // block_bytes

  print(f"[*] Opening serial port {port} at {baud} baud...")
  try:
    ser = serial.Serial(
        port=port,
        baudrate=baud,
        timeout=1.0,
        write_timeout=1.0,
    )
  except serial.SerialException as exc:
    print(f"[!] Error opening serial port: {exc}")
    sys.exit(1)

  # 1. Allow USB-UART bridge (DTR/RTS) and MCU hardware to stabilize
  time.sleep(1.5)
  ser.reset_input_buffer()
  ser.reset_output_buffer()

  # 2. Transmit RESET command and drain startup buffers
  print("[*] Initializing stream: sending RESET...")
  reset_pkt = build_packet(MSG_TYPE_RESET, seq=0, frame_count=0, payload=b"")
  ser.write(reset_pkt)
  time.sleep(0.1)
  ser.reset_input_buffer()

  print(
      f"[*] Streaming {total_frames} frames ({total_blocks} blocks of"
      f" {block_frames} frames)..."
  )

  packet_rtts_ms: list[float] = []
  total_retries = 0
  t_stream_start = time.time()

  # 3. Stream data blocks in stop-and-wait mode
  with open(output_path, "wb") as out_f:
    for block_idx in range(total_blocks):
      start = block_idx * block_bytes
      payload = raw_pcm[start : start + block_bytes]
      data_pkt = build_packet(
          MSG_TYPE_DATA,
          seq=block_idx + 1,
          frame_count=block_frames,
          payload=payload,
      )

      # Transmit block with retry protection and RTT timing
      success = False
      for attempt in range(3):
        t0 = time.time()
        ser.write(data_pkt)
        ack = parse_stream(ser)
        if ack is not None and ack["msg_type"] == MSG_TYPE_ACK:
          rtt = (time.time() - t0) * 1000.0
          packet_rtts_ms.append(rtt)
          out_f.write(ack["payload"])
          success = True
          break

        total_retries += 1
        time.sleep(0.02)

      if not success:
        print(f"\n[!] Timeout or CRC error at block {block_idx}. Aborting.")
        ser.close()
        sys.exit(1)

      if (block_idx + 1) % 50 == 0 or (block_idx + 1) == total_blocks:
        pct = ((block_idx + 1) / total_blocks) * 100
        print(
            f"    -> Progress: {pct:5.1f}% ({block_idx + 1}/{total_blocks}"
            " chunks)"
        )

  t_stream_end = time.time()
  ser.close()

  stream_elapsed_s = t_stream_end - t_stream_start
  print(f"[+] Streaming complete. Output written to {output_path}")

  # 4. Save transport telemetry for generate_benchmarks.py
  timing_payload = {
      "stream_elapsed_s": round(stream_elapsed_s, 4),
      "retries": total_retries,
      "total_blocks": total_blocks,
      "block_frames": block_frames,
      "channels": channels,
      "packet_rtts_ms": packet_rtts_ms,
  }

  with open(timing_path, "w", encoding="utf-8") as tf:
    json.dump(timing_payload, tf, indent=2)

  print(
      f"[+] Telemetry written to {timing_path} (Elapsed: {stream_elapsed_s:.2f}s,"
      f" Retries: {total_retries})"
  )


def main() -> None:
  parser = argparse.ArgumentParser(
      description="Stream audio blocks over UART to MCU with telemetry logging"
  )
  parser.add_argument("--port", type=str, required=True, help="COM port")
  parser.add_argument("--baud", type=int, default=115200, help="UART baud rate")
  parser.add_argument(
      "--input",
      type=Path,
      default=Path("noisy_input.pcm"),
      help="Input PCM file",
  )
  parser.add_argument(
      "--output",
      type=Path,
      default=Path("mcu_output.pcm"),
      help="Output PCM file",
  )
  parser.add_argument(
      "--timing-output",
      type=Path,
      default=Path("timing.json"),
      help="Path to write timing telemetry JSON",
  )
  parser.add_argument(
      "--block-frames", type=int, default=64, help="Frames per block"
  )
  parser.add_argument(
      "--channels", type=int, default=2, help="Number of channels"
  )

  args = parser.parse_args()
  stream_audio(
      port=args.port,
      baud=args.baud,
      pcm_path=args.input,
      output_path=args.output,
      timing_path=args.timing_output,
      block_frames=args.block_frames,
      channels=args.channels,
  )


if __name__ == "__main__":
  main()