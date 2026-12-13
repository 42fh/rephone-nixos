# SPDX-License-Identifier: GPL-2.0-only
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import select
import signal
import struct
import subprocess
import sys
import time

LOW, HIGH = 875, 1080
STEP = 1600
G_TUNER = 0xc054561d
S_FREQ = 0x402c5639
G_FREQ = 0xc02c5638
S_CTRL = 0xc008561c
MUTE = 0x980909


def tune(fd, channel):
    if not LOW <= channel <= HIGH:
        raise ValueError('Outside the FM band')
    fcntl.ioctl(fd, S_FREQ, struct.pack('=III32x', 0, 1, channel * STEP))
    current = bytearray(44)
    fcntl.ioctl(fd, G_FREQ, current)
    if struct.unpack_from('=II', current, 4) != (1, channel * STEP):
        raise OSError('Tuner frequency mismatch')


def status(fd):
    data = bytearray(84)
    fcntl.ioctl(fd, G_TUNER, data)
    channels, _, strength = struct.unpack_from('=IIi', data, 52)
    return round(strength * 100 / 65535), bool(channels & 2)


# IEC 62106-4:2018, tables 4 and 5.
G0 = ('\ufffd' * 32 +
      ''.join(map(chr, range(32, 127))).translate(str.maketrans('$^`~', '¤―‖‾')) +
      '\ufffd'
      'áàéèíìóòúùÑÇŞß¡Ĳ'
      'âäêëîïôöûüñçşğıĳ'
      'ªα©‰Ğěňőπ€£$←↑→↓'
      'º¹²³±İńűµ¿÷°¼½¾§'
      'ÁÀÉÈÍÌÓÒÚÙŘČŠŽÐĿ'
      'ÂÄÊËÎÏÔÖÛÜřčšžđŀ'
      'ÃÅÆŒŷÝÕØÞŊŔĆŚŹŦð'
      'ãåæœŵýõøþŋŕćśźŧ\ufffd')


def decode_g0(data):
    return ''.join(' ' if b == 10 else G0[b] for b in data).strip()


class RadioText:
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = None
        self.parts = {}
        self.text = ''
        self.last = None

    def add(self, b, c, d, now):
        key = b & 0x810
        slot = b & 15
        data = struct.pack('>H', d) if b & 0x800 else struct.pack('>HH', c, d)
        if key != self.key or self.parts.get(slot, data) != data:
            self.reset()
        self.key = key
        self.last = now
        self.parts[slot] = data
        value = bytearray()
        for i in range(16):
            if i not in self.parts:
                return
            for byte in self.parts[i]:
                if byte in (0, 13):
                    self.text = decode_g0(value)
                    return
                value.append(byte)
        self.text = decode_g0(value)


class ProgrammeService:
    def __init__(self):
        self.reset()

    def reset(self):
        self.rt = RadioText()
        self.pi = None
        self.parts = {}
        self.candidate = self.name = ''
        self.last = None

    def feed(self, blocks, now):
        if self.last is not None and now - self.last > 6:
            self.parts.clear()
            self.candidate = self.name = ''
            self.last = None
        if self.rt.last is not None and now - self.rt.last > 10:
            self.rt.reset()
        for a, ia, b, ib, c, ic, d, id_ in struct.iter_unpack('<HBHBHBHB', blocks):
            tags = ia, ib, ic, id_
            if any(tag & 0x80 for tag in tags):
                continue
            version_b = bool(b & 0x800)
            if tuple(tag & 7 for tag in tags) != (0, 1, 4 if version_b else 2, 3):
                continue
            if not a or (version_b and c != a):
                continue
            if a != self.pi:
                self.reset()
                self.pi = a
            if b >> 12 == 2:
                self.rt.add(b, c, d, now)
            if b >> 12:
                continue
            self.last = now
            pair = d.to_bytes(2, 'big')
            if any(G0[x] == '\ufffd' for x in pair):
                self.parts.clear()
                self.candidate = self.name = ''
                continue
            part = b & 3
            if part in self.parts and self.parts[part] != pair:
                self.parts.clear()
                self.candidate = self.name = ''
            self.parts[part] = pair
            if len(self.parts) == 4:
                text = decode_g0(b''.join(self.parts[i] for i in range(4)))
                self.name = text if text == self.candidate else ''
                self.candidate = text
                self.parts.clear()
        return self.name

    def read(self, fd):
        try:
            blocks = os.read(fd, 192)
        except BlockingIOError:
            blocks = b''
        if blocks and os.environ.get('REPHONE_FM_TRACE_RDS') == '1':
            print('RDS', blocks.hex(), file=sys.stderr, flush=True)
        self.feed(blocks, time.monotonic())


def supports_rds(fd):
    data = bytearray(84)
    fcntl.ioctl(fd, G_TUNER, data)
    return bool(struct.unpack_from("=I", data, 40)[0] & 0x100)


def mixer(*args):
    return subprocess.check_output(['amixer', '-c', 'Headphones', *args],
                                   text=True, timeout=3, env=dict(os.environ, LC_ALL='C'))


