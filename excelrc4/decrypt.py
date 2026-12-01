# -*- coding: utf-8 -*-
"""Turn a recovered 40-bit key into a password-free .xls.

The workbook stream is encrypted in 1024-byte blocks; each block gets its own
RC4 key ``MD5(k5 || block_number_le32)`` and the keystream restarts at the
block boundary. Record headers are never encrypted but they *do* advance the
keystream, and a few structural fields (BOF payload, BOUNDSHEET position) are
stored in the clear. See docs/format.md.
"""

import hashlib
import struct

from .biff import BOF, BOUNDSHEET, FILEPASS, iter_records
from .cfb import CompoundFile

BLOCK = 1024
DEFAULT_PLAIN_UNTIL = 214      # records up to and including WriteAccess


def rc4_stream(key, n):
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    while len(out) < n:
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out.append(s[(s[i] + s[j]) & 0xFF])
    return bytes(out)


def derive_blocks(k5, size):
    count = size // BLOCK + 2
    return [rc4_stream(hashlib.md5(k5 + struct.pack("<I", b)).digest(), BLOCK)
            for b in range(count)]


def _looks_plain_bof(data):
    return len(data) >= 4 and data[0] == 0x00 and data[1] == 0x06 and \
        struct.unpack_from("<H", data, 2)[0] in (0x0005, 0x0010, 0x0020, 0x0040)


def _looks_plain_boundsheet(data, bof_offsets):
    """Only the first 4 bytes (lbPlyPos) are stored in the clear.

    The bytes that follow are encrypted, so the reliable test is whether the
    pointer lands exactly on a BOF record offset.
    """
    if len(data) < 4:
        return False
    pos = struct.unpack_from("<I", data, 0)[0]
    return pos in bof_offsets


def _plausible(rid, data):
    """Small confidence score: does this record data look like real BIFF?"""
    if rid == 0x00E1:                       # InterfaceHdr -> codepage 1200
        return 3 if data == b"\xb0\x04" else 0
    if rid == 0x0042:                       # Codepage
        return 3 if len(data) >= 2 and struct.unpack_from("<H", data, 0)[0] in (1200, 1252, 367) else 0
    if rid in (0x0012, 0x0013, 0x0161):     # Protect / Password / DSF  (0 or 1)
        return 1 if len(data) >= 2 and data[:2] in (b"\x00\x00", b"\x01\x00") else 0
    if rid in (0x00E2, 0x01C0):             # InterfaceEnd / empty marker
        return 1 if len(data) == 0 else 0
    if rid == 0x005C:                       # WriteAccess: cch + flags + UTF-16 name
        if len(data) > 3 and 0 < data[0] < 64 and data[1] in (0, 1):
            return 2
        return 0
    return 0


def _score(dec, raw, until):
    """Compare the plaintext-prefix hypothesis against the raw bytes."""
    score = 0
    for rec in iter_records(raw):
        if rec.body_offset < until:
            score += _plausible(rec.rid, raw[rec.body_offset:rec.body_offset + rec.length])
    for rec in iter_records(dec):
        if rec.body_offset >= until:
            score += _plausible(rec.rid, dec[rec.body_offset:rec.body_offset + rec.length])
    records = list(iter_records(dec))
    bofs = {r.offset for r in records if r.rid == BOF}
    for rec in records:
        if rec.rid == BOF and rec.length >= 4:
            if struct.unpack_from("<H", rec.data, 2)[0] in (0x0005, 0x0010):
                score += 5
        elif rec.rid == BOUNDSHEET and rec.length >= 6:
            pos = struct.unpack_from("<I", rec.data, 0)[0]
            if pos in bofs:
                score += 3
        elif rec.rid == 0x00FC:
            score += 4
    if records and records[-1].offset + 4 + records[-1].length == len(dec):
        score += 5
    return score


def _record_plain_score(rid, data):
    return _plausible(rid, data)


def _detect_boundary(records, after, blocks, max_scan=12):
    """Find where encryption starts.

    Writers differ: some leave the whole header block (InterfaceHdr .. WriteAccess)
    in clear text, others start encrypting right after InterfaceEnd. Walk the first
    records and stop at the first one whose decrypted form is clearly *more*
    plausible than the raw bytes.
    """
    scanned = 0
    for rec in records:
        if rec.offset < after:
            continue
        scanned += 1
        if scanned > max_scan:
            break
        raw_score = _plausible(rec.rid, rec.data)
        dec = bytearray(rec.data)
        for i in range(rec.length):
            p = rec.body_offset + i
            dec[i] = rec.data[i] ^ blocks[p >> 10][p & 1023]
        dec_score = _plausible(rec.rid, bytes(dec))
        if dec_score > raw_score:
            return rec.body_offset
    return after


