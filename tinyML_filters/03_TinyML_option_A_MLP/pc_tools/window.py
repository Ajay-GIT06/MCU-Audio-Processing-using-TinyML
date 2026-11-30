"""Two-credit host protocol. Only the oldest contiguous replies release credits."""
import binascii
from dataclasses import dataclass
import struct
import time

HEADER = struct.Struct("<HBBBBHHHI")
MODE = 3
OK, BAD_CRC, SEQUENCE = 0, 1, 6


def packet(command, seq, pcm=b""):
    header = HEADER.pack(0xaa55, 1, command, MODE, 0, seq, len(pcm)//2, len(pcm), 0)
    body = header + pcm
    return body + struct.pack("<H", binascii.crc_hqx(body, 0xffff))


def send(writer, frame):
    if writer.write(frame) != len(frame):
        raise IOError("Partial request write; restart the stream")
    # Subprocess pipes are buffered. pySerial.write already queues the bytes;
    # flushing a physical port here would wait for the transmitter to drain.
    if not hasattr(writer, "baudrate"):
        writer.flush()


def read_reply(reader):
    def exact(n, *, boundary=False):
        buf = bytearray()
        while len(buf) < n:
            part = reader.read(n-len(buf))
            if not part:
                if boundary and not buf:
                    raise TimeoutError("No reply")
                raise IOError("Truncated reply; reset board and restart")
            buf.extend(part)
        return bytes(buf)

    header = exact(HEADER.size, boundary=True)
    magic, version, cmd, mode, status, seq, samples, size, ticks = HEADER.unpack(header)
    if (magic,version,mode) != (0xaa55,1,MODE) or samples*2 != size or size > 512:
        raise IOError("Invalid reply framing; reset board and restart")
    payload = exact(size)
    crc = int.from_bytes(exact(2),"little")
    if crc != binascii.crc_hqx(header+payload, 0xffff):
        raise IOError("Corrupted reply; restart capture before comparing audio")
    return cmd, seq, status, ticks, payload


def handshake(reader, writer):
    for command in (2,5):
        send(writer, packet(command, 0))
        cmd,seq,status,clock,payload = read_reply(reader)
        if (cmd,seq,status) != (command|0x80,0,OK):
            raise IOError("Reset or firmware identification failed")
        expected = b"" if command == 2 else struct.pack("<HH",0x4553,0x0301)
        if payload != expected:
            raise IOError("Load the pipelined source build (ES-0301)")
    return clock


@dataclass
class Pending:
    command: int
    frame: bytes
    started: float
    valid_samples: int
    attempts: int = 1
    reply: tuple | None = None


def stream(reader, writer, data, width):
    if width not in (1,2):
        raise ValueError("The firmware supports one or two outstanding hops")
    base = next_block = 0
    blocks = (len(data)//2 + 512 + 255)//256
    pending = {}
    result = bytearray()
    rows = []
    start = time.perf_counter()
    while base < blocks:
        # Never let the MCU evict the oldest unresolved sequence from its cache.
        while next_block < min(blocks, base + width):
            chunk = data[next_block*512:(next_block+1)*512]
            cmd = 3 if chunk else 4
            frame = packet(cmd,(next_block+1) & 0xffff,chunk.ljust(512,b"\0"))
            pending[next_block] = Pending(cmd, frame, time.perf_counter(), len(chunk)//2)
            send(writer, frame)
            next_block += 1
        try:
            cmd,seq,status,ticks,pcm = read_reply(reader)
        except TimeoutError:
            # Repeat unresolved requests in their original order. Each replay uses
            # the exact original frame. Abort rather than silently filling gaps.
            for item in pending.values():
                if item.reply is None:
                    if item.attempts >= 3:
                        raise IOError("Retry budget exhausted; check link and reset board")
                    item.attempts += 1
                    send(writer,item.frame)
            continue
        # Convert a wrapping 16-bit wire sequence into the absolute block index.
        index = base + ((seq - (base+1)) & 0xffff)
        if index not in pending:
            # A delayed duplicate can follow an already accepted replay.
            if ((base - seq) & 0xffff) < 2:
                continue
            raise IOError(f"Unexpected sequence {seq}")
        item = pending[index]
        if cmd != (item.command | 0x80):
            raise IOError("Wrong command in reply")
        if status in (BAD_CRC, SEQUENCE):
            # Other window replies may already be on the wire. Consume them;
            # the timeout path replays the missing prefix in order.
            continue
        if status != OK or len(pcm) != 512:
            raise IOError(f"MCU rejected hop {index}: status {status}")
        if item.reply is None:
            item.reply = (pcm,ticks,(time.perf_counter()-item.started)*1000)
        while base in pending and pending[base].reply is not None:
            item = pending.pop(base)
            pcm,ticks,rtt = item.reply
            result.extend(pcm)
            rows.append((base,(base+1)&0xffff,"audio" if item.valid_samples else "flush",
                         item.valid_samples,ticks,rtt,item.attempts-1))
            base += 1
    return result, rows, time.perf_counter()-start
