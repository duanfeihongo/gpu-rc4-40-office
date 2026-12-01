# Excel 97-2003 RC4 40 位加密：格式分析与解密实现

本文记录这个项目的技术依据，包括**官方文档没写清楚、实际踩到的坑**。
如果你只想用工具，看 [README](../README.md) 就够了。

---

## 1. 容器结构

`.xls` 是 OLE 复合文档（Compound File Binary）。用 `excelrc4/cfb.py` 解析后，关键流是：

| 流名 | 内容 |
|---|---|
| `Workbook` | 真正的表格数据（BIFF8 记录序列） |
| `ETExtData` | WPS 私有扩展（不影响数据） |
| `\x05SummaryInformation` | 文档属性 |

`Workbook` 流是一串 **BIFF 记录**，每条记录 = 4 字节头（id + 长度）+ 数据。

---

## 2. FILEPASS：加密的入口

加密文件的 `Workbook` 流开头一定是：

```
BOF (0x0809)
FILEPASS (0x002F, 长度 54)
... 其余记录 ...
```

FILEPASS 的 54 字节布局：

| 偏移 | 长度 | 含义 |
|---|---|---|
| 0 | 2 | 加密类型，`0x0001` = RC4 |
| 2 | 2 | 主版本，`1` |
| 4 | 2 | 次版本，`1` |
| 6 | 16 | 盐（salt） |
| 22 | 16 | 加密后的校验块（verifier） |
| 38 | 16 | 加密后的校验哈希（verifier hash） |

版本号 `4.x` 表示 RC4 CryptoAPI 或 AES，**不属于**本文讨论的范围（也穷举不了）。

---

## 3. 密码 → 密钥的派生链

```
h0  = MD5(UTF-16LE(password))[:5]              # 5 字节，只与密码有关
k5  = MD5((h0 + salt) × 16)[:5]                # 5 字节，把 21 字节重复 16 次=336 字节再取 MD5
key = MD5(k5 + 00 00 00 00)[:16]               # 16 字节，RC4 密钥（块 0）
```

注意第 2 步不是"迭代 16 次"，而是**把 21 字节拼接体重复 16 次后一次性做 MD5**。
这是最容易写错的地方，写成迭代会得到完全不同的结果。

与现有工具的对应关系（可交叉验证）：

- hashcat `-m 9700` 的 `$oldoffice$1` 就是这个链条，哈希格式为
  `$oldoffice$1*<salt>*<encVerifier>*<encVerifierHash>`
- John the Ripper 的 `oldoffice_fmt_plug.c` 里有同样的实现
  （`memset(&mitm_key[5], 0, 11)` 就是截断成 40 位那一步）

本项目的 `crack.py` 会顺带打印出 hashcat 格式的哈希，方便用其它工具复核。

---

## 4. 校验块怎么验证

用 `key` 生成 **32 字节**的 RC4 密钥流（一条连续的流，不是两条）：

```
ks      = RC4(key) 前 32 字节
verifier = encVerifier     XOR ks[0..15]
check    = encVerifierHash XOR ks[16..31]
通过条件：MD5(verifier) == check
```

命中概率误判为 2⁻¹²⁸，可以认为**命中即唯一解**。

---

## 5. 数据加密：1024 字节分块（核心）

这是整个项目最关键、也最容易踩坑的地方。

**不是**一条贯穿全文件的 RC4 流，而是：

```
把 Workbook 流按 1024 字节切块，每块一把独立的 RC4 密钥：

    block_key[n] = MD5(k5 + n 的小端 4 字节)[:16]

块内密钥流从位置 0 重新开始，位置 = 绝对偏移 % 1024
```

块 0 的密钥就是 `MD5(k5 + 00 00 00 00)`，和校验块用的密钥**完全相同**——
所以很多错误的实现"看起来能解开头 1024 字节"，一过 1024 就全乱。这正是我们最初卡住的地方。

### 记录头也消耗密钥流

记录头（4 字节）**不加密**，但**照样让密钥流前进 4 字节**。
所以密钥流位置 = 该字节在流中的绝对偏移（对 1024 取模），而不是"已解密的字节数"。

---

## 6. 哪些内容是明文

有三种例外，处理时不能异或：

