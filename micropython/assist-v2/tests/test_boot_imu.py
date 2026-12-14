import sys
import json
import os

folder = sys.argv[1]
sys.path.insert(0, folder)
import bfly_roll
import Kang_Flyer_Ornithopter as flight

class Stock:
    pass

flight.Ornithopter = Stock
body = open(folder + '/boot_addon.py').read()
# Keep the temporary config in the isolated test directory.
body = body.replace('/bfly_config.json', 'boot-hook-test-config.json')
try:
    with open('boot-hook-test-config.json', 'w') as f:
        json.dump({'version':1,'level':[0,0,1],'axis':[1,0,0],'right_down_shrink':'off'},f)
    exec(body, {})
    from Kang_Flyer_Ornithopter import Ornithopter
    assert Ornithopter is not Stock and issubclass(Ornithopter, Stock)
    assert Ornithopter._bfly_v1
    print('PASS boot-hook configuration and stock module import')
finally:
    os.remove('boot-hook-test-config.json')

# The unix variant has no built-in hardware I2C.
import machine
assert machine.SoftI2C.__name__ == 'DeviceBus'
imu = bfly_roll.IMU()
acc, gyr = imu.read()
assert acc == (0,0,1) and abs(gyr[0]-5) < 0.01
acc, gyr = imu.stationary(3)
assert acc == (0,0,1) and abs(gyr[0]-5) < 0.01
print('PASS I2C register protocol, scale, and calibration samples with simulated MPU6050')
