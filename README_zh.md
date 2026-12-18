# ZX279133 Bootloader

[English](README.md) | [中文](README_zh.md)

[![Build](https://github.com/huxiangjs/ZX279133-Bootloader/actions/workflows/build.yml/badge.svg)](https://github.com/huxiangjs/ZX279133-Bootloader/actions/workflows/build.yml)

**ZTE(中兴/Sanechips)ZX279133** SoC(又称 "ZTE 133")的完整 bootloader 方案。
它把 first-stage 预加载器、U-Boot SPL、ARM Trusted Firmware BL31(EL3
monitor)和 U-Boot proper 组装成单个 **2 MiB `bootloader.bin`**(SPI-NAND
`boot` 分区镜像)。

```
boot0  →  U-Boot SPL  →  BL31 (TF-A, EL3)  →  U-Boot proper (EL2)  →  kernel
```

---

## 快速开始:下载预构建版本

大部分人无需编译:直接从
[Releases 页面](https://github.com/huxiangjs/ZX279133-Bootloader/releases)
下载 `bootloader-<提交hash>.zip`。内含:

| 文件 | 说明 |
|---|---|
| `bootloader.bin` | 2 MiB SPI-NAND `boot` 分区镜像——按下方"烧录"节烧写 |
| `tftp_server_rfc7440.py` | 极简 TFTP 服务器(RFC 7440 窗口化),供板子 `tftpboot` 拉取镜像 |
| `requirements.txt` | 依赖清单——有意为空:TFTP 服务器为纯 Python 3 标准库(`pip install -r requirements.txt` 是空操作,为统一习惯保留) |

下载之后,烧录只有两条路径——都在下方**"烧录"节**里逐步写清:

- **首次烧录**——板子还跑 vendor 固件(或旧版我们的 bootloader):镜像通过
  **TFTP** 从其 U-Boot 串口控制台拉取。这条路需要一个 USB-TTL 串口板接到板子
  的串口排座上,如下图所示:

  ![板子串口控制台排座 JM01(左);旁边 JM02 带 FS0 启动模式脚](images/Serial_Port.png)

  *板子的调试排座:左侧 **JM01** 为串口控制台;旁边 **JM02**(右)带 FS0
  启动模式脚,不是控制台。接线方法、网口选择与完整命令序列见"烧录"节。*

- **之后的每次更新**——我们的 U-Boot 已就位:**按住复位键给板子上电**,板子
  自动在 `http://192.168.1.1/` 提供 Web 烧录器,同网段主机用浏览器上传即可。
  无需串口线、无需任何主机工具。

只有需要*修改* bootloader 时才需从源码编译(见"构建"节)。

---

## 烧录 bootloader

`bootloader.bin` 永远写入 SPI-NAND 的 **`boot` 分区**(offset `0x0`)。用哪种
方式取决于板子当前跑着什么:

| 场景 | 方式 |
|---|---|
| 板子跑 vendor 固件、或旧版我们的 bootloader(有串口控制台) | **首次烧录:TFTP**(从其 U-Boot 控制台) |
| 我们的 U-Boot 已就位、不想接串口 | **Web 恢复**:上电时按住复位键,浏览器上传 |
| 更新 `kernel` / `dtb` / 根文件系统 | **Web 恢复**(任意分区),或**串口 + TFTP** |
| SPI-NAND 全空 | 只能硬件 SPI-NAND 编程器(2 MiB 镜像写 offset `0x0`) |

### 开始前:串口、网口、电源

**串口控制台。** 控制台排座为 **JM01**(快速开始照片左侧);旁边 **JM02**
带 FS0 启动模式脚——不是控制台,别接。接 **3.3 V USB-TTL 串口板**:板子
RX → 串口板 TX,板子 TX → 串口板 RX,GND ↔ GND;**VCC 不接**(板子自带
12 V 供电)。终端设置:**115200 8N1**。我们的 bootloader 提示符为
`ZX279133#`,vendor U-Boot 为 `=>`。

**网口。** 口位映射:

| 用户口 | PHY | 速率 |
|---|---|---|
| 口 1 | 外置 RTL8221B/8226(**WAN**) | 2.5G |
| 口 2 / 3 / 4 | 内置 GEPHY | 1000M |

**插哪个口:** vendor U-Boot 只拉起了外置 2.5G PHY,所以**首次烧录必须插口 1
(WAN)**。我们的 U-Boot 四个口全部拉起,`autoport` 自动选中已 link 的口(2.5G
WAN 也作回退)——更新时任意口皆可。

**电源 / 复位。** 12 V 适配器。复位键兼作 Web 恢复触发键:上电时按住,板子
进入 Web 烧录器而不是启动。

### 首次烧录:从已有 U-Boot 走 TFTP

前提:板子能进入*某个* U-Boot(vendor 或我们的)。全空板只能用硬件编程器
(见上表)。

1. **接线。** 串口板接控制台排座,网线接**口 1(WAN)**——vendor U-Boot 只
   在这个口应答——然后上电,倒计时期间按任意键停止 autoboot。
2. **电脑配静态 IP。** 给电脑连板子的网口配静态 IPv4:地址 **`192.168.1.2`**、
   掩码 **`255.255.255.0`**(网关/DNS 可留空)。Ubuntu:设置 → 网络 → 有线 →
   IPv4 → 手动;Windows:网卡属性 → IPv4。(若电脑**已经**通过别的网口——
   比如 Wi-Fi——在 192.168.1.x 网段里,换一个网段,如 192.168.2.x,两边统一
   使用。)
3. **启动 TFTP 服务器。** 在解压后的发布目录里(放着 `bootloader.bin` 的那个
   目录):

   ```sh
   sudo python3 tftp_server_rfc7440.py
   ```

   它服务自身所在目录(零设置),监听 UDP 69,需 root。防火墙若弹提示,放行
   (或放行 UDP 69)。
4. **板子控制台拉取并写入**(示例为 vendor 提示符 `=>`;我们的 U-Boot 提示符
   为 `ZX279133#`):

   ```
   => setenv ipaddr 192.168.1.1        # 板子,与电脑同网段
   => setenv serverip 192.168.1.2      # 跑 TFTP 服务器的电脑
   => ping 192.168.1.2                 # 可选的连通性检查
   => tftpboot 0x88000000 bootloader.bin
   => mtd erase boot
   => mtd write boot 0x88000000
   => reset
   ```

   板子重定位后运行在 DDR 上,因此重写它所启动的 `boot` 分区是安全的。
   `0x88000000` 是标准的空闲 DDR 暂存地址。
5. **验证。** 复位后应看到我们的 banner(`U-Boot 2026.10-…`,停在 `ZX279133#`
   提示符)。`boot` 分区内的 32 KiB NAND 环境槽位被写入擦除,板子自动使用
   内建生产默认环境——无需任何配置。若 `kernel` 分区为空或损坏,启动流程随后
   会落入 Web 恢复(`http://192.168.1.1/`)——这正是正常的下一步:通过它烧入
   kernel/dtb/根文件系统(下一小节)。

### 更新:Web 恢复(无需串口线)

前提:我们的 U-Boot 已烧入(vendor 固件既没有 Web 恢复也没有复位键逻辑)。

1. **电脑同网段**:静态 `192.168.1.2 / 255.255.255.0`(同上);网线接板子
   **任意口**。
2. **按住复位键给板子上电**(按住约 2 s)。板子进入恢复模式并在
   `http://192.168.1.1/` 提供服务。
3. **浏览器上传。** 打开 `http://192.168.1.1/`,选中分区行(烧 bootloader
   即 `boot` 行),选择文件——**全量擦除**勾选框在选文件后自动勾上(重烧 UBI
   分区必需;见"Web 固件烧录器"节)——然后上传。进度为板侧真实的接收+烧写
   计数;最后一个选中分区完成后板子只复位一次。
4. **kernel / dtb / 根文件系统**走同一页面(各自的行;可一次勾选多个分区)。

内核启动*失败*的板子也会自动落入 Web 恢复(启动命令尾部的
`|| autoport; httpd`),所以内核刷坏无需碰复位键也能恢复。

### 更新 kernel / dtb / 根文件系统:串口 + TFTP

控制台路径——TFTP 服务器同上;浏览器方式见 Web 恢复小节:

```
ZX279133# setenv ipaddr 192.168.2.25    # 调试网段;沿用 192.168.1.x 亦可
ZX279133# setenv serverip 192.168.2.1
ZX279133# autoport                      # 自动选中已 link 的口

ZX279133# tftpboot 0x88000000 Image     # kernel(raw arm64 Image)
ZX279133# mtd erase kernel              # 先擦除:留下干净的 0xFF 尾部
ZX279133# mtd write kernel 0x88000000
```

`mtd` 语法:`mtd read|write|erase <name> <addr> [<off> [<size>]]`。分区名取自
默认 `mtdparts`(见后面分区表)。务必**先擦后写**,让分区尾部保持 `0xFF`——
这对 UBI 分区尤其重要:残留的旧块会让新镜像 attach 失败。大文件下载可开启
TFTP 窗口化以获得约 5–6 倍吞吐:`setenv tftpwindowsize 8`——需服务器支持
RFC 7440,本仓库(及发布 zip)的 `tftp_server_rfc7440.py` 即是。

### 全空板与 XMODEM 脚注

- **硬件 SPI-NAND 编程器**(开发/工厂):2 MiB 镜像写 offset `0x0`。
- **Bootrom 串口恢复(XMODEM):** boot0 内置恢复 monitor,经 UART 以
  XMODEM-CRC、115200 8N1 接收完整 2 MiB 镜像(主机端发送工具:
  `tools/xmodem_send.py`)并直接从 DDR 运行——**不**回写 NAND。板测
  (2026-12-14):触发条件在本板**不可达**——boot 模式 strap 寄存器
  (`0x10e10170`)软件只读,擦除 boot 区域只会让 boot0 静默挂起而不进
  monitor。接收协议已解码、发送工具已单元验证;留作 strap 引脚可达的板型使用。

---

## Web 固件烧录器(`httpd`)

上文浏览器化烧录的参考说明。U-Boot proper 内置一个极简 HTTP 服务器
(`httpd` 命令,TCP 80),附带自包含的 Web UI:

- 打开 `http://<板子IP>/`——生产默认环境下板子为 `192.168.1.1`,同网段主机
  访问 `http://192.168.1.1/` 即可。
- UI 列出全部 MTD 分区(`whole`/`boot`/`kernel`/`dtb`/`ubi`)及文件选择框;
  `whole`/`boot` 带 DANGER 标记与确认步骤。
- 每个文件选择框旁有一个 × 按钮,可移除该分区已选的文件(未选文件或烧录
  进行中时禁用)。
- **全量擦除(选文件后自动勾选)**:每个分区行带一个*全量擦除*勾选框,选中
  文件后自动勾上(初始不勾,页面不会一上来就像要擦所有分区)。勾上时擦除
  **整个**分区——包括上传文件末尾之外的块——而不是只擦文件覆盖的块。这是
  重烧 UBI 分区所必需的:残留的旧块(带着过期的 image_seq 计数)会让新镜像
  attach 失败。取消勾选则只擦文件覆盖的块(分区其余部分保留旧数据——更快,
  但 UBI 分区会因此无法启动)。
- **多分区连续烧录**:所有勾选分区依次烧写,全部完成后板子只复位一次;
  某分区失败则中止且不复位,板子留在旧镜像上。
- 可在 UI 中修改 MAC(`ethaddr`)——`saveenv` + 复位生效("仅应用 MAC"无需
  文件)。
- 上传进度为板侧真实的接收+烧写计数(UI 轮询 `/api/state`);文件体按擦除块
  暂存流式写入分区,无需大 RAM 窗口。

**进入 Web 烧录器的方式:**

| 方式 | 场景 |
|---|---|
| `ZX279133#` 提示符下 `autoport; httpd` | 手动,从已工作的 U-Boot |
| 上电/复位时**按住复位键** | boot 执行 `keystate` → `recoverycmd`(`autoport; httpd`)——恢复 Web 烧录 |
| **内核启动失败**(kernel/dtb 损坏或缺失) | `normalcmd` 尾部 `\|\| autoport; httpd`——自动进入恢复 |

恢复决策树完全由默认环境承载(`bootcmd`/`keystate`/`recoverycmd`/`normalcmd`,
见下表)。服务器同一时刻只处理一个连接:上传进行中时,第二个连接被当作只读
进度探针服务。串口 Ctrl+C 可中止服务器并回到提示符。

---

## 默认环境变量与 MTD 分区

当 NAND 环境为空白/无效时,U-Boot 回退到内建的**生产默认环境**:

| 变量 | 值 |
|---|---|
| `ethaddr` / `eth1addr` / `eth2addr` / `eth3addr` | `00:29:47:00:00:32` / `…:33` / `…:34` / `…:35`——每口一个 MAC,按 eth 设备序号分配(eth0=口4、eth1=WAN、eth2=口2、eth3=口3) |
| `bootcmd` | `if run keystate; then run recoverycmd; else run normalcmd; fi` |
| `keystate` | `gpio input 0 0`——复位键(gpio0.0);退出码即引脚值:0=按住、1=松开 |
| `recoverycmd` | `echo "reset key held: web recovery mode"; autoport; httpd` |
| `normalcmd` | `mtd read kernel 0x88000000; mtd read dtb 0x8A000000; booti 0x88000000 - 0x8A000000 \|\| autoport; httpd` |
| `bootargs` | `console=ttyAMA0,115200n8 rw root=ubi0:rootfs rootfstype=ubifs ubi.mtd=ubi` |
| `bootdelay` | `1` |
| `ipaddr` / `serverip` | `192.168.1.1` / `192.168.1.2` |
| `mtdids` | `nand0=spi-nand0` |
| `mtdparts` | 见下 |

**MTD 分区表**(SPI-NAND,256 MiB):

| 分区 | Offset | 大小 | 备注 |
|---|---|---|---|
| `whole` | `0x00000000` | 256 MiB | 整片 |
| `boot` | `0x00000000` | 2 MiB | `bootloader.bin` |
| `kernel` | `0x00200000` | 32 MiB | raw arm64 `Image` |
| `dtb` | `0x02200000` | 1 MiB | 板级设备树 |
| `ubi` | `0x02300000` | 221 MiB | UBIFS 根文件系统(UBI 卷 `rootfs`,dynamic;由 `ubi.mtd=ubi` attach) |

注意:

- 根是 **UBI 卷** `ubi0:rootfs`,不是 mtdblock 节点:内核按**分区名** attach
  `ubi` 分区(`ubi.mtd=ubi`,late initcall 自动 attach UBI),直接挂载 `rootfs`
  卷(可读写、持久化)。分区名必须保持 `ubi`——`ubi.mtd=` 参数按名引用它。
- NAND 环境占用 `boot` 分区内一个固定 **32 KiB 槽位**(`0x1c0000`–`0x1e0000`,
  紧邻末尾 BL31 槽位之前)。槽位是**擦除块对齐**的(0x20000):`saveenv` 从
  `0x1c0000` 擦一整块,而 `nand_erase_opts()` 拒绝任何非块对齐偏移——旧值
  `0x1d8000` 会导致 saveenv 报 "Attempt to erase non block-aligned data"
  (板测实测)。烧写 `bootloader.bin` 后该槽位为擦除态,因此全新烧录的板子
  自动使用**内建生产默认环境**(无需 `env default -a -f`)。
- 启动决策树为**纯 env 逻辑**(无代码):上电时复位键**按住** → `recoverycmd`
  (Web 恢复:`autoport` + `httpd`,见烧录节);松开 → `normalcmd`,其尾部
  `|| autoport; httpd` 同时兜住**内核启动失败**(`booti` 对坏/缺失镜像返回
  非零)。恢复 `httpd` 上 Ctrl+C 结束启动流程回到提示符。

---

## 启动链与内存布局

- **DDR:** 512 MiB,`0x80000000`–`0xA0000000`。
- **boot0**(SoC bootrom 从 NAND offset 0 加载):初始化 PLL / CRPM / DDR3,把
  窗口 `[0x20000 … 0x180000]` 载入 DDR `0x88000000` 并跳过去。
- **U-Boot SPL**(运行于 `0x88000000`):从固定 NAND offset 读出 BL31 与 U-Boot
  proper 载入 DDR,再交给 BL31。
- **BL31**(ARM Trusted Firmware,运行于 **EL3**,载入 `0x9ff70000`):最小化
  EL3 monitor,提供 **PSCI**(SMP `cpu_on`/`cpu_off`、`system_reset`/`system_off`)
  与 **GICv3** 初始化。其 DDR 窗口与 Linux 内核的 `secmon_reserved`
  (`buffer@9ff70000 +0x90000`)对齐。
- **U-Boot proper**(运行于 **EL2**,载入 `0x89000000`,**PIE** 镜像):完整命令
  环境。

---

## `bootloader.bin` 布局(2 MiB SPI-NAND `boot` 分区)

| NAND offset | 组件 | 槽位(上限) | 典型大小 | 载入 DDR |
|---|---|---|---|---|
| `0x00000` | boot0(first stage) | 128 KiB(固定) | 128 KiB | —(NAND 映射执行) |
| `0x20000` | U-Boot SPL | 88 KiB | ~85.6 KiB | `0x88000000`(原地执行) |
| `0x36000` | U-Boot proper | 1.54 MiB | ~670 KiB | `0x89000000`(PIE — 见下注) |
| `0x1c0000` | NAND 环境 | 32 KiB(固定,擦除块对齐) | — | —(U-Boot 读写) |
| `0x1e0000` | BL31(TF-A) | 128 KiB | ~32 KiB | `0x9ff70000`(原地执行,EL3) |

> **U-Boot proper 会自行重定位。** `0x89000000` 只是临时载入地址(与 `0x88000000`
> 处的 SPL 错开 16 MiB)。proper 是 PIE 镜像:运行时会把自己重定位到 DDR 末尾
> (`relocaddr ≈ 0x9fe9e000`,板测 `bdinfo` 实测),紧贴 BL31 窗口
> (`0x9ff70000`–`0xA0000000`)之下。所以 **DDR 末尾 = U-Boot proper + BL31**;
> kernel 启动后 BL31 被保留(kernel 的 `secmon_reserved`),U-Boot 的旧空间释放给 kernel。

SPL 按固定 offset `0x36000`/`0x1e0000` 读取 proper/BL31
(`arch/arm/mach-zx279133/spl.c`),因此布局与 SPL 必须保持一致。

> **boot0 头部补丁:** 构建时会改写 boot0 头部 `+0x14` 处的一个字
> (`0x0000a000` → `0x00180000`),使其匹配 boot0 实际加载的 phase-2 窗口。若保持
> 原值,bootrom 会拒绝该镜像(`code size bigger than 102KB! stop`)。详见
> `boot0/README.md`。

---

## 构建

### 编译环境

实测环境:

- **操作系统:** Ubuntu 22.04 LTS(Jammy)。其他发行版只要工具链一致亦可。
- **交叉工具链:** `aarch64-linux-gnu-gcc` — **GCC 11.4.0**
  (`Ubuntu 11.4.0-1ubuntu1~22.04.3`),即 Ubuntu 自带交叉 GCC。
- **其他工具:** GNU Make 4.3、Python 3.10、`dtc`(DTC 1.6.1)、git。

安装依赖(Ubuntu/Debian):

```sh
sudo apt install gcc-aarch64-linux-gnu device-tree-compiler python3 make git u-boot-tools
```

### 构建步骤

```sh
git submodule update --init      # 不要加 --recursive
./build.sh                       # 生成 ./bootloader.bin
```

`build.sh` 先构建 BL31(来自 `ZX279133-TF-A`),再构建 U-Boot SPL + proper(来自
`ZX279133-U-Boot`),最后组装出 `bootloader.bin`。可用环境变量覆盖:

```sh
CROSS_COMPILE=aarch64-linux-gnu- JOBS=12 CLEAN=1 ./build.sh out.bin
```

| 变量 | 默认 | 含义 |
|---|---|---|
| `CROSS_COMPILE` | `aarch64-linux-gnu-` | 交叉工具链前缀 |
| `JOBS` | `nproc` | 并行任务数 |
| `CLEAN=1` | 关 | 强制两棵树全新重建 |

> **注意:** U-Boot 会嵌入构建时间戳,因此即使源码完全相同,每次重建
> `bootloader.bin` 的 SHA-256 也会变化。这是正常现象。

---

## 仓库结构

| 路径 | 内容 |
|---|---|
| `boot0/` | 预编译的 first-stage 预加载器(`boot0.bin`)+ 来源说明 README |
| `ZX279133-U-Boot/` | **子模块** — U-Boot 2026.10 板级层(SPL + proper) |
| `ZX279133-TF-A/` | **子模块** — ARM Trusted Firmware v2.16.0 + ZX279133 EL3 平台 |
| `build.sh` | 一键构建 → `bootloader.bin` |
| `tools/assemble_image.py` | 把各组件拼接成 2 MiB 镜像 |
| `tools/tftp_server_rfc7440.py` | 支持 RFC 7440 窗口化的 TFTP 服务器(加速 `tftpboot`) |
| `tools/xmodem_send.py` | bootrom 串口恢复(XMODEM)的主机端发送工具 |
| `images/` | README 图片(串口排座照片) |

---

## U-Boot 支持的功能

**网络**

- 3× 内置 **1000BASE-X GEPHY**(SGMII;用户口 2/3/4),走 MDIO0。
- 1× 外置 **2.5G WAN**(RTL8221B/8226,经内部 uni-serdes 的 2.5GBASE-X;用户口
  1),走 MDIO1。
- `autoport` — 自动选中已 link 的口(GE 优先,2.5G WAN 回退)。
- `tftpboot`(支持 RFC 7440 窗口化)、`ping`、`dhcp`、`mii`、`mdio`。
- `httpd` — 极简 HTTP 服务器 + 内建 Web UI,浏览器化固件烧录(见烧录节)。

**启动 / 内核**

- `booti`(raw arm64 `Image`)、`bootm`、raw-initrd 支持。
- SPL 从 SPI-NAND 载入 BL31 + proper;BL31 提供 PSCI SMP(双核)。
- 复位键 + 启动失败**Web 恢复**——纯 env 启动决策树
  (`bootcmd`/`keystate`/`recoverycmd`/`normalcmd`;见环境变量表)。

**存储**

- SPI-NAND 控制器(SFC)+ SPI-NAND 驱动,带广泛的厂商芯片表(开发板为
  GigaDevice GD5F2GM7UE,256 MiB)。
- MTD(驱动模型):`mtd list/read/write/erase/dump`、`mtdparts`、`nand …`。

**外设(驱动模型)**

| 功能 | 驱动 | 命令 |
|---|---|---|
| GPIO(5 bank × 16) | `zx_gpio` | `gpio` |
| 引脚复用(70 pin) | `zx_pinctrl` | `pinmux` |
| 时钟(LSP0/LSP1 CRM) | `zx_clk` | `clk` |
| 复位 | `zx_reset` | — |
| 看门狗(4× LSP1,被动) | `zx279133_wdt` | `wdt` |
| LED(12 个,按板 VID 匹配) | `zx279133_leds` + gpio_led | `led` |
| I²C(2 路) | `zx279133_i2c` | `i2c` |
| PWM(4 通道) | `pwm-zx279133` | `zx_pwm` |
| eFuse / OTP(0x80 B) | `zx279133_efuse` | `zx_efuse` |
| PVT 监控(温度/电压) | `zx279133_pvt` | `zx_pvt` |
| 2.5G WAN 诊断 | — | `zx2500b` |

**板级 / 系统**

- 按 **board-info VID** 识别板型(六种变体),自动选择匹配配置。
- 控制台:`ttyAMA0`,**115200 8N1**,提示符 **`ZX279133#`**。
- 生产默认环境(内建,见上)。

---

## 来源与许可

- **boot0** — first-stage 预加载器,抠自本板原始 vendor 固件(`svn308776`)的
  SPI-NAND flash(前 128 KiB);来源与校验和见 `boot0/README.md`。
- **ZX279133-TF-A** — ARM Trusted Firmware **v2.16.0**(BSD-3-Clause)加上
  ZX279133 EL3 平台;基线提交是逐字节一致的 v2.16.0 快照(tag `v2.16.0`)。
- **ZX279133-U-Boot** — U-Boot **2026.10**(GPL-2.0-or-later)加上 ZX279133 板级
  层;基线提交是未改动的 v2026.10 快照(tag `v2026.10-baseline`)。

完整逐提交溯源见各子模块的历史。

本仓库自身的文件(构建脚本、工具、文档)采用 MIT 协议——见 `LICENSE`。子模块
保留各自的上游许可(见上);`boot0/boot0.bin` 为 vendor 固件(见
`boot0/README.md`)。