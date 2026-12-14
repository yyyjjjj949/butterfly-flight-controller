# 栖蝶 · 仿生蝴蝶飞控与姿态辅助

基于 ESP32 / ESP32-C3 与 MPU6050 的双舵机扑翼项目，包含手机蓝牙遥控、姿态辅助、飞行记录和电脑实验台。项目同时保留独立 C++ 飞控原型与基于现有 MicroPython 飞控的扩展方案。

## 先选择匹配的方案

| 目录 | 内容 | 运行条件与状态 |
| --- | --- | --- |
| [micropython/assist-v2](micropython/assist-v2) | 我们编写的 IMU 驱动、横滚估计、限幅补偿、飞行日志，以及上位机、安装与恢复工具 | 依赖特定原厂 MicroPython 固件中的 Kang 模块；安装器核对固件指纹 |
| [apps/ButterflyRemoteAndroid](apps/ButterflyRemoteAndroid) | 兼容现有 Kang_Butterfly 文本协议的安卓蓝牙遥控器 | 支持目标为 Android 8+；软件测试与 APK 构建已有记录，真实手机 BLE 链路仍需验证 |
| [prototypes/standalone-ble](prototypes/standalone-ble) | 我们编写的独立 Arduino C++ 飞控、原型手机遥控与诊断面板 | 独立 BLE 二进制协议；默认锁住舵机输出，尚未在当前新板完成实机验证 |
| [diagnostics](diagnostics) | I²C 检查工具、历史台架 CSV 与绘图 | 历史数据可供离线复盘 |
| [archive](archive) | 早期 MicroPython 扩展及 BLE 修订候选 | 用于追溯，当前维护入口为 assist-v2 |

两套 BLE 协议不同：当前安卓遥控器连接原厂 Kang_Butterfly 文本协议；独立 C++ 原型使用 Butterfly-BLE-v1 协议。两者不能直接互换。

## 当前新板状态

截至 **2026-12-14** 的 COM10 迁移检查记录：主控为 ESP32-C3；I²C 的 SDA=GPIO4、SCL=GPIO5；设备地址为 0x68，WHO_AM_I 连续三次为 0x68，符合 MPU6050 接口。

新板仍运行原厂基础飞控。辅助 v2 的 bfly_roll.py 已上传并读回核对一致，但未写入新板标定配置，也未加载启动钩子，**姿态补偿保持关闭**。原厂基础飞控的蓝牙广播启动已由串口确认。详见 [验证状态](docs/STATUS.md)。

## MicroPython 辅助与电脑实验台

使用 Python 3 和 Tkinter。进入 micropython/assist-v2 后安装 requirements.txt 的依赖，再运行 desk.py；Windows 也可以打开“打开蝶翼实验台.cmd”。

```powershell
python -m pip install -r micropython/assist-v2/requirements.txt
python -B micropython/assist-v2/desk.py
```

桌面工具支持历史 CSV 回放、姿态曲线、参数对比、串口采样和分步标定。连接板子时选择实际端口；历史说明中的 COM9 只是当时端口。完成新板标定后可安装监测模式，并保持 right_down_shrink=off。

辅助基于横滚角与角速度对一侧扑幅作小幅修正，默认最大改变量 2°。它不提供高度保持或室内避障；仅凭六轴 IMU 也不能直接测出左右翼升力或证明爬升。

![电脑实验台界面](docs/images/desktop-preview.png)

## 安卓蓝牙遥控

源码和本地构建入口位于 [apps/ButterflyRemoteAndroid](apps/ButterflyRemoteAndroid)。界面包含油门、方向、翼面微调、参数设置和指令记录。详见 [安装说明](docs/安卓遥控器安装说明.md) 与 [协议说明](docs/安卓遥控器协议与验证.md)。

![安卓遥控界面](docs/images/android-remote.png)

## 离线检查

[tools/verify.py](tools/verify.py) 汇总已有测试，不连接串口、不刷写板子。需要 Python 3、C++17 编译器、Node.js，以及 JDK。通过 --components 可以只检查其中一个模块。构建临时文件放到 --work 指定目录。

```powershell
python -B tools/verify.py --work D:/CodexData/cache/butterfly-checks
```

测试覆盖 MicroPython 启动钩子与 IMU 寄存器协议、补偿与 BLE 恢复、独立 C++ 控制与诊断、原型网页逻辑，以及当前安卓协议与控制引擎。主机测试使用模拟硬件；结果不能替代真实蓝牙、舵机响应或飞行验证。本次检查结果见 [离线验证记录](docs/OFFLINE_VERIFICATION.md)。

## 来源与本地数据

机械与扑翼逻辑参考用户提供的 Mech-Butterfly 项目及“放生蝴蝶程序包”。源码来源与我们新增的部分见 [PROVENANCE.md](docs/PROVENANCE.md)。尚未为整个混合来源项目指定统一开源许可证。

本地 work/ 和 outputs/ 保存原板 Flash 备份、安装结果和构建文件，由 .gitignore 排除。签名密钥、设备专属标定与完整 Flash 镜像保留在本地。