def plugged():
    return 'values=on' in mixer('cget', 'iface=CARD,name=Headphone Jack')


def stop_process(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@contextlib.contextmanager
def audio():
    pcm = Path('/proc/asound/pcm').read_text()
    match = re.search(r'^(\d+)-(\d+): FM Capture ', pcm, re.M)
    if not match:
        raise OSError('FM capture device unavailable')
    card, device = map(int, match.groups())
    if Path('/proc/asound/Headphones').resolve().name != f'card{card}':
        raise OSError('Unexpected FM sound card')
    for name in re.findall(r"name='(UL2_CH[12] [^']+ Switch)'", mixer('controls')):
        if 'CONNSYS_I2S' not in name and 'values=on' in mixer('cget', 'name=' + name):
            raise OSError('Another source is using the FM capture path')
    with contextlib.ExitStack() as stack:
        for i in (1, 2):
            name = f'name=UL2_CH{i} CONNSYS_I2S_CH{i} Switch'
            mixer('cset', name, 'on')
            stack.callback(mixer, 'cset', name, 'off')
        source = subprocess.Popen(['arecord', '-q', '-D', f'hw:{card},{device}',
                                   '-t', 'raw', '-f', 'S16_LE', '-r', '44100', '-c', '2',
                                   '--buffer-time=500000', '--period-time=25000'], stdout=subprocess.PIPE,
                                  stdin=subprocess.DEVNULL)
        stack.callback(stop_process, source)
        sink = subprocess.Popen(['pw-cat', '--playback', '--raw', '--rate=44100',
                                 '--channels=2', '--format=s16', '--volume=0.25',
                                 '--media-role=Music', '-'], stdin=source.stdout)
        source.stdout.close()
        stack.callback(stop_process, sink)
        yield source, sink


def send(**values):
    print(json.dumps(values), flush=True)


def peak(left, middle, right):
    return middle >= 55 and middle >= max(left, right) + 4


def worker(channel):
    device, = [p for p in Path('/sys/class/video4linux').glob('radio*')
               if (p/'name').read_text().strip() == 'MT6631 FM']
    if not plugged():
        raise OSError('Plug in wired headphones for the antenna')
    with open('/dev/' + device.name, 'r+b', buffering=0) as tuner:
        fd = tuner.fileno()
        os.set_blocking(fd, False)
        decoder = ProgrammeService()
        serial = 0
        tune(fd, channel)
        rds = supports_rds(fd)
        fcntl.ioctl(fd, S_CTRL, struct.pack('=Ii', MUTE, 0))
        pending = b''
        scanning = 0
        remaining = 0
        check_at = 0
        with audio() as processes:
            while True:
                if any(p.poll() is not None for p in processes):
                    raise OSError('FM audio stream stopped')
                if time.monotonic() >= check_at:
                    if not plugged():
                        raise OSError('Headphones disconnected')
                    check_at = time.monotonic() + .5
                    level, stereo = status(fd)
                    if rds and not scanning:
                        decoder.read(fd)
                    send(channel=channel, level=level, stereo=stereo, scanning=bool(scanning),
                         serial=serial, ps=decoder.name, rt=decoder.rt.text)
                if select.select([sys.stdin], [], [], 0 if scanning else .12)[0]:
                    chunk = os.read(0, 4096)
                    if not chunk:
                        return
                    pending += chunk
                    lines = pending.split(b'\n')
                    pending = lines.pop()
                    if not lines:
                        continue
                    serial, target = map(int, lines[-1].split())
                    decoder.reset()
                    if target in (-1, 1):
                        scanning = target
                        origin = channel
                        previous = status(fd)[0]
                        before = None
                        remaining = HIGH - LOW + 1
                        fcntl.ioctl(fd, S_CTRL, struct.pack('=Ii', MUTE, 1))
                    else:
                        scanning = 0
                        tune(fd, target)
                        channel = target
                        fcntl.ioctl(fd, S_CTRL, struct.pack('=Ii', MUTE, 0))
                        check_at = 0
                if scanning:
                    channel = LOW + (channel - LOW + scanning) % (HIGH - LOW + 1)
                    tune(fd, channel)
                    remaining -= 1
                    level, stereo = status(fd)
                    found = before is not None and peak(before, previous, level)
                    if found or not remaining:
                        channel = (LOW + (channel - LOW - scanning) % (HIGH - LOW + 1)
                                   if found else origin)
                        tune(fd, channel)
                        scanning = 0
                        fcntl.ioctl(fd, S_CTRL, struct.pack('=Ii', MUTE, 0))
                        level, stereo = status(fd)
                    before, previous = previous, level
                    if rds and not scanning:
                        decoder.read(fd)
                    send(channel=channel, level=level, stereo=stereo, scanning=bool(scanning),
                         serial=serial, ps=decoder.name, rt=decoder.rt.text)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        worker(int(sys.argv[1]))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        send(error=str(exc))
        sys.exit(1)
