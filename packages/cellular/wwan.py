"""One-way handoff to ModemManager after verified slot 1 initialization."""
from pathlib import Path
import ipaddress
import select
import socket
import time

CONTROL = '/run/md1-at/control'


def serve(port):
    port.settimeout(5)
    port.sendall(b'WWAN')
    for _ in range(100):
        if Path('/dev/wwan0at0').exists() and Path('/sys/class/net/wwan0').exists():
            break
        time.sleep(.1)
    else:
        raise RuntimeError('missing Linux WWAN ports')

    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        listener.bind(CONTROL)
        listener.listen(2)
        active = False
        while True:
            ready = select.select([listener, port], [], [])[0]
            if port in ready and not port.recv(8192):
                raise ConnectionError('transport closed')
            if listener not in ready:
                continue
            client, _ = listener.accept()
            with client:
                client.settimeout(3)
                try:
                    cmd = client.recv(32)
                    if cmd == b'EXIT':
                        if active:
                            port.sendall(b'IPOFF')
                        return
                    if cmd == b'IPOFF':
                        if active:
                            port.sendall(cmd)
                        active = False
                    elif (len(cmd) == 9 and cmd[:4] == b'IPON' and
                          cmd[8] <= 20 and cmd[8] != 8 and not active):
                        addr = ipaddress.IPv4Address(cmd[4:8])
                        if addr.is_unspecified or addr.is_loopback or addr.is_multicast:
                            continue
                        port.sendall(cmd)
                        active = True
                    else:
                        continue
                    client.sendall(b'OK')
                except (TimeoutError, ConnectionResetError, BrokenPipeError):
                    continue


if __name__ == '__main__':
    import sys
    if sys.argv[1:] != ['exit']:
        raise SystemExit('expected exit')
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
        client.settimeout(35)
        client.connect(CONTROL)
        client.sendall(b'EXIT')
        while client.recv(32):
            pass
