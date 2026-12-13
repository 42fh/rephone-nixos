"""Synthetic slot, registration and bearer replies. No live network needed."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import modem as data


class DataTest(unittest.TestCase):
    @patch.dict('os.environ', {'MD1_LTE_PROFILE': 'test-profile'})
    def test_enrolled_lte(self):
        sim = '1' * 19
        with patch.object(data, 'sim_ready', True), patch.object(data, 'matched', {1}), \
                patch.object(data, 'mapping', {1:(1,0,32),2:(1,1,0)}), \
                patch.object(data, 'slots', {1:{sim}}), patch('subprocess.run') as query:
            query.return_value.returncode = 0
            query.return_value.stdout = sim + '\norange.fr\nno\n'
            with patch.dict('os.environ', {}, clear=True):
                self.assertFalse(data.enrolled_lte())
                query.assert_not_called()
            self.assertTrue(data.enrolled_lte())
            for wrong in ('2'*19 + '\norange.fr\nno\n', sim + '\norange.fr\nyes\n', sim + '\nexample\nno\n'):
                query.return_value.stdout = wrong
                self.assertFalse(data.enrolled_lte())
            data.matched = {2}
            self.assertFalse(data.enrolled_lte())

    def test_owner_sim(self):
        import tempfile
        with tempfile.TemporaryDirectory() as name, patch.object(data, 'sim_ready', False), \
                patch.object(data, 'matched', set()), patch.object(data, 'mapping', {1: (1,0,0)}):
            directory = Path(name)
            self.assertEqual(data.owner_sim(directory), 'no-ready-sim')
            self.assertEqual(list(directory.iterdir()), [])
            data.sim_ready = True
            data.matched = {2}
            with self.assertRaises(RuntimeError):
                data.owner_sim(directory)
            data.matched = {1}
            self.assertEqual(data.owner_sim(directory), 'owner-sim')
            self.assertEqual([p.name for p in directory.iterdir()], ['owner-sim'])
            self.assertEqual((directory/'owner-sim').stat().st_mode & 0o777, 0o600)

    def test_reassigned_interface(self):
        data.interface.clear()
        with patch.object(data, 'event') as log:
            data.report(28, '+EIF: 100, ifup, 1, 192.0.2.10, 1')
            data.report(28, '+EIF: 100, mtu, 1400')
            self.assertEqual(data.interface, dict(ident=100, addr='192.0.2.10'))
            data.report(58, '+EIF: 201, ifup, 1, 192.0.2.11, 1')
            self.assertEqual(data.interface['ident'] % 100, 1)
            self.assertNotIn('192.0.2.', str(log.call_args_list))

    def test_wait_for_at_indication(self):
        port=Mock()
        port.recv.side_effect=[b'+EIND: 640\r\n', b'+EI', b'ND: 64\r\n']
        with patch.object(data, 'event') as log:
            data.wait_at_ready(port)
            log.assert_called_once_with('at_ready')
        self.assertEqual(port.recv.call_count, 3)
        port.recv.side_effect=[b'']
        with self.assertRaises(ConnectionError):
            data.wait_at_ready(port)

    def test_control(self):
        sim='8'*19
        with patch.object(data,'event') as log:
            for i,line in enumerate([
                f'+ESLOTSINFO: 2,"READY",1,0,"AA","{"1"*32}","{sim}F","READY",1,1,"BB","","{"9"*20}"',
                '+ICCID: '+sim,'+CPIN: READY','+CEREG: 5,"0012","11223344",7,0,0',
                '+CEREG: 3,5,"0012","11223344",7,0,0','+COPS: 1,2,"26203",7',
                '+CGATT: 1','+CGACT: 1,1','+CGPADDR: 1,"10.2.3.4"']):
                data.report(i,line)
            self.assertEqual(data.matched, {1})
            self.assertEqual(data.status['+CEREG'],([3,5],7))
            self.assertEqual(data.status['+COPS'],(1,'26203',7))
            self.assertEqual(data.status['+CGATT'],[1])
            self.assertEqual(data.status['+CGACT'],['1','1'])
            self.assertNotIn(sim,str(log.call_args_list))
            self.assertNotIn('10.2.3.4',str(log.call_args_list))
            data.report(i+1,'+ICCID: '+'9'*20)
            self.assertEqual(data.matched, {2})


if __name__=='__main__':
    unittest.main()
