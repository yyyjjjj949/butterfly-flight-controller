# 源码来源与项目组成

## 参考资料

- 用户提供的 [Tzenthin/Mech-Butterfly](https://github.com/Tzenthin/Mech-Butterfly)，作为扑翼机械和原始飞控逻辑的参考。
- 用户提供的 [立创开源广场仿生蝴蝶项目](https://oshwhub.com/ni_hao_a/zh_fangshenghudie_1)。
- 用户提供的“放生蝴蝶程序包(8)(9).zip”。
- 实际飞控板内已有的 MicroPython 与 Kang 系列冻结模块。

## 本项目新增或整理的实现

- micropython/assist-v2：MPU6050 读取、静态校准、横滚融合、保守补偿、飞行记录、BLE 异常处理、安装与恢复、电脑实验台。
- prototypes/standalone-ble：参照双舵机扑翼方式编写的 Arduino C++ 独立原型，包含控制核心、IMU、BLE 与诊断，以及对应的早期遥控网页和安卓原型。
- apps/ButterflyRemoteAndroid：对现有 Kang_Butterfly 文本协议实现的安卓遥控器。
- diagnostics：I²C 检查、台架记录与复盘工具。
- archive：为追溯保留的先前版本。

## 原厂依赖

MicroPython 扩展保留原厂基本扑翼与蓝牙控制；original_boot.py 是原始启动脚本备份，firmware_identity.json 用于匹配固件。tests 下的 Kang_Flyer_Ornithopter.py 和 machine.py 是主机测试替身，不能上传到板子覆盖原厂模块。

本仓库没有导出或重新分发整块原厂 Flash，也没有把冻结的原厂模块标记为本项目原创实现。完整 Flash 备份仅供本地恢复。

## 许可证

当前不为整个混合来源仓库添加统一开源许可。引用代码与第三方模块沿用其各自适用的来源和许可要求；新增代码的对外授权方式待项目维护者指定。
