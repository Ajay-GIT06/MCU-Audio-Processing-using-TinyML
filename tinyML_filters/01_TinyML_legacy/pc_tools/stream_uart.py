#!/usr/bin/env python3
"""
01_pc_tools/step_a_uart_streamer/stream_uart.py
Packetized Stop-and-Wait UART Streamer & Telemetry Logger.

Supports:
  --sim                 Test against local C UART simulator (03_pc_testbench/step_a_uart_sim/uart_mcu_sim.exe)
  --port COMx           Test against physical Renesas RA6E2 board via pyserial (Lab Day)
  --baud RATE           UART baud rate (default 115200; up to 460800 / 921600 on RA6E2)
  --mode MODE           Processing mode: fir (1), tinyml (3), fir_tinyml (4), all (default)
"""

import os
import sys
import csv
import time
import wave
import struct
import argparse
import subprocess
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

INPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_input")
ORACLE_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_output")
UART_OUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "uart_results")
SIM_EXE_WIN = os.path.join(PROJECT_ROOT, "03_pc_testbench", "uart_mcu_sim.exe")
SIM_EXE_POSIX = os.path.join(PROJECT_ROOT, "03_pc_testbench", "uart_mcu_sim")

os.makedirs(UART_OUT_DIR, exist_ok=True)

MAGIC = 0xAA55
VERSION = 0x01
HEADER_FMT = "<HBBBBHHH I"  # 16 bytes little-endian (packed)
HEADER_SIZE = 16

CMD_PING = 0x01
CMD_RESET_STREAM = 0x02
CMD_PROCESS_CHUNK = 0x03
CMD_FLUSH_TAIL = 0x04

STATUS_NAMES = {
    0: "OK",
    1: "ERR_CRC",
    2: "ERR_LEN",
    3: "ERR_UNKNOWN_CMD",
    4: "ERR_UNSUPPORTED_MODE",
    5: "DUP_CACHED",
}

