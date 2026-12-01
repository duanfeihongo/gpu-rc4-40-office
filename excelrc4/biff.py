# -*- coding: utf-8 -*-
"""BIFF8 helpers: record walking and FILEPASS parsing."""

import struct

BOF = 0x0809
EOF = 0x000A
FILEPASS = 0x002F
BOUNDSHEET = 0x0085
SST = 0x00FC


class Record:
    __slots__ = ("offset", "rid", "length", "data")

    def __init__(self, offset, rid, length, data):
        self.offset = offset
        self.rid = rid
        self.length = length
        self.data = data

    @property
    def body_offset(self):
        return self.offset + 4

    def __repr__(self):
        return "<Record 0x%04X@%d len=%d>" % (self.rid, self.offset, self.length)


def iter_records(stream):
    """Yield :class:`Record` until the stream ends (headers are never encrypted)."""
    off, n = 0, len(stream)
    while off + 4 <= n:
        rid, length = struct.unpack_from("<HH", stream, off)
        data = stream[off + 4: off + 4 + length]
        yield Record(off, rid, length, data)
        off += 4 + length


class FilePassInfo:
    """Parsed FILEPASS record (the encryption bootstrap)."""

    __slots__ = ("record", "version", "encryption_type", "salt", "encrypted_verifier",
                 "encrypted_verifier_hash")

    def __init__(self, record):
        d = record.data
        if len(d) < 54:
            raise ValueError("FILEPASS too short (%d bytes) - not RC4 40-bit" % len(d))
        self.record = record
        self.encryption_type = struct.unpack_from("<H", d, 0)[0]
        self.version = (struct.unpack_from("<H", d, 2)[0], struct.unpack_from("<H", d, 4)[0])
        self.salt = d[6:22]
        self.encrypted_verifier = d[22:38]
        self.encrypted_verifier_hash = d[38:54]

    @property
    def is_rc4_40(self):
        return self.encryption_type == 0x0001 and self.version == (1, 1)

    def __repr__(self):
        return "<FILEPASS v%d.%d salt=%s>" % (
            self.version[0], self.version[1], self.salt.hex())


def find_filepass(stream):
    for rec in iter_records(stream):
        if rec.rid == FILEPASS:
            return FilePassInfo(rec)
    return None


def workbook_stream(path):
    from .cfb import CompoundFile
    with open(path, "rb") as fh:
        data = fh.read()
    cfb = CompoundFile(data)
    for name in ("Workbook", "Book"):
        if cfb.has(name):
            return cfb.stream(name)
    raise KeyError("no Workbook stream in %s" % path)
