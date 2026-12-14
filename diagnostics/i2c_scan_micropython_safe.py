# ESP32-C3 COM7: temporary RAM-only I2C check.
# Original file is preserved. Reserved pins excluded: 0,1,6,7,8,9,18,19.
# Only run with the flight loop paused. Leaves candidate pins as inputs.
from machine import Pin, SoftI2C
import time

def _butterfly_i2c_check():
    pairs = [(4,5), (2,3), (10,20), (5,4), (3,2), (20,10)]
    found = []
    print('__I2C_SCAN_BEGIN__')
    for sda, scl in pairs:
        bus = None
        try:
            bus = SoftI2C(sda=Pin(sda), scl=Pin(scl), freq=100000, timeout=1000)
            time.sleep_ms(20)
            if not Pin(sda).value() or not Pin(scl).value():
                print('BUS_LOW SDA=%d SCL=%d levels=%d,%d' % (sda,scl,Pin(sda).value(),Pin(scl).value()))
                continue
            addresses = bus.scan()
            print('PAIR SDA=%d SCL=%d ADDRESSES=%s' % (sda,scl,[hex(a) for a in addresses]))
            for address in addresses:
                if address in (0x68,0x69):
                    try:
                        identity = bus.readfrom_mem(address,0x75,1)[0]
                        verified = identity == 0x68
                        print('IDENTITY SDA=%d SCL=%d ADDR=0x%02x WHO_AM_I=0x%02x MPU6050_COMPATIBLE=%s' % (sda,scl,address,identity,verified))
                        if verified:
                            found.append((sda,scl,address,identity))
                    except Exception as exc:
                        print('IDENTITY_READ_ERROR',sda,scl,hex(address),repr(exc))
        except Exception as exc:
            print('PAIR_ERROR',sda,scl,repr(exc))
        finally:
            if bus is not None:
                try:
                    bus.stop()
                except Exception:
                    pass
            Pin(sda,Pin.IN,pull=None)
            Pin(scl,Pin.IN,pull=None)
        time.sleep_ms(20)
    print('VERIFIED_CANDIDATES',found)
    print('__I2C_SCAN_END__')

_butterfly_i2c_check()
del _butterfly_i2c_check
