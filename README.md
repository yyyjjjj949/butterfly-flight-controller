# 栖蝶 · 仿生蝴蝶飞控与姿态辅助

七人小组的双舵机仿生扑翼蝴蝶，2026-12-16 已完成课程汇报。整机约 80g，翼展约 75cm，续航约 10 分钟，已稳定飞行。翅膀为风筝布，支撑杆为碳纤维，飞控板安装座为 3D 打印，舵机为 PTK7465MG ×2，电池为 1S 锂电池。

飞控程序由团队完全自研：ESP32-C3 主控读取 MPU6050 姿态，生成双翼扑动指令并叠加飞行辅助，同时记录飞行日志。仓库还包含手机蓝牙遥控、电脑实验台和独立 C++ 飞控原型。

飞行辅助的想法来自团队对很多飞控在实际飞行中问题的调研：姿态传感器装了却不读、机身歪了飞控不知道、只能靠人眼救、摔了没有飞行日志查原因。栖蝶把这几件事都做进飞控：实时感知倾斜、自动小幅扶正、记录全程数据。

## 先选择匹配的方案

| 目录 | 内容 | 运行条件与状态 |
| --- | --- | --- |
| [micropython/assist-v2](micropython/assist-v2) | 我们编写的 IMU 驱动、横滚估计、限幅补偿、飞行日志，以及上位机、安装与恢复工具 | MicroPython 运行环境；安装器核对板上程序指纹 |
| [apps/ButterflyRemoteAndroid](apps/ButterflyRemoteAndroid) | 使用 Kang_Butterfly 文本协议的安卓蓝牙遥控器 | Android 8+；长按解锁、急停、超时锁定，已用于真实飞行 |
| [prototypes/standalone-ble](prototypes/standalone-ble) | 我们编写的独立 Arduino C++ 飞控、原型手机遥控与诊断面板 | 独立 BLE 二进制协议；默认锁住舵机输出，作为独立原型保留 |
| [diagnostics](diagnostics) | I²C 检查工具、历史台架 CSV 与绘图 | 历史数据可供离线复盘 |
| [archive](archive) | 早期 MicroPython 扩展及 BLE 修订候选 | 用于追溯，当前维护入口为 assist-v2 |

两套 BLE 协议不同：当前安卓遥控器使用 Kang_Butterfly 文本协议；独立 C++ 原型使用 Butterfly-BLE-v1 协议。两者不能直接互换。

## 当前状态

栖蝶已稳定飞行，飞行辅助补偿实际开启并参与稳定飞行。主控为 ESP32-C3；I²C 的 SDA=GPIO4、SCL=GPIO5；MPU6050 地址为 0x68，WHO_AM_I 读数为 0x68。

辅助管左右横滚：MPU6050 感知重力方向与倾斜速度，倾斜在 ±5° 死区内视为正常晃动，超出后减小一侧翅膀扑动幅度扶正，补偿上限 2°，带约 0.08 秒预判；飞行员打杆时辅助立即让位，读数异常时自动退出，全程记录飞行日志。翘头（俯仰不稳）靠重心前移配平、翅膀迎角微调、俯仰限制和柔和油门解决。详见 [验证状态](docs/STATUS.md)。

## 小组分工

1. 结构搭建：风筝布翅膀、碳纤维支撑杆、3D 打印安装座。
2. 电路选型接线调试：选型现成板卡模块、接线连接、电源与信号调试；接线短路烧过三次飞控芯片，之后形成上电前检查流程。
3. 飞控程序（含飞行辅助）：姿态感知、扑翼生成、横滚扶正、飞行日志。
4. 地面工具程序：电脑实验台回放、离线调参、校准。
5. 遥控器设计：Android BLE 遥控，长按解锁、急停、超时锁定。
6. 台架测试：7 轮台架记录，16 项自动检查全部通过，895 项断言，故意喂错数据的异常测试。
7. 真实飞行测试：稳定飞行与翘头问题定位、配平解决。

## 展望

把翘头也纳入辅助、升级材料和硬件配置、实现避障。

## MicroPython 辅助与电脑实验台

使用 Python 3 和 Tkinter。进入 micropython/assist-v2 后安装 requirements.txt 的依赖，再运行 desk.py；Windows 也可以打开“打开蝶翼实验台.cmd”。

```powershell
python -m pip install -r micropython/assist-v2/requirements.txt
python -B micropython/assist-v2/desk.py
```

桌面工具支持历史 CSV 回放、姿态曲线、参数对比、串口采样和分步标定。连接板子时选择实际端口；历史说明中的 COM9 只是当时端口。标定完成后安装辅助并开启补偿，参数可在实验台离线试好再写入。

辅助基于横滚角与角速度对一侧扑幅作小幅修正，默认最大改变量 2°，负责左右横滚扶正。

![电脑实验台界面](docs/images/desktop-preview.png)

## 安卓蓝牙遥控

源码和本地构建入口位于 [apps/ButterflyRemoteAndroid](apps/ButterflyRemoteAndroid)。界面包含油门、方向、翼面微调、参数设置和指令记录。详见 [安装说明](docs/安卓遥控器安装说明.md) 与 [协议说明](docs/安卓遥控器协议与验证.md)。

![安卓遥控界面](docs/images/android-remote.png)

## 离线检查

[tools/verify.py](tools/verify.py) 汇总已有测试，不连接串口、不刷写板子。需要 Python 3、C++17 编译器、Node.js，以及 JDK。通过 --components 可以只检查其中一个模块。构建临时文件放到 --work 指定目录。

```powershell
python -B tools/verify.py --work D:/CodexData/cache/butterfly-checks
```

测试覆盖 MicroPython 启动钩子与 IMU 寄存器协议、补偿与 BLE 恢复、独立 C++ 控制与诊断、原型网页逻辑，以及当前安卓协议与控制引擎，共 16 项自动检查全部通过。真实飞行验证见 [验证状态](docs/STATUS.md)，离线检查结果见 [离线验证记录](docs/OFFLINE_VERIFICATION.md)。

## 来源与本地数据

飞控程序、飞行辅助、地面工具和遥控器均为团队自研。项目组成见 [PROVENANCE.md](docs/PROVENANCE.md)。

本地 work/ 和 outputs/ 保存原板 Flash 备份、安装结果和构建文件，由 .gitignore 排除。签名密钥、设备专属标定与完整 Flash 镜像保留在本地。
