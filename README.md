# excel97-rc4-cracker

破解 Excel 97-2003（`.xls`）"打开密码"的工具 —— **不猜密码，直接穷举 40 位密钥**。

> **English**: A GPU brute-forcer for the 40-bit RC4 key used by Excel 97-2003
> workbooks. Instead of guessing passwords it enumerates the whole 2^40 key space,
> so success does **not** depend on how complex the password is. Includes a
> decryptor that produces a password-free copy of the file.

---

## 这是什么

Excel 97-2003 的"打开密码"用的是 **RC4 40 位加密**。密码经过一串哈希变成 40 位的中间密钥，再用它加密整张表。

关键点：**40 位只有 2^40 ≈ 1.1 万亿种可能**。这个空间用一块普通显卡几小时就能穷举完，而且**不需要知道密码是什么**——因为密码最终都会被归约到这 40 位。

所以：

| | 传统字典/掩码破解 | 本项目 |
|---|---|---|
| 依赖密码复杂度 | 是（猜不到就没戏） | **否** |
| 能否保证破解 | 不能 | **能（跑完必出）** |
| 耗时 | 看运气，可能永远失败 | **固定，可预估** |
| 产出 | 密码原文 | 解密密钥（可解文件，但不是密码文字） |

> ⚠️ 输出的是**密钥**，不是密码文本。密码经过单向哈希，无法反推——对此有疑问请看 [FAQ](#faq)。

---

## 实测性能

| GPU | 算力核心 | 速度 | 穷举 2^40 用时 |
|---|---|---|---|
| **GTX 1050 Ti** | 768 | **91 MH/s**（本机实测） | **3 小时 20 分** |
| GTX 1050 | 640 | ~75 MH/s（估算） | ~4 小时 |
| GTX 1060 6G | 1280 | ~150 MH/s（估算） | ~2 小时 |
| GTX 1660 | 1408 | ~170 MH/s（估算） | ~1 小时 45 分 |
| RTX 2060 | 1920 | ~240 MH/s（估算） | ~1 小时 15 分 |
| RTX 3060 | 3584 | ~450 MH/s（估算） | ~40 分钟 |
| RTX 4060 | 3072 | ~420 MH/s（估算） | ~45 分钟 |
| RTX 5060 | 3840 | ~550 MH/s（估算） | ~35 分钟 |

只有 1050 Ti 是实测值，其余按 SM 数量线性外推。**实际请用 `--bench` 测你自己的卡**：

```bash
python crack.py 任意加密文件.xls --bench
python crack.py 任意加密文件.xls --bench --tune     # 顺便找出最优工作组大小
```

---

## 快速开始

### 1. 环境要求

- Python **3.8+**（只用标准库，**不需要 pip 安装任何东西**）
- 显卡驱动（NVIDIA / AMD / Intel 都行，只要装了厂商驱动就自带 OpenCL 运行时）

验证环境：

```bash
python crack.py 文件.xls --list-devices
```

正常会输出类似：

```
[0] NVIDIA GeForce GTX 1050 Ti (NVIDIA Corporation, 6 CU, 16 KB local, 4.0 GB)
```

> Windows 自带 `OpenCL.dll`；Linux 若报找不到 OpenCL，装 `ocl-icd-libopencl1`；
> macOS 用系统自带框架（但新版 macOS 已弃用 OpenCL，可能不可用）。

### 2. 破解密钥

```bash
python crack.py "机密.xls"
```

输出：

```
File      : 机密.xls
Encryption: RC4 40-bit (v1.1)
Salt      : 00112233445566778899aabbccddeeff
hashcat   : $oldoffice$1*001122...*aabbcc...*ddeeff...

  [0] NVIDIA GeForce GTX 1050 Ti (NVIDIA Corporation, 6 CU, 16 KB local, 4.0 GB)
  device 0: workgroup=32  local=8320 bytes
  keyspace 0 .. 1099511627776  (100.00% of 2^40)
     3.42%   90.1 MH/s  elapsed 0m  eta 195m
```

跑完（或中途命中）会输出：

```
FOUND  k5 = 1a2b3c4d5e
       index = 405076986650 (36.85% of the key space)
       time  = 3h20m on device 0
```

**中途可以随时中断**（Ctrl+C），进度存在 `机密.xls.ckpt.json`，下次运行同一条命令会**自动续跑**。

### 3. 生成无密码副本

```bash
python unlock.py "机密.xls" --key 1a2b3c4d5e -o "机密_已解密.xls" --verify
```

```
Workbook stream: 35107 -> 35049 bytes (FILEPASS removed)
File written: 39424 bytes
Verifying (re-encrypt and compare with the original)...
  byte-for-byte identical: YES
```

`--verify` 会把结果重新加密后与原件逐字节比对，**YES 就说明一个字节都没丢**。原文件不会被修改。

---

## 常用参数

### crack.py

```
--list-devices        列出所有 GPU 后退出
--bench               测速后退出（不实际破解）
--tune                先自动测试多个工作组大小，选最快的
--devices 0,1         只用指定显卡（多卡并行）
--start / --end       只跑指定区间（十六进制或十进制，如 --end 0x4000000000）
--chunk 67108864      每次提交的候选数，默认 2^26
--workgroup 32        手动指定工作组大小
--checkpoint 路径      断点文件位置
--found 路径           命中结果保存位置
```

### unlock.py

```
--key 1a2b3c4d5e      40 位密钥（5 字节十六进制）
--password 明文        如果你知道密码，也可以直接用它
-o 输出文件            默认 原名_unlocked.xls
--verify              逐字节校验（推荐）
--verbose             打印明文段自动探测过程
```

---

## 多显卡并行

```bash
python crack.py "机密.xls" --devices 0,1
```

任务会自动按卡数把 2^40 均分，两张卡同时跑，时间减半。

---

## 它是怎么工作的

1. **解析 OLE 容器**：`.xls` 是复合文档，真正的数据在 `Workbook` 流里
2. **定位 FILEPASS 记录**：里面存着盐（16 字节）、加密校验块和校验哈希
3. **穷举 2^40**：对每个候选 `k5`，算 `RC4 key = MD5(k5 || 00000000)`，解密校验块，用 MD5 比对
4. **命中即停**：校验块是 128 位比对，误判概率 2⁻¹²⁸，命中即唯一解
5. **解密**：用密钥按 [1024 字节分块规则](docs/format.md) 解出 `Workbook`，去掉 FILEPASS，重建文件

细节（尤其是 WPS 的非标准写法和踩过的坑）都在 **[docs/format.md](docs/format.md)**。

---

## FAQ

**Q：为什么给我的是密钥，不是密码？**

密码 → MD5 → 加盐混合 16 轮 → `k5` → MD5 → RC4 密钥。我们找到的是 `k5`。往前一步是 MD5 单向函数，**数学上不可逆**。所以哪怕穷举出 `k5`，也推不出密码文字。好消息是：解开文件不需要密码，有 `k5` 就够了。

**Q：跑完 2^40 一定成功吗？**

只要文件确实是 RC4 40 位加密（`FILEPASS` 版本 1.1），**一定成功**。如果跑完没结果，说明加密方式不是这种（比如新版 Office 存的 `.xls` 会用 RC4 CryptoAPI 或 AES，版本号是 4.x），工具会直接提示。

**Q：为什么不能像某些"Excel 密码破解器"那样秒解？**

那些工具处理的是**"修改密码"（写保护）**——那种密码只是个标记，删掉即可，确实秒解。而"打开密码"是把内容真的加密了，没有密钥就是打不开，只能暴力搜索。

**Q：速度还能再快吗？**

内核已经做过关键优化（消除共享内存 bank 冲突，提速 7 倍）。理论上还有 20–30% 空间（比如用只读缓存存 S 盒、多候选向量化），但收益有限。

**Q：会损坏原文件吗？**

不会。`crack.py` 只读；`unlock.py` 写新文件。`--verify` 可证明输出与原件逐字节等价。

**Q：支持 `.xlsx` 吗？**

不支持。`.xlsx` 用 AES-128/256（Office 2007+），2^128 空间无法穷举，只能猜密码。本项目只针对老的 `.xls`。

---

## 目录结构

```
excelrc4/          核心库
  cfb.py           OLE 复合文档解析
  biff.py          BIFF8 记录解析、FILEPASS
  opencl.py        OpenCL 绑定（ctypes，零依赖）
  kernel.py        GPU 内核源码
  keyspace.py      多卡调度、调优、断点续跑
  decrypt.py       分块解密、文件重建
crack.py           命令行：找密钥
unlock.py          命令行：生成无密码副本
docs/format.md     格式分析与踩坑记录
```

---

## 法律与道德

本工具用于**恢复自己或已获授权数据的访问权限**，例如：

- 忘记密码的自有文件
- 取证工作中依法获取的电子数据
- 安全审计与加密强度评估

请勿用于未经授权的他人数据。使用者需自行承担合规责任。

---

## 许可

MIT License，详见 [LICENSE](LICENSE)。

## 致谢

- [`crackxls2003`](https://github.com/GavinSmith0123/crackxls2003) —— 分块密钥规则的权威参考实现
- [`hashcat`](https://hashcat.net/) —— `$oldoffice$1` 哈希格式与密码侧实现
- [`john`](https://www.openwall.com/john/) —— oldoffice 格式的独立验证
