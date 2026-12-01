# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-01

首个可用版本。

### 新增

- **`crack.py`** —— GPU 穷举 2^40 密钥空间
  - ctypes 直连系统 OpenCL 运行时，零第三方依赖，Windows / Linux / macOS 通用
  - 自动枚举所有平台与 GPU 设备
  - 多卡并行：按设备均分区间
  - 断点续跑：进度写入 JSON，中断后原地继续
  - `--tune` 自动探测最优工作组大小
- **`unlock.py`** —— 用密钥生成无密码副本
  - 1024 字节分块解密，自动探测明文段边界
  - 去掉 FILEPASS 后在原扇区链内原位重建，不动 FAT
  - `--verify` 重新加密后与原件逐字节比对
- **`bench.py`** —— 显卡跑分，支持 Markdown / JSON 输出
- **`excelrc4/`** —— 核心库：`cfb` `biff` `opencl` `kernel` `keyspace` `decrypt`
- **`docs/format.md`** —— 格式分析，含 1024 分块规则与踩坑记录
- **`tests/`** —— 7 个单测，不需要显卡
- GitHub Actions CI：Ubuntu / Windows × Python 3.8 / 3.10 / 3.12

### 性能

- GTX 1050 Ti：91 MH/s，全空间 3 小时 20 分
- 相比初版（2 MH/s）快 45 倍，关键优化是消除共享内存的 32 路 bank 冲突

### 已知限制

- 仅支持 RC4 40 位（FILEPASS 版本 1.1），不支持 RC4 CryptoAPI / AES（版本 4.x）
- 不支持 `.xlsx`
- 不能还原密码文本，只能恢复解密密钥
