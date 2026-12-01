# -*- coding: utf-8 -*-
"""Minimal, dependency-free OLE/CFB (Compound File Binary) reader.

Enough of ECMA-376 Part 2 to reach the ``Workbook`` stream of an
Excel 97-2003 file and to patch it back in place.
"""

import struct

MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

FREESECT = 0xFFFFFFFF
ENDOFCHAIN = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD

ENTRY_EMPTY = 0
ENTRY_STORAGE = 1
ENTRY_STREAM = 2
ENTRY_ROOT = 5


class CFBError(Exception):
    pass


class DirectoryEntry:
    __slots__ = ("index", "name", "type", "start", "size", "left", "right", "child")

    def __init__(self, index, raw):
        name_len = struct.unpack_from("<H", raw, 0x40)[0]
        self.index = index
        self.name = raw[: max(0, name_len - 2)].decode("utf-16-le", "replace")
        self.type = raw[0x42]
        self.left, self.right, self.child = struct.unpack_from("<III", raw, 0x44)
        self.start, self.size = struct.unpack_from("<II", raw, 0x74)

    def __repr__(self):
        return "<DirectoryEntry %r type=%d size=%d>" % (self.name, self.type, self.size)


class CompoundFile:
    """Read-only view over a CFB container."""

    def __init__(self, data):
        if len(data) < 512 or data[:8] != MAGIC:
            raise CFBError("not an OLE compound file")
        self.raw = bytes(data)
        (self.major, self.minor, _byteorder, sector_shift, mini_shift) = struct.unpack_from(
            "<HHHHH", self.raw, 0x18)
        self.sector_size = 1 << sector_shift
        self.mini_size = 1 << mini_shift
        (self.num_fat, self.first_dir, _tx, self.mini_cutoff,
         self.first_minifat, self.num_minifat, self.first_difat,
         self.num_difat) = struct.unpack_from("<IIIIIIII", self.raw, 0x2C)

        self._fat = self._read_fat()
        self.directories = self._read_directories()
        self._ministream = b""
        root = self.directories[0] if self.directories else None
        if root is not None and root.size:
            self._ministream = self._read_chain(root.start)
        self._minifat = self._read_minifat()

    # ---------------------------------------------------------------- reading
    def _sector(self, index):
        off = (index + 1) * self.sector_size
        return self.raw[off:off + self.sector_size]

    def _read_fat(self):
        difat = list(struct.unpack_from("<109I", self.raw, 0x4C))
        sect, guard = self.first_difat, 0
        per = self.sector_size // 4
        while sect not in (ENDOFCHAIN, FREESECT) and guard < 100000:
            guard += 1
            values = struct.unpack_from("<%dI" % per, self._sector(sect), 0)
            difat.extend(values[:-1])
            sect = values[-1]
        fat = []
        fat_sectors = [s for s in difat if s not in (FREESECT, ENDOFCHAIN)][: self.num_fat]
        for s in fat_sectors:
            fat.extend(struct.unpack_from("<%dI" % per, self._sector(s), 0))
        return fat

    def _read_minifat(self):
        if not self.num_minifat or self.first_minifat in (ENDOFCHAIN, FREESECT):
            return []
        raw = self._read_chain(self.first_minifat)
        return list(struct.unpack_from("<%dI" % (len(raw) // 4), raw, 0))

    def _read_directories(self):
        raw = self._read_chain(self.first_dir)
        entries = []
        for i in range(len(raw) // 128):
            entries.append(DirectoryEntry(i, raw[i * 128:(i + 1) * 128]))
        return entries

    def sector_chain(self, start):
        chain, seen = [], set()
        s = start
        while s not in (ENDOFCHAIN, FREESECT) and s < len(self._fat) and s not in seen:
            seen.add(s)
            chain.append(s)
            s = self._fat[s]
        return chain

    def _read_chain(self, start):
        return b"".join(self._sector(s) for s in self.sector_chain(start))

    def _read_mini_chain(self, start):
        chain, seen, out = [], set(), []
        s = start
        while s not in (ENDOFCHAIN, FREESECT) and s < len(self._minifat) and s not in seen:
            seen.add(s)
            off = s * self.mini_size
            out.append(self._ministream[off:off + self.mini_size])
            s = self._minifat[s]
        return b"".join(out)

    # ------------------------------------------------------------------ api
    def entry(self, name):
        for e in self.directories:
            if e.name == name and e.type == ENTRY_STREAM:
                return e
        return None

    def stream(self, name):
        e = self.entry(name)
        if e is None:
            raise KeyError(name)
        data = self._read_mini_chain(e.start) if e.size < self.mini_cutoff else self._read_chain(e.start)
        return data[: e.size]

    def has(self, name):
        return self.entry(name) is not None

    def stream_names(self):
        return [e.name for e in self.directories if e.type == ENTRY_STREAM]
