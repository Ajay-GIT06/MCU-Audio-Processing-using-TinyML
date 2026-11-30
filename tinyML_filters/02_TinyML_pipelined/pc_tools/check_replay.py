"""Inject lost replies and conflicting sequences into the host transport and C parser."""
import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"pc_tools"))
from run import transport
from window import HEADER, handshake, packet, read_reply, send, stream


class LoseFirstReply:
    """Discard all of reply A, deliver B, then signal one clean-boundary timeout."""
    def __init__(self, reader):
        self.reader = reader
        self.headers = 0

    def read(self, count):
        if count == HEADER.size:
            self.headers += 1
            if self.headers == 1:
                read_reply(self.reader)
            elif self.headers == 2:
                return b""
        return self.reader.read(count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host-gcc", default="gcc")
    args = parser.parse_args()
    args.port = None
    data = (ROOT/"audio/hello/noisy.pcm").read_bytes()
    with tempfile.TemporaryDirectory(dir=ROOT) as scratch:
        with transport(args,Path(scratch)) as (rx,tx):
            handshake(rx,tx)
            normal,_,_ = stream(rx,tx,data,2)
            handshake(rx,tx)
            recovered,rows,_ = stream(LoseFirstReply(rx),tx,data,2)
            if recovered != normal or sum(row[-1] for row in rows) != 1:
                raise RuntimeError("Lost reply recovery changed output or retry count")

            handshake(rx,tx)
            def request(frame):
                send(tx,frame)
                return read_reply(rx)

            block = data[:512]
            a = packet(3,1,block)
            b = packet(3,2,block)
            damaged = bytearray(a)
            damaged[-1] ^= 1
            if request(damaged)[2] != 1 or request(b)[2] != 6:
                raise RuntimeError("CRC rejection or gap detection failed")
            first = request(a)
            second = request(b)
            if first[2] or second[2] or request(a) != first:
                raise RuntimeError("Two-slot replay cache failed")
            changed = bytearray(block)
            changed[0] ^= 1
            if request(packet(3,1,changed))[2] != 7:
                raise RuntimeError("Conflicting sequence reuse went undetected")
            if request(packet(3,3,block))[2] != 0:
                raise RuntimeError("Rejected packets advanced filter sequence")
    print("PASS: lost reply, two-credit replay, bad CRC, out-of-order and conflicting requests")


if __name__ == "__main__":
    main()
