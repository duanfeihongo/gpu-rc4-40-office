# gpu-rc4-40-office

**Excel 97-2003（`.xls`）"打开密码"恢复工具 —— 不猜密码，直接穷举 40 位密钥。**

![CI](https://github.com/duanfeihongo/gpu-rc4-40-office/actions/workflows/ci.yml/badge.svg)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg)]()
[![GPU](https://img.shields.io/badge/GPU-OpenCL%201.2%2B-orange.svg)]()
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)]()

[English](README.en.md) · [格式分析](docs/format.md)

---

## 目录

- [为什么需要它](#为什么需要它)
- [原理](#原理)
- [性能](#性能)
- [快速开始](#快速开始)
- [命令行参考](#命令行参考)
- [工作原理](#工作原理)
- [常见问题](#常见问题)
- [项目结构](#项目结构)
- [开发](#开发)
- [免责声明](#免责声明)

---

## 为什么需要它

Excel 97-2003 的"打开密码"用 **RC4 40 位**加密。这个强度在今天的显卡面前已经不够看了：
密钥空间只有 **2^40 ≈ 1.1 万亿**，一块普通游戏显卡三小时就能走完。

更关键的是：**这个搜索与密码复杂度无关**。密码无论多长多乱，最终都会被哈希压缩成
40 位中间值，穷举这 40 位就等于穷举了所有可能的密码。

| | 字典 / 掩码破解（hashcat 等） | 本项目 |
|---|---|---|
| 依赖密码是否常见 | 是 | **否** |
| 能否保证成功 | 不能，可能永远猜不到 | **能，跑完必出** |
| 耗时可控性 | 看运气 | **固定，可预估** |
| 产出 | 密码原文 | 解密密钥 |

> ⚠️ 输出的是**密钥**，不是密码文本——密码经过单向哈希，无法反推。详见 [FAQ](#为什么给我的是密钥而不是密码)。

**适用场景**：忘记密码的自有文件、取证中依法获取的电子数据、加密强度评估。

---

## 原理

```
密码 ──MD5──► h0(5字节) ──加盐×16轮──► k5(5字节) ──MD5──► RC4密钥(16字节) ──► 解密
                  │                      │
                  │                      └── 本项目穷举这里（2^40）
                  └── 单向，回不去
```

有意思的是，`k5` 与密码之间的那一步是**单向**的，所以拿到 `k5` 也推不出密码。
但反过来说，**解开文件并不需要密码**——有 `k5` 就够了。

细节（尤其是 WPS 和 Excel 写法不同的地方、1024 字节分块规则）见 **[docs/format.md](docs/format.md)**。

---

## 性能

穷举 2^40 的耗时 = `1.1e12 / 速度`。

| GPU | 速度 | 全空间耗时 |
|---|---|---|
| **GTX 1050 Ti** | **91 MH/s**（本机实测） | **3 小时 20 分** |
| GTX 1050 | ~75 MH/s（估算） | ~4 小时 |
| GTX 1060 6G | ~150 MH/s（估算） | ~2 小时 |
| GTX 1660 | ~170 MH/s（估算） | ~1 小时 45 分 |
| RTX 2060 | ~240 MH/s（估算） | ~1 小时 15 分 |
| RTX 3060 | ~450 MH/s（估算） | ~40 分钟 |
| RTX 4060 | ~420 MH/s（估算） | ~45 分钟 |
| RTX 5060 | ~550 MH/s（估算） | ~35 分钟 |

**只有 1050 Ti 是实测值**，其余按 SM 数量线性外推，仅供预估。请用 `bench.py` 测你自己的卡：

```bash
python bench.py            # 跑分并打印表格
python bench.py --md       # 输出 Markdown 表格，可直接贴进 README
```

一般是**跑不满全空间**的：密钥在空间中均匀分布，平均一半时间就命中。
（本项目实测的两个文件分别在第 80.9% 和 63.9% 处命中。）

---

## 快速开始

### 环境要求

- Python **3.8+**
- **不需要 pip 安装任何东西**（只用标准库）
- 显卡驱动（NVIDIA / AMD / Intel 均可，装了厂商驱动就带 OpenCL 运行时）

Windows 自带 `OpenCL.dll`；Linux 若报找不到，装 `ocl-icd-libopencl1`。

### 三步走

**1. 确认环境和文件**

```bash
python crack.py "机密.xls" --list-devices
```

```
File      : 机密.xls
Encryption: RC4 40-bit (v1.1)
Salt      : 00112233445566778899aabbccddeeff
hashcat   : $oldoffice$1*001122...*aabbcc...*ddeeff...

  [0] NVIDIA GeForce GTX 1050 Ti (NVIDIA Corporation, 6 CU, 16 KB local, 4.0 GB)
```

**2. 找密钥**

```bash
python crack.py "机密.xls"
```

```
  keyspace 0 .. 1099511627776  (100.00% of 2^40)
     3.42%   90.1 MH/s  elapsed 0m  eta 195m
     ...
FOUND  k5 = 1a2b3c4d5e
       index = 405076986650 (36.85% of the key space)
       time  = 3h20m on device 0
```

中途可以 `Ctrl+C`，进度存在 `机密.xls.ckpt.json`，重跑同一条命令会**自动续跑**。

**3. 生成无密码副本**

```bash
python unlock.py "机密.xls" --key 1a2b3c4d5e -o "机密_已解密.xls" --verify
```

```
Workbook stream: 35107 -> 35049 bytes (FILEPASS removed)
File written: 39424 bytes
Verifying (re-encrypt and compare with the original)...
  byte-for-byte identical: YES
```

`--verify` 会把结果**重新加密**后与原件逐字节比对，`YES` 就证明一个字节都没丢。
原文件全程只读。

---

## 命令行参考

### `crack.py`

| 参数 | 说明 |
|---|---|
| `--list-devices` | 列出所有 OpenCL GPU 后退出 |
| `--bench` | 测速后退出，不实际破解 |
| `--tune` | 先自动测试多个工作组大小，选最快的 |
| `--devices 0,1` | 只用指定显卡（多卡并行） |
| `--start` / `--end` | 只跑指定区间（支持 `0x` 前缀） |
| `--chunk N` | 每次提交的候选数，默认 2^26 |
| `--workgroup N` | 手动指定工作组大小 |
| `--checkpoint PATH` | 断点文件位置 |
| `--found PATH` | 命中结果保存位置 |

### `unlock.py`

| 参数 | 说明 |
|---|---|
| `--key HEX` | 40 位密钥（5 字节十六进制，如 `1a2b3c4d5e`） |
| `--password 明文` | 已知密码时的替代方式 |
| `-o FILE` | 输出文件，默认 `原名_unlocked.xls` |
| `--verify` | 逐字节校验（推荐） |
| `--verbose` | 打印明文段自动探测过程 |

### `bench.py`

| 参数 | 说明 |
|---|---|
| `--md` | 输出 Markdown 表格 |
| `--json` | 输出 JSON |
| `--seconds N` | 每张卡测试时长，默认 3 秒 |

### 多卡

```bash
python crack.py "机密.xls" --devices 0,1
```

任务自动按卡数均分 2^40，两张卡同时跑，时间减半。

---

## 工作原理

1. **解析 OLE 容器** —— `.xls` 是复合文档，数据在 `Workbook` 流里
2. **定位 FILEPASS** —— 里面存着 16 字节盐、加密校验块、校验哈希
3. **GPU 穷举 2^40** —— 每个候选 `k5` 算 `MD5(k5‖0000)` 得 RC4 密钥，解校验块比对
4. **命中即停** —— 128 位比对，误判概率 2⁻¹²⁸，命中即唯一解
5. **分块解密** —— 按 1024 字节分块规则还原 `Workbook`，去掉 FILEPASS，原地重建文件

### 性能是怎么提上来的

```
初版（S 盒放私有内存）                  2 MH/s
改用 local 内存                        10.5 MH/s
消除 32 路 bank 冲突（步长 256→260）    91 MH/s
```

第 3 步是关键：线程 t 的 S 盒起点为 `t×256` 字节，换算成 bank 索引 `t×64 % 32 = 0`，
整个 warp 的 32 个线程全挤在同一个 bank。把步长改成 260（`65 % 32 = 1`）后错开，
冲突消失，**一次性快 8.7 倍**。详见 [docs/format.md](docs/format.md)。

---

## 常见问题

**为什么给我的是密钥而不是密码？**

密码 → MD5 → 加盐混合 → `k5` → MD5 → RC4 密钥。本项目找到的是 `k5`。
再往前一步是 MD5 单向函数，**数学上不可逆**。解开文件只需要 `k5`，不需要密码文本。

**跑完 2^40 一定成功吗？**

只要文件确实是 RC4 40 位加密（`FILEPASS` 版本 1.1），**一定成功**。
跑完没结果说明加密方式不同——新版 Office 存的 `.xls` 会用 RC4 CryptoAPI 或 AES（版本 4.x），
工具会直接提示不支持。

**为什么不能像某些"Excel 密码破解器"那样秒解？**

那些处理的是**修改密码（写保护）**——只是个标记，删掉就行。
"打开密码"是把内容真的加密了，没有密钥就是打不开。

**会损坏原文件吗？**

不会。`crack.py` 只读，`unlock.py` 写新文件。`--verify` 可证明输出与原件逐字节等价。

**支持 `.xlsx` 吗？**

不支持。`.xlsx` 用 AES-128/256，2^128 空间无法穷举，只能猜密码。

**能只跑一部分吗？**

可以，`--start` / `--end` 指定区间。比如分给两台机器各跑一半。

---

## 项目结构

```
gpu-rc4-40-office/
├── crack.py            命令行：找密钥
├── unlock.py           命令行：生成无密码副本
├── bench.py            命令行：GPU 跑分
├── excelrc4/           核心库（零第三方依赖）
│   ├── cfb.py          OLE 复合文档解析
│   ├── biff.py         BIFF8 记录 / FILEPASS
│   ├── opencl.py       OpenCL 绑定（ctypes，跨平台）
│   ├── kernel.py       GPU 内核源码
│   ├── keyspace.py     多卡调度 / 调优 / 断点续跑
│   └── decrypt.py      分块解密 / 文件重建
├── docs/format.md      格式分析与踩坑记录
├── tests/test_core.py  单元测试（无需 GPU）
├── CHANGELOG.md        更新记录
└── .github/workflows/  CI
```

---

## 开发

```bash
python -m unittest discover -s tests             # 单元测试，不需要显卡
python crack.py 任意加密文件.xls --bench --tune   # 测本机最优工作组
```

单测覆盖：RC4 标准测试向量、分块密钥派生、BIFF 记录解析、FILEPASS 解析、文件头剥离。

---

## 免责声明

本工具用于**恢复自己或已获授权数据的访问权限**，例如：忘记密码的自有文件、
取证工作中依法提取的电子数据、加密强度评估。

请勿用于未经授权的他人数据。使用者需自行承担合规责任。

---

## 许可

[MIT](LICENSE) · 更新记录见 [CHANGELOG.md](CHANGELOG.md)

## 致谢

- [`crackxls2003`](https://github.com/GavinSmith0123/crackxls2003) —— 1024 字节分块密钥规则的权威参考
- [`hashcat`](https://hashcat.net/) —— `$oldoffice$1` 哈希格式与密码侧实现
- [John the Ripper](https://www.openwall.com/john/) —— oldoffice 格式的独立实现（用于交叉验证）
