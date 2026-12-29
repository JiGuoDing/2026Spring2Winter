"""Exercise pre-staged original checks without downloads or filesystem writes."""
import unittest
from unittest.mock import patch, MagicMock
import fetch,base

class Prechecked(unittest.TestCase):
    def verify(self,row,reported):
        path=MagicMock()
        path.parent=fetch.P/'raw'
        path.stat.return_value.st_size=12
        with patch.object(fetch,"source",return_value=path),patch.object(base,"sha",return_value=reported) as counted, \
            patch.object(fetch,"sha",return_value=reported) as metadata,patch.object(fetch,"js") as write, \
            patch.object(fetch.Path,"exists",return_value=False),patch.object(fetch.requests,"get") as network:
            fetch.get_one(dict(row,bytes=12,file="input.7z",url="https://dumps.wikimedia.org/other/input.7z"))
            self.assertEqual(counted.call_count+metadata.call_count,1)
            self.assertEqual(write.call_args.args[1]["sha256"],reported)
            network.assert_not_called()

    def test_signed(self): self.verify({"official_sha256":"a"*64},"a"*64)
    def test_local(self): self.verify({"local_sha256":"b"*64},"b"*64)
    def test_unsigned(self): self.verify({},"c"*64)
    def test_corruption(self):
        with self.assertRaisesRegex(ValueError,"stale source"): self.verify({"official_sha256":"d"*64},"a"*64)
