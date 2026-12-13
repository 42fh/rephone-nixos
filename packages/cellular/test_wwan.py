"""Synthetic SIM profile and CLDMA handoff tests. No real identifiers."""
from pathlib import Path
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wwan


class ProfileTest(unittest.TestCase):
    def test_link_control(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(wwan,'CONTROL',directory+'/control'), patch.object(Path,'exists',return_value=True):
            def command(msg):
                with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as client:
                    client.settimeout(2)
                    client.connect(wwan.CONTROL)
                    client.sendall(msg)
                    return client.recv(32)
            worker, driver = socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
            with worker, driver:
                driver.settimeout(2)
                thread=threading.Thread(target=wwan.serve,args=(worker,),daemon=True)
                thread.start()
                self.assertEqual(driver.recv(32),b'WWAN')
                for _ in range(100):
                    if os.path.exists(wwan.CONTROL):
                        break
                    time.sleep(.01)
                for bad in (b'IPON\x00\x00\x00\x00\x00',b'IPON\xc0\x00\x02\x01\x08',b'OPEN'):
                    self.assertEqual(command(bad),b'')
                for index in (0,1):
                    msg=b'IPON\xc0\x00\x02\x01'+bytes([index])
                    self.assertEqual(command(msg),b'OK')
                    self.assertEqual(driver.recv(32),msg)
                    self.assertEqual(command(msg),b'')
                    self.assertEqual(command(b'IPOFF'),b'OK')
                    self.assertEqual(driver.recv(32),b'IPOFF')
                command(b'EXIT')
                thread.join(2)
                self.assertFalse(thread.is_alive())


if __name__=='__main__':
    unittest.main()
