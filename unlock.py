#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Write a password-free copy of an Excel 97-2003 workbook from a recovered key.

    python unlock.py secret.xls --key 1a2b3c4d5e
    python unlock.py secret.xls --key 1a2b3c4d5e -o clean.xls --verify

The original file is never modified. ``--verify`` re-encrypts the result and
compares it with the source byte for byte, which proves nothing was lost.
"""

import argparse
import os
import sys

from excelrc4.decrypt import make_hash_from_file, rebuild, verify_password


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Remove the open password from an Excel 97-2003 workbook.")
    ap.add_argument("file", help="encrypted .xls file")
    ap.add_argument("--key", required=False, help="40-bit key as 5 hex bytes, e.g. 1a2b3c4d5e")
    ap.add_argument("--password", required=False, help="alternatively: the password (if you know it)")
    ap.add_argument("-o", "--output", default=None, help="output file (default <name>_unlocked.xls)")
    ap.add_argument("--verify", action="store_true", help="re-encrypt and compare with the original")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(argv)

    if not args.key and not args.password:
        ap.error("provide --key or --password")

    if not args.key:
        if not verify_password(args.password, args.file):
            print("That password does not open this file.")
            return 2
        print("Password verified.")
        # derive k5 from the password
        import hashlib
        from excelrc4.biff import find_filepass, workbook_stream
        info = find_filepass(workbook_stream(args.file))
        h0 = hashlib.md5(args.password.encode("utf-16-le")).digest()[:5]
        args.key = hashlib.md5((h0 + info.salt) * 16).digest()[:5].hex()

    key = args.key.strip().lower()
    if key.startswith("$oldoffice$"):
        key = key.rsplit("*", 3)[0]
    try:
        k5 = bytes.fromhex(key)
    except ValueError:
        ap.error("key must be 10 hex characters")
    if len(k5) != 5:
        ap.error("key must be 5 bytes (10 hex characters)")

    out = args.output or (os.path.splitext(args.file)[0] + "_unlocked.xls")
    print("Source : %s" % args.file)
    print("Key    : %s" % k5.hex())
    print("Output : %s" % out)

    try:
        result = rebuild(args.file, out, k5, verbose=args.verbose)
    except Exception as exc:
        print("Failed: %s" % exc)
        return 1

    print("Workbook stream: %d -> %d bytes (FILEPASS removed)" %
          (result["original_size"], result["new_size"]))
    print("File written: %d bytes" % result["file_size"])

    if args.verify:
        print("Verifying (re-encrypt and compare with the original)...")
        ok = verify_roundtrip(args.file, out, k5, result["info"])
        print("  byte-for-byte identical: %s" % ("YES" if ok else "NO"))
        if not ok:
            return 1
    return 0


def verify_roundtrip(original, unlocked, k5, info):
    """Re-encrypt ``unlocked`` and compare with ``original`` byte for byte."""
    from excelrc4.biff import BOF, BOUNDSHEET, FILEPASS, iter_records
    from excelrc4.cfb import CompoundFile
    from excelrc4.decrypt import derive_blocks

    with open(original, "rb") as fh:
        src_cfb = CompoundFile(fh.read())
    with open(unlocked, "rb") as fh:
        out_cfb = CompoundFile(fh.read())

    src = src_cfb.stream("Workbook")
    new = out_cfb.stream("Workbook")

    fp = next(r for r in iter_records(src) if r.rid == FILEPASS)
    fp_bytes = src[fp.offset:fp.offset + 4 + fp.length]
    if len(new) + len(fp_bytes) != len(src):
        return False

    restored = new[:fp.offset] + fp_bytes + new[fp.offset:]
    blocks = derive_blocks(k5, len(restored))
    out = bytearray(restored)
    for rec in iter_records(restored):
        body = rec.body_offset
        if body < info["plain_until"]:
            continue
        if rec.rid == BOF and info.get("plain_bof"):
            continue
        start = body + 4 if (rec.rid == BOUNDSHEET and info.get("plain_boundsheet")) else body
        for p in range(start, body + rec.length):
            out[p] = restored[p] ^ blocks[p >> 10][p & 1023]
    return bytes(out) == src


if __name__ == "__main__":
    sys.exit(main())
