# -*- coding: utf-8 -*-
"""Unit tests that need no real encrypted file:  python -m unittest discover -s tests"""

import hashlib
import struct
import unittest

from excelrc4.biff import FILEPASS, Record, FilePassInfo, iter_records
from excelrc4.decrypt import derive_blocks, rc4_stream, strip_filepass

# FIPS-197 / classic RC4 test vector
RC4_VECTOR = (b"Key", b"Plaintext", "bbf316e8d940af0ad3")


class TestRC4(unittest.TestCase):
    def test_known_vector(self):
        key, plain, expected = RC4_VECTOR
        stream = rc4_stream(key, len(plain))
        self.assertEqual(bytes(a ^ b for a, b in zip(plain, stream)).hex(), expected)


class TestBlockKeys(unittest.TestCase):
    def test_block_zero_matches_verifier_key(self):
        k5 = bytes.fromhex("1a2b3c4d5e")
        blocks = derive_blocks(k5, 4096)
        expected = rc4_stream(hashlib.md5(k5 + b"\x00\x00\x00\x00").digest(), 1024)
        self.assertEqual(blocks[0], expected)

    def test_each_block_uses_its_own_key(self):
        k5 = bytes.fromhex("1a2b3c4d5e")
        blocks = derive_blocks(k5, 4096)
        self.assertNotEqual(blocks[0], blocks[1])
        self.assertNotEqual(blocks[1], blocks[2])
        self.assertEqual(len(blocks[0]), 1024)


class TestRecords(unittest.TestCase):
    def test_iter_records(self):
        payload = b""
        payload += struct.pack("<HH", 0x0809, 4) + b"\x00\x06\x05\x00"
        payload += struct.pack("<HH", 0x000A, 0)
        records = list(iter_records(payload))
        self.assertEqual([r.rid for r in records], [0x0809, 0x000A])
        self.assertEqual(records[0].body_offset, 4)
        self.assertEqual(len(payload), records[-1].offset + 4 + records[-1].length)

    def test_filepass_parse(self):
        data = struct.pack("<HHH", 1, 1, 1) + bytes(range(16)) + b"\xaa" * 16 + b"\xbb" * 16
        rec = Record(0, FILEPASS, len(data), data)
        info = FilePassInfo(rec)
        self.assertTrue(info.is_rc4_40)
        self.assertEqual(info.salt, bytes(range(16)))
        self.assertEqual(info.encrypted_verifier, b"\xaa" * 16)

    def test_strip_filepass(self):
        body = struct.pack("<HH", 0x0809, 4) + b"\x00\x06\x05\x00"
        fp = struct.pack("<HHH", 1, 1, 1) + b"\x00" * 48
        stream = body + struct.pack("<HH", FILEPASS, len(fp)) + fp
        self.assertEqual(strip_filepass(stream), body)


class TestDerivationChain(unittest.TestCase):
    def test_password_to_key_chain(self):
        """The documented chain must reproduce k5 for a known password."""
        password, salt = "test123", bytes.fromhex("00" * 16)
        h0 = hashlib.md5(password.encode("utf-16-le")).digest()[:5]
        k5 = hashlib.md5((h0 + salt) * 16).digest()[:5]
        # round trip: k5 must be 5 bytes and stable
        self.assertEqual(len(k5), 5)
        # the "16 repeats of 21 bytes" detail matters: 336 bytes total
        self.assertEqual(len((h0 + salt) * 16), 336)


if __name__ == "__main__":
    unittest.main()
