# gpu-rc4-40-office

**Recover the "open password" of Excel 97-2003 (`.xls`) workbooks by enumerating the
40-bit RC4 key — no password guessing.**

![CI](https://github.com/duanfeihongo/gpu-rc4-40-office/actions/workflows/ci.yml/badge.svg)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg)]()
[![GPU](https://img.shields.io/badge/GPU-OpenCL%201.2%2B-orange.svg)]()
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)]()

[中文](README.md) · [Format notes](docs/format.md)

---

## Why

Excel 97-2003 encrypts with **RC4 and a 40-bit key**. That key space is only
**2^40 ≈ 1.1 trillion** — a single consumer GPU walks through it in a few hours.

Because the search targets the *key* rather than the *password*, success does not
depend on how strong the password is: every password collapses into the same
40-bit bucket, so enumerating the bucket covers all of them.

| | Dictionary / mask attacks (hashcat, …) | This project |
|---|---|---|
| Depends on password being common | yes | **no** |
| Guaranteed to succeed | no | **yes, if you let it finish** |
| Runtime | luck | **fixed and predictable** |
| Output | password text | decryption key |

> ⚠️ The output is the **key**, not the password. The password is one-way hashed
> and cannot be recovered from it — but you do not need it to open the file.

---

## How it works

```
password ──MD5──► h0(5B) ──salt mixing ×16──► k5(5B) ──MD5──► RC4 key(16B) ──► decrypt
                     │                        │
                     │                        └── we enumerate this (2^40)
                     └── one-way, cannot be reversed
```

The workbook stream is encrypted in **1024-byte blocks**, each with its own key
`MD5(k5 ‖ block_number)`. Record headers are not encrypted but still advance the
keystream, and a few structural fields are stored in the clear.
Full details in [docs/format.md](docs/format.md).

---

## Performance

| GPU | Speed | Full 2^40 |
|---|---|---|
| **GTX 1050 Ti** | **91 MH/s** (measured) | **3h 20m** |
| GTX 1060 6G | ~150 MH/s (est.) | ~2h |
| GTX 1660 | ~170 MH/s (est.) | ~1h 45m |
| RTX 2060 | ~240 MH/s (est.) | ~1h 15m |
| RTX 3060 | ~450 MH/s (est.) | ~40m |
| RTX 4060 | ~420 MH/s (est.) | ~45m |
| RTX 5060 | ~550 MH/s (est.) | ~35m |

Only the 1050 Ti figure is measured; the rest are extrapolated from SM counts.
Measure your own card:

```bash
python bench.py          # benchmark table
python bench.py --md     # markdown table, ready to paste
```

On average you only need half the space — keys are uniformly distributed.

---

## Quick start

Requirements: **Python 3.8+**, a GPU driver (NVIDIA / AMD / Intel), **no pip packages**.
Windows ships `OpenCL.dll`; on Linux install `ocl-icd-libopencl1`.

```bash
# 1. inspect the file and list GPUs
python crack.py "secret.xls" --list-devices

# 2. recover the key (Ctrl+C is safe, progress is checkpointed)
python crack.py "secret.xls"
#   FOUND  k5 = 1a2b3c4d5e   index = 405076986650 (36.85%)

# 3. write a password-free copy, verifying byte-for-byte
python unlock.py "secret.xls" --key 1a2b3c4d5e -o "secret_unlocked.xls" --verify
#   byte-for-byte identical: YES
```

---

## CLI

### `crack.py`

| Flag | Meaning |
|---|---|
| `--list-devices` | list OpenCL GPUs and exit |
| `--bench` | benchmark only |
| `--tune` | auto-tune the work-group size first |
| `--devices 0,1` | use specific GPUs |
| `--start` / `--end` | restrict the key range (accepts `0x`) |
| `--chunk N` | candidates per kernel launch (default 2^26) |
| `--workgroup N` | override the work-group size |
| `--checkpoint PATH` | resume file |
| `--found PATH` | where to write the key |

### `unlock.py`

| Flag | Meaning |
|---|---|
| `--key HEX` | 40-bit key as 5 hex bytes |
| `--password TEXT` | alternative: a known password |
| `-o FILE` | output path |
| `--verify` | re-encrypt and compare with the original |
| `--verbose` | show plaintext-prefix detection |

### `bench.py`

`--md` (markdown table), `--json`, `--seconds N`.

---

## Performance history

```
naive kernel (S-box in private memory)        2 MH/s
S-box moved to local memory                  10.5 MH/s
32-way bank conflict removed (stride 260)      91 MH/s
```

The last step matters most: thread `t`'s S-box starts at `t × 256` bytes, giving bank
index `t × 64 % 32 = 0` — every thread in a warp hits the same bank. Padding the stride
to 260 (`65 % 32 = 1`) removes the conflict and is worth **8.7×**.

---

## FAQ

**Why a key and not the password?**
The password is MD5-hashed before use. That step cannot be inverted, and it is not
needed: the key alone decrypts the file.

**Does finishing 2^40 guarantee success?**
Yes, provided the file really uses RC4 40-bit (FILEPASS version 1.1). Files saved by
modern Office as `.xls` use RC4 CryptoAPI or AES (version 4.x) and are rejected up front.

**Can it damage my file?**
No. `crack.py` only reads; `unlock.py` writes a new file. `--verify` proves the output
is byte-identical to the original apart from the removed encryption record.

**`.xlsx` support?**
No — AES-128/256 means a 2^128 space, which cannot be enumerated. Only `.xls`.

---

## Disclaimer

Use it on data you own or are authorised to access (forgotten passwords, forensic
examination, security audits). You are responsible for complying with your local laws.

## License

[MIT](LICENSE) — see [CHANGELOG.md](CHANGELOG.md) for release notes.

## Credits

- [`crackxls2003`](https://github.com/GavinSmith0123/crackxls2003) — reference for the 1024-byte block key scheme
- [`hashcat`](https://hashcat.net/) — `$oldoffice$1` hash format
- [John the Ripper](https://www.openwall.com/john/) — independent oldoffice implementation used for cross-checking
