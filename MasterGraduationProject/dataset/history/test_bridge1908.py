"""Exercise both the free predecessor guard and the race with the main downloader."""
import unittest
from unittest.mock import MagicMock,patch
import bridge_sources as bridge


class Tail(unittest.TestCase):
    def test_guard(self):
        files=[MagicMock(suffix='.7z') for _ in range(5)]
        for f in files:
            f.exists.return_value=False
            f.with_suffix.return_value.exists.return_value=False
        self.assertFalse(bridge.safe_gap(files,2))
        self.assertTrue(bridge.safe_gap(files,4))
        for i in (2,3,4):
            files[i].exists.return_value=True
            self.assertFalse(bridge.safe_gap(files,4))
            files[i].exists.return_value=False
            files[i].with_suffix.return_value.exists.return_value=True
            self.assertFalse(bridge.safe_gap(files,4))
            files[i].with_suffix.return_value.exists.return_value=False

    @unittest.skipUnless(bridge.os.name=='nt','Windows-exclusive staging')
    def test_join_halts_commit(self):
        original=bridge.R
        with patch('sys.argv',['bridge_sources.py','--after1332']),patch.object(bridge,'P') as root,patch('msvcrt.locking'), \
                patch.object(bridge,'source',return_value=root/'raw'/'f'),patch.object(bridge,'ensure_space'), \
                patch.object(bridge,'R') as routes, \
                patch.object(bridge,'safe_gap',side_effect=[True,False]),patch.object(bridge,'valid',return_value=True), \
                patch.object(bridge.fetch,'get_one') as fetch,patch.object(bridge.os,'rename') as move,patch('builtins.print'):
            def path(name):
                if name=='ranges_1333_1356_progress.json':
                    result=MagicMock()
                    result.exists.return_value=False
                    return result
                return original/name
            routes.__truediv__.side_effect=path
            (root/'raw'/'f').parent=root/'raw'
            (root/'raw'/'f').exists.return_value=False
            bridge.main()
            self.assertEqual(fetch.call_count,1)
            move.assert_not_called()

    @unittest.skipUnless(bridge.os.name=='nt','Windows lock guard')
    def test_primary_waits_for_tail(self):
        with patch.object(bridge,'P'),patch('time.sleep') as sleep,patch('msvcrt.locking') as lock:
            lock.side_effect=[PermissionError(),None]
            bridge.wait_tail(1333)
            sleep.assert_called_once_with(1)
            self.assertEqual(lock.call_count,2)
