# -*- coding: utf-8 -*-
"""OpenCL kernel source for the 40-bit key search.

Each work-item tries one candidate key ``k5`` (5 bytes, enumerated 0 .. 2^40-1):

    rc4_key = MD5(k5 || 00 00 00 00)          -> 16 bytes
    keystream = RC4(rc4_key), 32 bytes, one continuous stream
    verifier = encv XOR keystream[0..15]
    check    = ench XOR keystream[16..31]
    hit when MD5(verifier) == check

The RC4 S-box lives in local memory. ``STRIDE`` is 256 + 4 bytes of padding:
without it every thread would touch the same local-memory bank and the kernel
runs ~7x slower (measured on a GTX 1050 Ti: 10.5 -> 84 MH/s).
"""

STRIDE = 260

KERNEL_SOURCE = r"""
#define STRIDE %d

__constant uint MD5K[64] = {
  0xd76aa478,0xe8c7b756,0x242070db,0xc1bdceee,0xf57c0faf,0x4787c62a,0xa8304613,0xfd469501,
  0x698098d8,0x8b44f7af,0xffff5bb1,0x895cd7be,0x6b901122,0xfd987193,0xa679438e,0x49b40821,
  0xf61e2562,0xc040b340,0x265e5a51,0xe9b6c7aa,0xd62f105d,0x02441453,0xd8a1e681,0xe7d3fbc8,
  0x21e1cde6,0xc33707d6,0xf4d50d87,0x455a14ed,0xa9e3e905,0xfcefa3f8,0x676f02d9,0x8d2a4c8a,
  0xfffa3942,0x8771f681,0x6d9d6122,0xfde5380c,0xa4beea44,0x4bdecfa9,0xf6bb4b60,0xbebfbc70,
  0x289b7ec6,0xeaa127fa,0xd4ef3085,0x04881d05,0xd9d4d039,0xe6db99e5,0x1fa27cf8,0xc4ac5665,
  0xf4292244,0x432aff97,0xab9423a7,0xfc93a039,0x655b59c3,0x8f0ccc92,0xffeff47d,0x85845dd1,
  0x6fa87e4f,0xfe2ce6e0,0xa3014314,0x4e0811a1,0xf7537e82,0xbd3af235,0x2ad7d2bb,0xeb86d391
};

__constant uchar MD5S[64] = {
  7,12,17,22,7,12,17,22,7,12,17,22,7,12,17,22,
  5,9,14,20,5,9,14,20,5,9,14,20,5,9,14,20,
  4,11,16,23,4,11,16,23,4,11,16,23,4,11,16,23,
  6,10,15,21,6,10,15,21,6,10,15,21,6,10,15,21
};

__constant uint MD5IV[4] = { 0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476 };

inline uint rotl(uint x, uint n) { return (x << n) | (x >> (32 - n)); }

inline void md5_block(const uchar *block, uint *st)
{
  uint w[16];
  #pragma unroll
  for (int i = 0; i < 16; i++)
    w[i] = (uint)block[i*4] | ((uint)block[i*4+1] << 8) |
           ((uint)block[i*4+2] << 16) | ((uint)block[i*4+3] << 24);

  uint a = st[0], b = st[1], c = st[2], d = st[3];
  #pragma unroll
  for (int i = 0; i < 64; i++)
  {
    uint f, g;
    if (i < 16)      { f = (b & c) | (~b & d); g = i; }
    else if (i < 32) { f = (d & b) | (~d & c); g = (5*i + 1) & 15; }
    else if (i < 48) { f = b ^ c ^ d;          g = (3*i + 5) & 15; }
    else             { f = c ^ (b | ~d);       g = (7*i) & 15; }
    uint tmp = d;
    d = c; c = b;
    b = b + rotl(a + f + MD5K[i] + w[g], MD5S[i]);
    a = tmp;
  }
  st[0] += a; st[1] += b; st[2] += c; st[3] += d;
}

inline void md5_digest(const uchar *msg, int len, uchar *out)
{
  uint st[4] = { MD5IV[0], MD5IV[1], MD5IV[2], MD5IV[3] };
  uchar blk[64];
  for (int i = 0; i < 64; i++) blk[i] = 0;
  for (int i = 0; i < len; i++) blk[i] = msg[i];
  blk[len] = 0x80;
  uint bits = (uint)len * 8;
  blk[56] = bits & 0xff; blk[57] = (bits >> 8) & 0xff;
  blk[58] = (bits >> 16) & 0xff; blk[59] = (bits >> 24) & 0xff;
  md5_block(blk, st);
  #pragma unroll
  for (int i = 0; i < 4; i++) {
    out[i*4]   = (uchar)(st[i]);
    out[i*4+1] = (uchar)(st[i] >> 8);
    out[i*4+2] = (uchar)(st[i] >> 16);
    out[i*4+3] = (uchar)(st[i] >> 24);
  }
}

__kernel void crack(__global const uchar *encv,
                    __global const uchar *ench,
                    const ulong base,
                    const ulong limit,
                    __global uint *found,
                    __local uchar *sbuf)
{
  ulong idx = base + (ulong)get_global_id(0);
  if (idx >= limit) return;

  uchar h5[5];
  h5[0] = (uchar)(idx);
  h5[1] = (uchar)(idx >> 8);
  h5[2] = (uchar)(idx >> 16);
  h5[3] = (uchar)(idx >> 24);
  h5[4] = (uchar)(idx >> 32);

  // rc4 key = MD5(h5 || 00000000)
  uchar msg[9];
  #pragma unroll
  for (int i = 0; i < 5; i++) msg[i] = h5[i];
  #pragma unroll
  for (int i = 5; i < 9; i++) msg[i] = 0;
  uchar key[16];
  md5_digest(msg, 9, key);

  // RC4: one keystream, 32 bytes
  uchar *S = sbuf + (uint)get_local_id(0) * STRIDE;
  #pragma unroll
  for (int i = 0; i < 256; i++) S[i] = (uchar)i;

  int j = 0;
  #pragma unroll 8
  for (int i = 0; i < 256; i++)
  {
    uchar si = S[i];
    j = (j + si + key[i & 15]) & 255;
    S[i] = S[j];
    S[j] = si;
  }

  uchar ks[32];
  int i2 = 0; j = 0;
  for (int k = 0; k < 32; k++)
  {
    i2 = (i2 + 1) & 255;
    uchar si = S[i2];
    j = (j + si) & 255;
    S[i2] = S[j];
    S[j] = si;
    ks[k] = S[(S[i2] + S[j]) & 255];
  }

  uchar v[16], h[16];
  #pragma unroll
  for (int k = 0; k < 16; k++) v[k] = encv[k] ^ ks[k];
  #pragma unroll
  for (int k = 0; k < 16; k++) h[k] = ench[k] ^ ks[16 + k];

  uchar chk[16];
  md5_digest(v, 16, chk);

  uint ok = 1;
  #pragma unroll
  for (int k = 0; k < 16; k++) ok &= (chk[k] == h[k]);

  if (ok)
  {
    found[0] = 1;
    for (int k = 0; k < 5; k++) found[1 + k] = h5[k];
    found[6] = (uint)(idx & 0xffffffffu);
    found[7] = (uint)(idx >> 32);
  }
}
""" % STRIDE