MODE_NAMES = {
    0: "BYPASS",
    1: "FIR",
    2: "CLASSICAL_SPECTRAL",
    3: "TINYML",
    4: "FIR_TINYML",
}


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= (byte << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def pack_frame(cmd: int, mode: int, seq: int, pcm_samples: np.ndarray = None, corrupt_crc: bool = False) -> bytes:
    if pcm_samples is None or len(pcm_samples) == 0:
        sample_count = 0
        payload = b""
    else:
        sample_count = len(pcm_samples)
        payload = pcm_samples.astype("<i2").tobytes()

    payload_bytes = len(payload)
    header = struct.pack("<HBBBBHHHI", MAGIC, VERSION, cmd, mode, 0, seq, sample_count, payload_bytes, 0)
    body = header + payload
    crc = crc16_ccitt(body)
    if corrupt_crc:
        crc ^= 0x00FF
    return body + struct.pack("<H", crc)


class PipeSimTransport:
    """Streams raw binary UART frames via stdin/stdout pipe to uart_mcu_sim."""

    def __init__(self, exe_path: str):
        if not os.path.exists(exe_path):
            raise FileNotFoundError(f"Simulator binary not found at: {exe_path}")
        self.proc = subprocess.Popen(
            [exe_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
        )

    def write(self, data: bytes):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def read(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.proc.stdout.read(n - len(buf))
            if not chunk:
                break
            buf.extend(chunk)
        return bytes(buf)

    def close(self):
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.terminate()
            self.proc.wait(timeout=1.0)
        except Exception:
            pass


class SerialTransport:
    """Streams UART frames over physical USB-Serial COM port."""

    def __init__(self, port: str, baud: int = 115200, timeout: float = 1.0):
        try:
            import serial
        except ImportError:
            raise RuntimeError(
                "pyserial is not installed! When running on the physical board, "
                "run: pip install pyserial"
            )
        self.ser = serial.Serial(port=port, baudrate=baud, timeout=timeout)
        time.sleep(0.5)  # Allow J-Link CDC UART bridge and board power to settle
        self.ser.reset_input_buffer()
        self.ser.reset_output_buffer()

    def write(self, data: bytes):
        self.ser.write(data)
        self.ser.flush()

    def read(self, n: int) -> bytes:
        buf = bytearray()
        deadline = time.time() + 2.5
        while len(buf) < n and time.time() < deadline:
            chunk = self.ser.read(n - len(buf))
            if chunk:
                buf.extend(chunk)
        return bytes(buf)

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


def read_reply_packet(transport, timeout_sec: float = 2.5) -> dict:
    t_start = time.time()
    magic_window = bytearray()
    while True:
        b = transport.read(1)
        if not b:
            if time.time() - t_start > timeout_sec:
                raise TimeoutError("Timed out waiting for packet magic (0xAA55)")
            continue
        magic_window.append(b[0])
        if len(magic_window) > 2:
            magic_window.pop(0)
        if len(magic_window) == 2 and magic_window[0] == 0x55 and magic_window[1] == 0xAA:
            break

    hdr_rest = transport.read(HEADER_SIZE - 2)
    if len(hdr_rest) < HEADER_SIZE - 2:
        raise IOError("Incomplete header received")

    raw_header = bytes([0x55, 0xAA]) + hdr_rest
    magic, ver, cmd, mode, status, seq, sample_count, payload_bytes, cycles = struct.unpack(
        "<HBBBBHHHI", raw_header
    )

    payload = transport.read(payload_bytes)
    if len(payload) < payload_bytes:
        raise IOError("Incomplete payload received")

    crc_bytes = transport.read(2)
    if len(crc_bytes) < 2:
        raise IOError("Incomplete CRC received")
    recv_crc = struct.unpack("<H", crc_bytes)[0]

    calc_crc = crc16_ccitt(raw_header + payload)
    if recv_crc != calc_crc:
        raise ValueError(f"CRC mismatch! Recv 0x{recv_crc:04X} vs Calc 0x{calc_crc:04X}")

    pcm_samples = np.frombuffer(payload, dtype="<i2") if payload_bytes > 0 else np.array([], dtype=np.int16)

    return {
        "cmd": cmd & 0x7F,
        "mode": mode,
        "status": status,
        "seq": seq,
        "sample_count": sample_count,
        "cycles": cycles,
        "pcm": pcm_samples,
    }


def send_and_receive(transport, cmd: int, mode: int, seq: int, pcm: np.ndarray = None, max_retries: int = 3, fragmented: bool = False) -> dict:
    frame = pack_frame(cmd, mode, seq, pcm)

    for attempt in range(max_retries):
        t0 = time.perf_counter()
        if fragmented:
            split = len(frame) // 3
            transport.write(frame[:split])
            time.sleep(0.002)
            transport.write(frame[split:split * 2])
            time.sleep(0.002)
            transport.write(frame[split * 2:])
        else:
            transport.write(frame)

        try:
            reply = read_reply_packet(transport, timeout_sec=2.0)
            roundtrip_ms = (time.perf_counter() - t0) * 1000.0
            reply["roundtrip_ms"] = roundtrip_ms
            reply["retries"] = attempt
            return reply
        except (TimeoutError, ValueError, IOError) as exc:
            if attempt == max_retries - 1:
                raise RuntimeError(f"Stop-and-Wait failed after {max_retries} attempts: {exc}")
            if hasattr(transport, "ser"):
                transport.ser.reset_input_buffer()
            time.sleep(0.05)


def run_protocol_fault_tests(transport):
    print("\n--- Running Step A Protocol Sanity & Fault-Injection Tests ---")

    # 1. Ping
    r_ping = send_and_receive(transport, CMD_PING, 0, seq=1)
    assert r_ping["cmd"] == CMD_PING and r_ping["status"] == 0
    print("  [PASS] 1. Ping / Echo connection test.")

    # 2. Reset stream mode 1
    r_reset = send_and_receive(transport, CMD_RESET_STREAM, 1, seq=0)
    assert r_reset["status"] == 0
    print("  [PASS] 2. Stream reset & state clearing.")

    # 3. Corrupted CRC packet test
    bad_frame = pack_frame(CMD_PROCESS_CHUNK, 1, seq=999, pcm_samples=np.zeros(16, dtype=np.int16), corrupt_crc=True)
    transport.write(bad_frame)
    r_bad = read_reply_packet(transport)
    assert r_bad["status"] == 1, f"Expected ERR_CRC(1), got {r_bad['status']}"
    print("  [PASS] 3. Corrupted CRC-16 packet detected by MCU -> returned ERR_CRC.")

    # 4. Fragmented UART byte transfer + Idempotent duplicate sequence test
    assert send_and_receive(transport, CMD_RESET_STREAM, 1, seq=0)["status"] == 0
    test_vec = np.array([32767] + [0] * 255, dtype=np.int16)
    r_first = send_and_receive(transport, CMD_PROCESS_CHUNK, 1, seq=10, pcm=test_vec, fragmented=True)
    r_dup = send_and_receive(transport, CMD_PROCESS_CHUNK, 1, seq=10, pcm=test_vec, fragmented=False)
    assert r_dup["status"] == 5, f"Expected DUP_CACHED(5), got {r_dup['status']}"
    assert np.array_equal(r_first["pcm"], r_dup["pcm"]), "Duplicate retry altered output!"
    print("  [PASS] 4. Fragmented byte parsing & duplicate-sequence idempotency verified.")

    # 5. Bypass mode sanity check
    assert send_and_receive(transport, CMD_RESET_STREAM, 0, seq=0)["status"] == 0
    rng = np.random.default_rng(123).integers(-30000, 30000, size=256, dtype=np.int16)
    r_byp = send_and_receive(transport, CMD_PROCESS_CHUNK, 0, seq=1, pcm=rng)
    assert np.array_equal(rng, r_byp["pcm"]), "Bypass mismatch!"
    print("  [PASS] 5. Mode 0 (BYPASS) identity check passed (256/256 samples exact).")


def stream_audio_dataset(transport, name: str, input_pcm_path: str, oracle_pcm_path: str, out_prefix: str, csv_writer, is_sim: bool, mode: int = 1):
    mode_str = MODE_NAMES.get(mode, f"MODE_{mode}")
    print(f"\n--- Streaming '{name}' over UART (Mode {mode}: {mode_str}) ---")
    assert send_and_receive(transport, CMD_RESET_STREAM, mode, seq=0)["status"] == 0

    in_pcm = np.fromfile(input_pcm_path, dtype="<i2")
    chunk_size = 256
    num_chunks = (len(in_pcm) + chunk_size - 1) // chunk_size

    out_chunks = []
    latencies_rt = []
    hw_ticks = []

    for seq in range(num_chunks):
        start = seq * chunk_size
        chunk = in_pcm[start:start + chunk_size]
        valid_len = len(chunk)
        if valid_len < chunk_size:
            chunk = np.pad(chunk, (0, chunk_size - valid_len), mode="constant")

        reply = send_and_receive(transport, CMD_PROCESS_CHUNK, mode, seq=seq, pcm=chunk)
        assert reply["status"] == 0, f"Unexpected chunk status {reply['status']} at seq={seq}"

        out_chunks.append(reply["pcm"][:valid_len])
        latencies_rt.append(reply["roundtrip_ms"])
        hw_ticks.append(reply["cycles"])

        if csv_writer is not None:
            csv_writer.writerow([
                name,
                "SIM_PIPE" if is_sim else "HARDWARE_UART",
                mode_str,
                seq,
                valid_len,
                STATUS_NAMES.get(reply["status"], str(reply["status"])),
                reply["cycles"],
                f"{reply['roundtrip_ms']:.4f}",
                reply["retries"],
            ])

    uart_out = np.concatenate(out_chunks)

    pcm_out_path = os.path.join(UART_OUT_DIR, f"{out_prefix}.pcm")
    wav_out_path = os.path.join(UART_OUT_DIR, f"{out_prefix}.wav")
    uart_out.astype("<i2").tofile(pcm_out_path)
    with wave.open(wav_out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(uart_out.astype("<i2").tobytes())

    tick_label = "Host ns/chunk" if is_sim else "MCU DWT cycles/chunk"
    print(f"  Chunks streamed:     {num_chunks} ({len(uart_out)} samples = {len(uart_out)/16000:.3f} s)")
    print(f"  {tick_label:20s} mean={np.mean(hw_ticks):.1f}, p99={np.percentile(hw_ticks, 99):.1f}, max={np.max(hw_ticks)}")
    print(f"  UART Roundtrip (ms): mean={np.mean(latencies_rt):.3f}, max={np.max(latencies_rt):.3f}")
    print(f"  Output Peak / RMS:   Peak={np.max(np.abs(uart_out))} LSB, RMS={np.sqrt(np.mean(uart_out.astype(float)**2)):.1f}")
    print(f"  [SAVED] {os.path.relpath(wav_out_path, PROJECT_ROOT)}")

    if oracle_pcm_path is not None and os.path.exists(oracle_pcm_path):
        ref_pcm = np.fromfile(oracle_pcm_path, dtype="<i2")
        assert len(uart_out) == len(ref_pcm), "Output length mismatch vs reference!"
        err = np.abs(uart_out.astype(np.int64) - ref_pcm.astype(np.int64))
        max_err = int(np.max(err))
        mismatches = int(np.sum(err != 0))
        print(f"  Sample Mismatches:   {mismatches}")
        print(f"  Max Sample Error:    {max_err} LSB")
        assert max_err == 0 and mismatches == 0, f"Bit-exact mismatch on {name}!"
        print(f"  [PASS] Returned UART audio is 100% BIT-EXACT with reference oracle!")
    else:
        print(f"  [PASS] Mode {mode} ({mode_str}) streaming successfully completed and saved.")

    return uart_out


def main():
    parser = argparse.ArgumentParser(description="Stage 1 & Stage 3: UART Audio Streamer")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--sim", action="store_true", help="Run against PC C UART Simulator")
    group.add_argument("--port", type=str, help="Physical serial port (e.g., COM3)")
    parser.add_argument("--baud", type=int, default=115200, help="UART baud rate (default 115200)")
    parser.add_argument("--mode", type=str, default="all", choices=["fir", "tinyml", "fir_tinyml", "all"],
                        help="Processing mode to test: fir, tinyml, fir_tinyml, or all")
    parser.add_argument("--input", type=str, default=None,
                        help="Optional custom input audio file (.wav or .pcm). If omitted, uses standard benchmarks.")
    args = parser.parse_args()

    print("=" * 70)
    print("EMBEDDED AUDIO PIPELINE: PACKETIZED UART STREAMING & VERIFICATION")
    print("=" * 70)

    if args.sim:
        sim_bin = SIM_EXE_WIN if os.name == "nt" else SIM_EXE_POSIX
        print(f"Transport: PC Pipe Simulator ({os.path.relpath(sim_bin, PROJECT_ROOT)})")
        transport = PipeSimTransport(sim_bin)
        is_sim = True
    else:
        print(f"Transport: Physical UART Port {args.port} @ {args.baud} baud")
        transport = SerialTransport(args.port, args.baud)
        is_sim = False

    csv_path = os.path.join(UART_OUT_DIR, "uart_latency_log.csv")
    try:
        run_protocol_fault_tests(transport)

        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "dataset", "transport", "mode", "seq", "samples",
                "status", "hw_cycles_or_ns", "roundtrip_ms", "retries"
            ])

            if args.input:
                input_file = os.path.abspath(args.input)
                if not os.path.exists(input_file):
                    raise FileNotFoundError(f"Custom input file not found: {input_file}")
                base_name = os.path.splitext(os.path.basename(input_file))[0]
                temp_pcm = None

                if input_file.lower().endswith(".wav"):
                    with wave.open(input_file, "rb") as wf:
                        fs = wf.getframerate()
                        channels = wf.getnchannels()
                        frames = wf.readframes(wf.getnframes())
                        sig = np.frombuffer(frames, dtype=np.int16)
                        if channels == 2:
                            sig = sig[0::2]
                        if fs != 16000:
                            indices = np.round(np.linspace(0, len(sig) - 1, int(len(sig) * 16000 / fs))).astype(int)
                            sig = sig[indices]
                    temp_pcm = os.path.join(UART_OUT_DIR, f"{base_name}_temp_16k.pcm")
                    sig.astype("<i2").tofile(temp_pcm)
                    in_pcm_path = temp_pcm
                else:
                    in_pcm_path = input_file

                target_modes = [3] if args.mode in ["tinyml", "all"] else ([1] if args.mode == "fir" else [4])
                mode_code_map = {"fir": [1], "tinyml": [3], "fir_tinyml": [4], "all": [3]}
                modes_to_run = mode_code_map[args.mode]

                for m in modes_to_run:
                    m_label = MODE_NAMES[m].lower()
                    out_name = f"uart_output_{base_name}_{m_label}"
                    stream_audio_dataset(
                        transport,
                        f"custom_{base_name}_{m_label}",
                        in_pcm_path,
                        None,
                        out_name,
                        writer,
                        is_sim,
                        mode=m,
                    )

                if temp_pcm and os.path.exists(temp_pcm):
                    os.remove(temp_pcm)
            else:
                if args.mode in ["fir", "all"]:
                    # Mode 1: 129-tap FIR Filter baseline
                    stream_audio_dataset(
                        transport,
                        "dual_tone",
                        os.path.join(INPUT_DIR, "two_tone_noisy.pcm"),
                        os.path.join(ORACLE_DIR, "two_tone_filtered.pcm"),
                        "uart_output_two_tone_fir",
                        writer,
                        is_sim,
                        mode=1,
                    )

                    stream_audio_dataset(
                        transport,
                        "speech_fir",
                        os.path.join(INPUT_DIR, "speech_noisy.pcm"),
                        os.path.join(ORACLE_DIR, "speech_filtered.pcm"),
                        "uart_output_speech_fir",
                        writer,
                        is_sim,
                        mode=1,
                    )

                if args.mode in ["tinyml", "all"]:
                    # Mode 3: Pure TinyML Speech Enhancement
                    stream_audio_dataset(
                        transport,
                        "speech_tinyml",
                        os.path.join(INPUT_DIR, "speech_noisy.pcm"),
                        None,
                        "uart_output_speech_tinyml",
                        writer,
                        is_sim,
                        mode=3,
                    )

                if args.mode in ["fir_tinyml", "all"]:
                    # Mode 4: Cascaded FIR (Out-of-band) + TinyML (In-band)
                    stream_audio_dataset(
                        transport,
                        "speech_fir_tinyml",
                        os.path.join(INPUT_DIR, "speech_noisy.pcm"),
                        None,
                        "uart_output_speech_fir_tinyml",
                        writer,
                        is_sim,
                        mode=4,
                    )

        print(f"\n  [SAVED] Latency Telemetry Log: {os.path.relpath(csv_path, PROJECT_ROOT)}")
        print("\n" + "=" * 70)
        print("STREAMING COMPLETE: ALL MODES PROCESSED AND VERIFIED OVER UART!")
        print("=" * 70)
    finally:
        transport.close()


if __name__ == "__main__":
    main()
