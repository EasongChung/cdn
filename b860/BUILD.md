# B860 GXLX3 U-Boot 构建步骤（工具链就绪后执行）

> 本目录是给 U-Boot v2020.07 打补丁的源码包。当前**未编译**（工具链未解决）。
> 目标产物：`u-boot.bin`，写入后应能第一次在串口打印 banner。

## 一、前置：工具链（未解决）

- 设备端 `/system/bin/gcc` 不存在（2026-12-02 实测，早期文档"已确认存在"是错的）。
- 本地 Windows 无 `aarch64-*-gcc`、无 clang。
- 需安装交叉编译器，例如：
  - Linux/WSL: `apt install gcc-aarch64-linux-gnu`
  - 或使用 hexdump0815 同款环境（见 `readme.gxl`）

## 二、拉取源码并打补丁

```sh
# 1) 上游源码
git clone https://gitlab.denx.de/u-boot/u-boot.git u-boot-b860
cd u-boot-b860
git checkout v2020.07

# 2) 复制本目录的三个新文件到对应路径
cp <此目录>/b860_gxlx_defconfig          configs/
cp <此目录>/meson-gxl-s905l3b-b860.dts   arch/arm/dts/
cp <此目录>/meson-gxl-s905l3b-b860-u-boot.dtsi arch/arm/dts/   # 如生成

# 3) 在 arch/arm/dts/Makefile 的 dtb-$(CONFIG_MESON_GXL) 列表加入：
#     meson-gxl-s905l3b-b860.dtb \

# 4) 配置并构建
make b860_gxlx_defconfig
make -j$(nproc)
# 产物: u-boot.bin
```

**注意**：不要应用 `add-usb-kbd-uenv-txt-and-own-strings.patch` 的串口禁用部分
（它关掉了 DEBUG_UART 和 MESON_SERIAL，正是两次真跳 0 banner 的原因）。
若需要它的 uEnv.txt 支持，只取其中 `include/configs/meson64.h` 的 uEnv 部分，
并把 `preboot=...setenv stdin usbkbd...` 改成 `setenv stdin serial`。

## 三、静态验收（构建后必做，不上板）

| 检查项 | 命令 | 期望 |
|---|---|---|
| 版本串 | `strings u-boot.bin \| grep 'U-Boot 20'` | 含 `b860-gxlx` |
| 内嵌 DTB compatible | Python 找 `d00dfeed`，解析字符串表 | 含 `amlogic,s905l3b` / `amlogic,meson-gxlx` |
| 串口配置 | `grep -E 'DEBUG_UART\|MESON_SERIAL' .config` | `CONFIG_DEBUG_UART=y`、`CONFIG_MESON_SERIAL=y` |
| 首指令 | `xxd -l 8 u-boot.bin` | `0a 00 00 14 1f 20 03 d5`（AArch64 branch + NOP） |
| 大小 | `stat -c %s u-boot.bin` | ≤ 650,240 B（1270 扇区），超出需调整 |

## 四、上板策略（另需授权）

1. **先干跑**：把门控模式字节保持 `00`，只替换载荷扇区，冷启动看门控是否仍能打印 `READY-SIGOK`
   ——验证新载荷没破坏链路。
2. **再真跳**：模式字节 `00→01`，冷启动抓串口。
   - 这次**如果配置正确，应能在串口看到 `U-Boot 2020.07... b860-gxlx`**。
   - 若仍 0 banner：由于 DEBUG_UART 已开，可确定是早期挂死（而非 console 关闭），
     此时再用 JTAG/寄存器探针定位。
3. 回滚：拔 U 盘 + 断电；恢复干跑态写回 `sect3_before_s912.bin`。