| 位置 | 说明 |
|---|---|
| `FILEPASS` 之后的前几条记录 | 实测为 `InterfaceHdr / MMS / InterfaceEnd / WriteAccess`，WPS 写入时留了明文 |
| `BOF`(0x0809) 的整条数据 | 例如 `00061000bb0dcd07c180010006060000`，能直接看到 `dt=0x0010` |
| `BOUNDSHEET`(0x0085) 的前 4 字节 | 工作表位置指针，明文存着 BOF 的偏移 |

这三处是**实测**结果：判断依据是这些字段在原始密文里就是合法的结构值
（比如 `BOUNDSHEET` 的位置指针恰好等于后面 BOF 记录的偏移）。

`decrypt.py` 用打分法自动探测第一项的边界：对每个候选位置试解，看哪一版解密结果里
`InterfaceHdr=1200`、`Codepage=1200`、`Protect∈{0,1}`、末尾恰好收在 EOF 上。

---

## 7. 完整解密算法

```python
blocks = [rc4(MD5(k5 + le32(n)), 1024) for n in range(ceil(len/1024) + 1)]

for rec in records:                      # 记录头永远不加密
    body = rec.offset + 4
    if body < plain_until:               # 明文段
        continue
    if rec.rid == BOF:                   # 明文
        continue
    start = body + 4 if rec.rid == BOUNDSHEET else body
    for p in range(start, body + rec.length):
        out[p] = raw[p] XOR blocks[p >> 10][p & 1023]
```

`p >> 10` = 块号，`p & 1023` = 块内位置。一行就够，但前提是知道这个规则。

---

## 8. 去掉密码：重建文件

解密后还要把文件变成"本来就没有密码"的样子：

1. 从记录链中**删掉 FILEPASS**（54 + 4 = 58 字节）
2. 流长度变了，但通常**仍在原扇区链的容量内**（35107 → 35049，都是 69 个 512 字节扇区）
3. 于是可以**原位重写**：把新数据填回原来的扇区链，剩余补零
4. 最后改目录项里 `Workbook` 的 size 字段（偏移 0x78）

这样 FAT 表、目录树、其它流全部不动，兼容性最好。
`unlock.py --verify` 会把结果重新加密回去，与原件逐字节比对，用来证明没有丢数据。

---

## 9. 性能优化的关键：bank 冲突

第一版内核把 RC4 的 S 盒放在 `__private` 数组里，只有 2 MH/s。
改到 `__local` 后 10.5 MH/s，但仍然慢——原因是：

```
线程 t 的 S 盒起点 = t × 256 字节
局部内存的 bank = (地址 / 4) % 32
t × 256 / 4 = t × 64，而 64 % 32 = 0
→ 同一 warp 内 32 个线程全部落在同一个 bank，32 路冲突
```

把步长从 256 改成 **260**（+4 字节填充）后，`260/4 = 65`，`65 % 32 = 1`，
相邻线程错开一个 bank，冲突消失：

```
2 MH/s → 10.5 MH/s → 84 MH/s（填充修复后）
```

在 GTX 1050 Ti 上，不同工作组大小的实测：

| 工作组 | 速度 |
|---|---|
| 8 | 42.5 MH/s |
| 16 | 68.8 MH/s |
| **32** | **91 MH/s** |
| 64 | 83.9 MH/s |
| 128 | 72.8 MH/s |

32 是 NVIDIA 的 warp 宽度，也是这块卡的最优值。不同架构不一样，所以提供了 `--tune` 自动测。

---

## 10. 为什么不用 hashcat 直接跑

hashcat `-m 9700` 的输入是**密码候选**，它内部会做 `密码 → h0 → k5 → key` 整条链。
但我们要的是**穷举 k5 本身**（40 位），这一步 hashcat 没有对应模式——
它的掩码是对密码字符集做笛卡尔积，无法表达"直接遍历中间哈希"。

所以只能自己写内核。好在格式简单，一个 OpenCL kernel 就够，实测速度和 hashcat 同量级。

---

## 11. 参考

- MS-OFFCRYPTO 2.3.6 —— RC4 加密与密钥派生
- MS-XLS 2.2.10 —— BIFF8 记录加密
- [`crackxls2003/decrypt.c`](https://github.com/GavinSmith0123/crackxls2003) —— 1024 分块与 `block_number` 的直接来源
- [`hashcat` module_09700.c](https://github.com/hashcat/hashcat/blob/master/src/modules/module_09700.c) —— `$oldoffice$1` 哈希解析
- [John `oldoffice_fmt_plug.c`](https://github.com/openwall/john/blob/bleeding-jumbo/src/oldoffice_fmt_plug.c) —— 独立实现对照
