import unittest
from types import SimpleNamespace

from validate_font import _table_checksum, _table_checksum_mismatches


class FontChecksumTests(unittest.TestCase):
    def test_table_checksum_uses_word_padding_and_ignores_head_adjustment(self):
        self.assertEqual(_table_checksum(b"\x00\x00\x00\x01\xff", "test"), 0xFF000001)
        head = b"\0" * 8 + b"\x01\x02\x03\x04" + b"\0" * 4
        changed_adjustment = b"\0" * 8 + b"\xaa\xbb\xcc\xdd" + b"\0" * 4
        self.assertEqual(_table_checksum(head, "head"), _table_checksum(changed_adjustment, "head"))

    def test_recorded_table_checksum_mismatch_is_reported(self):
        data = b"\0\0\0\1"
        expected = _table_checksum(data, "test")
        class Reader:
            tables = {"test": SimpleNamespace(checkSum=expected)}

            def __getitem__(self, tag):
                return data

        reader = Reader()
        self.assertEqual(_table_checksum_mismatches(reader), [])
        reader.tables["test"].checkSum = expected + 1
        self.assertEqual(
            _table_checksum_mismatches(reader),
            [{
                "table": "test",
                "recorded": f"{expected + 1:08x}",
                "actual": f"{expected:08x}",
            }],
        )


if __name__ == "__main__":
    unittest.main()
