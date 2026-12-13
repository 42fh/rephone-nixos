"""Synthetic boot-time slot maps. The second SIM never gains a data profile."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import modem


class Slots(unittest.TestCase):
    def check(self, second, expected=None, primary='1'*19, first='READY', dual=False, ready=False):
        with tempfile.TemporaryDirectory() as tmp, patch.object(modem, 'event') as log, \
                patch.object(modem, 'slots', {}), patch.object(modem, 'slot_state', {}), \
                patch.object(modem, 'mapping', {}), patch.object(modem, 'matched', set()), \
                patch.object(modem, 'sim_ready', False):
            modem.report(5, '+ESLOTSINFO: 2,'+first+',1,0,,,'+'1'*19+','+second)
            modem.report(6, '+ICCID: '+primary)
            modem.report(7, '+CPIN: READY')
            modem.publish_slots(Path(tmp), dual=dual)
            files = list(Path(tmp).iterdir())
            wanted = [expected] if expected else []
            if ready:
                wanted.append('dual-ready')
            self.assertCountEqual([p.name for p in files], wanted)
            for p in files:
                self.assertEqual(p.stat().st_mode & 0o777, 0o600)
                self.assertEqual(p.stat().st_size, 0)
            for identity in ['1'*19,'2'*19]:
                self.assertNotIn(identity, repr(log.call_args_list))

    def test_population(self):
        self.check('+CME ERROR: 10,1,1,,,', 'slot2-empty')
        self.check('READY,1,1,,,'+'2'*19+'F', 'slot2-present')

    def test_intact_primary(self):
        self.check('+CME ERROR: 10,1,1,,,', 'slot2-empty', first='other')
        self.check('+CME ERROR: 10,1,1,,,', first='+CME ERROR: 14')

    def test_contradictory_status(self):
        for status in ('+CME ERROR: 10', '+CME ERROR: 14', 'UNKNOWN'):
            self.check(status+',1,1,,,'+'2'*19)

    def test_ambiguous(self):
        for slot in ['READY,1,1,,,', 'READY,1,1,,,123', 'READY,1,0,,,'+'2'*19,
                     'READY,1,1,,,'+'1'*19, '+CME ERROR: 14,1,1,,,']:
            self.check(slot)
        self.check('READY,1,1,,,'+'2'*19, primary='2'*19)

    def test_prefixed_status(self):
        self.check('+CPIN: READY,1,1,,,'+'2'*19+'F', 'slot2-present', first='+CPIN: READY')
        self.check('+CME ERROR: 14,1,1,,,'+'2'*19)
        self.check('+CPIN: READY,1,1,,,'+'2'*19, first='+CME ERROR: 14')

    def test_busy_recheck(self):
        with patch.object(modem,'slot_state',{2:'busy'}), patch('time.sleep'), \
                patch.object(modem,'query') as ask:
            def reply(port, index, cmd):
                self.assertEqual(cmd, 'AT+ESLOTSINFO?')
                modem.slot_state[2] = 'busy' if index < 7 else 'present'
                return 'OK'
            ask.side_effect = reply
            self.assertEqual(modem.settle_secondary(None,5),7)
            self.assertEqual(modem.slot_state[2], 'present')
            self.assertEqual(ask.call_count,2)

    def test_owner_dual_power(self):
        for status in ('+CPIN: READY', '+CPIN: SIM PIN', 'SIM PUK'):
            self.check(status+',1,1,,,'+'2'*19, 'slot2-present', first='+CPIN: READY',
                       dual=True, ready=status=='+CPIN: READY')
        self.check('READY,1,1,,,'+'2'*19, 'slot2-present', first='other', dual=True)
        self.check('READY,1,1,,,'+'1'*19, dual=True)
        self.check('+CME ERROR: 10,1,1,,,', 'slot2-empty', dual=True)

    def test_busy_bound(self):
        with patch.object(modem,'slot_state',{2:'busy'}), patch('time.sleep'), \
                patch.object(modem,'query') as ask:
            def busy(*args):
                modem.slot_state[2] = 'busy'
                return 'OK'
            ask.side_effect = busy
            self.assertEqual(modem.settle_secondary(None,5),8)
            self.assertEqual(ask.call_count,3)
