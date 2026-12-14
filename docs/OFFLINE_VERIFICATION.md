# 离线验证记录

执行时间：2026-12-14T15:56:33.647523+00:00。该轮检查没有连接串口、写入飞控或驱动舵机。

| 检查 | 结果 |
| --- | --- |
| Python source parsing | 通过 |
| MicroPython assist and BLE recovery | 通过 |
| Boot hook and simulated IMU registers | 通过 |
| control C++ compile | 通过 |
| control C++ checks | 通过 |
| imu C++ compile | 通过 |
| imu C++ checks | 通过 |
| diagnostics C++ compile | 通过 |
| diagnostics C++ checks | 通过 |
| Flight diagnosis with synthetic IMU data | 通过 |
| JavaScript syntax: app.js | 通过 |
| JavaScript syntax: analysis.js | 通过 |
| JavaScript syntax: app.js | 通过 |
| JavaScript syntax: protocol.js | 通过 |
| Android protocol and control engine compile | 通过 |
| Android protocol and control engine checks | 通过 |

安卓协议与控制引擎通过 895 项断言。独立 C++ 控制测试包含 6000 步控制边界和 10000 个异常数据包；IMU 与 BLE 测试使用模拟数据。

完整输出由 tools/verify.py 保存到所选 --work 目录下的 verification.json。重新执行方法见 README。

本轮没有重做整包 ESP32 固件编译、安卓 APK 构建、浏览器交互或真实蓝牙/飞行测试。历史 APK 及界面检查结果见 STATUS.md。
