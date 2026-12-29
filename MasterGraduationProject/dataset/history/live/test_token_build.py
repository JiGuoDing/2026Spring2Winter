"""Read-only verification: python -B -m unittest live.test_token_build."""
from collections import Counter
import gzip
import json
import unittest

from live.token_build import COLUMNS, DEST, VERSION_COLUMNS, check, packed, sha, source


class TokenChecks(unittest.TestCase):
    def setUp(self):
        empty = sha(packed([]))
        self.versions = [
            [7, 90, "2025-02-01T05:01:00", 83, "known", 100, 1, "abc", empty, sha(packed(["X"]))],
            [7, 91, "2025-02-02T01:00:00", 90, "xml_missing", None, None, None, None, None],
            [7, 92, "2025-02-02T03:00:01", 91, "known", 50, 0, "def", empty, empty],
        ]
        self.rows = [[7,90,"link","X",0,5], [7,90,"ref","",9,15], [7,90,"link","X",50,55]]

    def test_repeat_is_preserved_and_empty_is_known(self):
        audit = check(self.versions, self.rows)
        self.assertEqual(audit["repeated"]["link"], 1)
        self.assertEqual(audit["known_without_edges"], 1)
        self.assertEqual(audit["states"]["xml_missing"], 1)

    def test_unknown_cannot_inherit_tokens(self):
        with self.assertRaisesRegex(ValueError, "Unverified token"):
            check(self.versions, [*self.rows, [7,91,"link","X",0,5]])
        self.versions[1][6] = 1
        with self.assertRaisesRegex(ValueError, "Stale unknown"):
            check(self.versions, self.rows)

    def test_bad_positions_and_foreign_page(self):
        for row in ([7,90,"link","X",50,55], [7,90,"link","X",92,110], [8,90,"link","X",60,65]):
            with self.assertRaises(ValueError):
                check(self.versions, [*self.rows, row])

    def test_missing_reference_and_changed_link(self):
        with self.assertRaisesRegex(ValueError, "reference count"):
            check(self.versions, self.rows[::2])
        self.rows[-1][3] = "Y"
        with self.assertRaisesRegex(ValueError, "target set"):
            check(self.versions, self.rows)

    @unittest.skipUnless(DEST.is_file(), "Signed revision token output is absent")
    def test_actual_payload_and_provenance(self):
        digest = "7840c69f9cebbc7bb3c4d8675afa734e90e14b167f0b3381f16c3a01523ae197"
        blob = DEST.read_bytes()
        self.assertEqual(sha(blob), digest)
        data = json.loads(gzip.decompress(blob))
        self.assertEqual(data["columns"], COLUMNS)
        self.assertEqual(data["version_columns"], VERSION_COLUMNS)
        rows = data["rows"]
        self.assertEqual(data["rows_sha256"], sha(packed(rows)))
        self.assertEqual(Counter(row[2] for row in rows), {"ref":57378, "link":128534, "category":10656})
        _, versions, inputs = source()
        self.assertEqual(data["inputs"], inputs)
        self.assertEqual(data["versions"], versions)
        for key, value in check(versions, rows).items():
            self.assertEqual(data["checks"][key], value)


if __name__ == "__main__":
    unittest.main()