def decrypt_workbook(workbook, k5, plain_until=None, verbose=False):
    """Return (plaintext_stream, info-dict)."""
    fp = None
    for rec in iter_records(workbook):
        if rec.rid == FILEPASS:
            fp = rec
            break
    if fp is None:
        return bytes(workbook), {"encrypted": False}

    blocks = derive_blocks(k5, len(workbook))
    records = list(iter_records(workbook))
    bof_offsets = {r.offset for r in records if r.rid == BOF}
    plain_bof = _looks_plain_bof(next(r for r in records if r.rid == BOF).data)
    bs = next((r for r in records if r.rid == BOUNDSHEET), None)
    plain_bs = _looks_plain_boundsheet(bs.data, bof_offsets) if bs else False

    after_fp = fp.offset + 4 + fp.length
    if plain_until is None:
        plain_until = _detect_boundary(records, after_fp, blocks)
    if verbose:
        print("    detected plain prefix ends at %d (FILEPASS ends at %d)"
              % (plain_until, after_fp))

    out = bytearray(workbook)
    for rec in records:
        body = rec.body_offset
        if body < plain_until:
            continue
        if rec.rid == BOF and plain_bof:
            continue
        start = body + 4 if (rec.rid == BOUNDSHEET and plain_bs) else body
        for p in range(start, body + rec.length):
            out[p] = workbook[p] ^ blocks[p >> 10][p & 1023]

    info = {"encrypted": True, "plain_until": plain_until,
            "plain_bof": plain_bof, "plain_boundsheet": plain_bs,
            "filepass_offset": fp.offset, "filepass_length": 4 + fp.length}
    return bytes(out), info


def strip_filepass(stream):
    for rec in iter_records(stream):
        if rec.rid == FILEPASS:
            return stream[:rec.offset] + stream[rec.offset + 4 + rec.length:]
    return stream


def rebuild(src_path, dst_path, k5, verbose=False):
    """Decrypt ``src_path`` and write a password-free copy to ``dst_path``."""
    with open(src_path, "rb") as fh:
        data = bytearray(fh.read())
    cfb = CompoundFile(bytes(data))
    entry = cfb.entry("Workbook") or cfb.entry("Book")
    if entry is None:
        raise KeyError("no Workbook stream")
    if entry.size < cfb.mini_cutoff:
        raise NotImplementedError("workbook stream lives in the mini-stream")

    chain = cfb.sector_chain(entry.start)
    raw = b"".join(data[(s + 1) * cfb.sector_size:(s + 2) * cfb.sector_size] for s in chain)
    workbook = raw[:entry.size]

    plain, info = decrypt_workbook(workbook, k5, verbose=verbose)
    if not info["encrypted"]:
        raise ValueError("file is not encrypted")
    stripped = strip_filepass(plain)

    capacity = len(chain) * cfb.sector_size
    if len(stripped) > capacity:
        raise ValueError("decrypted stream does not fit in the existing sector chain")
    payload = stripped + b"\x00" * (capacity - len(stripped))
    for i, sector in enumerate(chain):
        off = (sector + 1) * cfb.sector_size
        data[off:off + cfb.sector_size] = payload[i * cfb.sector_size:(i + 1) * cfb.sector_size]

    # patch the directory entry size of the Workbook stream
    dir_sectors = cfb.sector_chain(cfb.first_dir)
    slot = entry.index // (cfb.sector_size // 128)
    inner = entry.index % (cfb.sector_size // 128)
    off = (dir_sectors[slot] + 1) * cfb.sector_size + inner * 128 + 0x78
    struct.pack_into("<I", data, off, len(stripped))

    with open(dst_path, "wb") as fh:
        fh.write(bytes(data))
    return {"original_size": entry.size, "new_size": len(stripped),
            "file_size": len(data), "info": info}


def make_hash_from_file(path):
    """Return the hashcat-compatible ``$oldoffice$1`` line for a file."""
    with open(path, "rb") as fh:
        cfb = CompoundFile(fh.read())
    stream = cfb.stream("Workbook") if cfb.has("Workbook") else cfb.stream("Book")
    from .biff import find_filepass
    info = find_filepass(stream)
    if info is None:
        raise ValueError("file is not encrypted")
    if not info.is_rc4_40:
        raise ValueError("not RC4 40-bit (version %s)" % (info.version,))
    return "$oldoffice$1*%s*%s*%s" % (info.salt.hex(),
                                      info.encrypted_verifier.hex(),
                                      info.encrypted_verifier_hash.hex())


def verify_password(password, filepath):
    """Check a candidate password against a file (no GPU needed)."""
    with open(filepath, "rb") as fh:
        cfb = CompoundFile(fh.read())
    stream = cfb.stream("Workbook") if cfb.has("Workbook") else cfb.stream("Book")
    from .biff import find_filepass
    info = find_filepass(stream)
    h0 = hashlib.md5(password.encode("utf-16-le")).digest()[:5]
    k5 = hashlib.md5((h0 + info.salt) * 16).digest()[:5]
    key = hashlib.md5(k5 + b"\x00\x00\x00\x00").digest()
    ks = rc4_stream(key, 32)
    verifier = bytes(a ^ b for a, b in zip(info.encrypted_verifier, ks[:16]))
    check = bytes(a ^ b for a, b in zip(info.encrypted_verifier_hash, ks[16:]))
    return hashlib.md5(verifier).digest() == check
