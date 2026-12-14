"""Run the existing MicroPython boot test on CPython with a deterministic clock."""
from pathlib import Path
import runpy
import sys
import time

package=Path(sys.argv[1]).resolve()
clock=[0]
def sleep_ms(ms):
    clock[0]+=ms

time.sleep_ms=sleep_ms
time.ticks_ms=lambda:clock[0]
time.ticks_diff=lambda a,b:a-b
sys.path[:0]=[str(package/'tests'),str(package)]
sys.argv=[str(package/'tests/test_boot_imu.py'),str(package)]
runpy.run_path(sys.argv[0],run_name='__main__')
