#!/usr/bin/env python3
"""
uart_protocol.py
Binary packet protocol serialization, CRC-16 validation, and stream parsing
for MCU FIR communication.
"""

import struct
import time

# Protocol Magic and Constants
MAGIC_BYTE0 = 0x5A
MAGIC_BYTE1 = 0xA5
PROTOCOL_VERSION = 0x01

MSG_TYPE_DATA = 0x01
MSG_TYPE_RESET = 0x02
MSG_TYPE_ACK = 0x03
MSG_TYPE_ERROR = 0xFF

HEADER_SIZE = 11
CRC_SIZE = 2


def calc_crc16(data: bytes, seed: int = 0xFFFF) -> int:
    """Computes standard CRC-16-CCITT (Polynomial 0x1021, Seed 0xFFFF)."""
    crc = seed
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build_packet(
    msg_type: int,
    seq: int,
    frame_count: int,
    payload: bytes,
    stream_id: int = 0,
) -> bytes:
    """Constructs an 11-byte header + payload + 2-byte CRC packet."""
    payload_len = len(payload)
    header = struct.pack(
        "<BBBBBHHH",
        MAGIC_BYTE0,
        MAGIC_BYTE1,
        PROTOCOL_VERSION,
        msg_type,
        stream_id,
        seq,
        frame_count,
        payload_len,
    )
    packet_body = header + payload
    crc = calc_crc16(packet_body)
    trailer = struct.pack("<H", crc)
    return packet_body + trailer


def parse_stream(ser, timeout: float = 1.0) -> dict | None:
    """Reads incoming bytes from serial, synchronizes on magic bytes,
    verifies the CRC-16 checksum, and returns the unpacked packet dictionary.
    """
    start_time = time.time()
    buf = bytearray()

    while (time.time() - start_time) < timeout:
        available = ser.in_waiting
        if available > 0:
            buf.extend(ser.read(available))
        else:
            time.sleep(0.002)
            continue

        # 1. Locate magic synchronization bytes
        idx = buf.find(bytes([MAGIC_BYTE0, MAGIC_BYTE1]))
        if idx == -1:
            if len(buf) > 1:
                buf = buf[-1:]
            continue
        if idx > 0:
            del buf[:idx]

        # 2. Wait until complete header is available
        if len(buf) < HEADER_SIZE:
            continue

        (
            magic0,
            magic1,
            ver,
            msg_type,
            stream_id,
            seq,
            frame_count,
            payload_len,
        ) = struct.unpack("<BBBBBHHH", buf[:HEADER_SIZE])

        total_packet_len = HEADER_SIZE + payload_len + CRC_SIZE
        if len(buf) < total_packet_len:
            continue

        # 3. Validate CRC-16 checksum
        raw_packet = bytes(buf[:total_packet_len])
        payload = bytes(buf[HEADER_SIZE : HEADER_SIZE + payload_len])
        received_crc = struct.unpack(
            "<H", buf[HEADER_SIZE + payload_len : total_packet_len]
        )[0]
        computed_crc = calc_crc16(raw_packet[: HEADER_SIZE + payload_len])

        if computed_crc == received_crc:
            del buf[:total_packet_len]
            return {
                "version": ver,
                "msg_type": msg_type,
                "stream_id": stream_id,
                "seq": seq,
                "frame_count": frame_count,
                "payload_len": payload_len,
                "payload": payload,
            }
        else:
            # CRC mismatch: discard false magic word and resume search
            del buf[:2]

    return None