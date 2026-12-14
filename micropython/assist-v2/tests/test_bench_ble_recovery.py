import math
import sys
from array import array

sys.path.insert(0, sys.argv[1])
import bfly_roll as roll


class Clock:
    def __init__(self):
        self.ms = 0

    def ticks_ms(self):
        return self.ms

    def ticks_diff(self, a, b):
        return a-b

    def sleep_ms(self, delay):
        self.ms += delay


clock = Clock()
roll.time = clock
level = (0,0,1)
a = math.pi/6
right_down = (0, math.sin(a), math.cos(a))
left_down = (0, -math.sin(a), math.cos(a))
ref, axis = roll.calibration(level, right_down)
assert axis[0] > 0.999
f = roll.RollFilter(ref, axis, (0,0,0), level)
assert abs(f.accel_angle(right_down)-30) < 0.01
assert abs(f.accel_angle(left_down)+30) < 0.01
for _ in range(10):
    f.update((0,0,1.6), (100,37,0), .02)
assert abs(f.roll-20) < .01 and f.rate > 98 and f.pitch_rate > 36
assert roll.correction(4,0) == 0
assert roll.correction(25,70) == 2
assert roll.correction(-25,-70) == -2
assert roll.correction(11,-100) == 0
assert roll.correction(70,0) == 0
for start in range(181):
    for center in (55,90,135):
        adjusted = roll.shrink(start, center, 3)
        assert min(start,center) <= adjusted <= max(start,center)
        assert abs(adjusted-start) <= 3
try:
    roll.calibration(level,level)
    raise AssertionError('same pose accepted')
except ValueError:
    pass
assert roll.correction(7, -300) == 0
assert roll.ramp_delta(0.4, -2, 20) == 0
assert roll.ramp_delta(0, -2, 20) == -0.4
for bad in ({'gain': float('nan')}, {'max_delta_deg': 4}, {'lead_s': True}):
    try:
        roll.validate_tuning(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
quiet, vibrating = (roll.RollFilter(ref, axis, (0,0,0), level) for _ in range(2))
quiet.update(right_down, (30,0,0), .02)
# Same angle with acceleration magnitude closer to the rejection boundary.
vibrating.update(tuple(1.12 * x for x in right_down), (30,0,0), .02)
assert quiet.gravity_weight == vibrating.gravity_weight == 0  # rejection of a sudden 30 degree innovation
near = (0, math.sin(a/3), math.cos(a/3))
quiet.update(near, (30,0,0), .02)
vibrating.update(tuple(1.12 * x for x in near), (30,0,0), .02)
assert quiet.gravity_weight > vibrating.gravity_weight > 0 and quiet.roll > vibrating.roll
print('PASS calibration, vibration weighting, no predicted reversal, rate limit validation and servo bounds')


class FakeIMU:
    accel = level
    gyro = (0,0,0)
    failed = False

    def stationary(self):
        return self.accel, (0,0,0)

    def read(self):
        if self.failed:
            raise OSError('IMU lost')
        return self.accel, self.gyro


class Radio:
    connected = False
    rc_rol = 100
    rc_thr = 100
    rc_pit = 100
    rc_left_aux = 0
    rc_right_aux = 0

    status_calls = 0
    status_errno = None

    def send_status(self, battery, status1, status2, status3):
        self.status_calls += 1
        if self.status_errno is not None:
            raise OSError(self.status_errno)
        return battery


class Servo:
    def __init__(self):
        self.history = []

    def write_angle(self, angle):
        self.history.append(angle)


class TestDone(Exception):
    pass


class Original:
    def __init__(self):
        self.ble = Radio()
        self.servo_left = Servo()
        self.servo_right = Servo()
        self.left_middle_position = 90
        self.right_middle_position = 90
        self.fly_flag = 0

    def fly_loop(self):
        assert self.bfly.side == 'left'
        self.fly_flag = 1
        assert pair(self) == (90,90)
        self.ble.connected = True
        self.ble.rc_thr = 180
        assert pair(self) == (90,90)
        self.fly_flag = 0
        self.ble.rc_thr = 0
        assert pair(self, (90,90)) == (90,90)
        self.fly_flag = 1
        self.ble.rc_thr = 140
        assert pair(self) == (140,40)
        from errno import ENOMEM, EIO
        self.ble.status_errno = ENOMEM
        assert self.ble.send_status(50,0,0,0) is None
        assert self.bfly.status_drops == 1
        assert self.ble.send_status(50,0,0,0) is None
        assert self.ble.status_calls == 1
        self.ble.rc_thr = 0
        assert pair(self) == (90,90)
        self.ble.rc_thr = 140
        assert pair(self) == (140,40)
        clock.ms += 250
        self.bfly.sample_at = clock.ms - 20
        self.ble.status_errno = EIO
        try:
            self.ble.send_status(50,0,0,0)
            raise AssertionError('unexpected OSError was hidden')
        except OSError as exc:
            assert exc.args == (EIO,)
        self.ble.status_errno = None
        assert self.ble.send_status(50,0,0,0) == 50
        print('PASS BLE status ENOMEM cooldown, throttle stop, and notification recovery')
        self.bfly.imu.gyro = (135,0,0)
        self.bfly.imu.accel = (0,0,1.5)
        for _ in range(10):
            answer = pair(self)
        assert answer == (138,40), answer
        assert self.bfly.log.count > 2
        self.ble.rc_rol = 120
        assert pair(self) == (140,40)
        assert self.bfly.delta == 0
        self.ble.rc_rol = 100
        assert pair(self) == (140,40) and 0 < self.bfly.delta < 0.5
        self.bfly.imu.failed = True
        assert pair(self) == (140,40)
        assert self.bfly.filter is None and self.bfly.fault
        self.ble.connected = False
        assert pair(self) == (90,90)
        self.ble.connected = True
        assert pair(self) == (90,90)
        raise TestDone


def pair(plane, angles=(140,40)):
    clock.ms += 20
    plane.servo_left.write_angle(angles[0])
    plane.servo_right.write_angle(angles[1])
    return plane.servo_left.servo.history[-1], plane.servo_right.servo.history[-1]


def map_range(x, a, b, c, d):
    return (x-a)*(d-c)/(b-a)+c


import Kang_Flyer_Ornithopter as flight
flight.Ornithopter = Original
flight.map_range = map_range
roll.IMU = FakeIMU
try:
    roll.install_hook({'version':1,'level':ref,'axis':axis,'right_down_shrink':'wrong'})
    raise AssertionError('bad calibration accepted')
except ValueError:
    assert flight.Ornithopter is Original

roll.install_hook({'version':1,'level':ref,'axis':axis,'right_down_shrink':'left'})
# Simulate the frozen main import after the boot hook.
from Kang_Flyer_Ornithopter import Ornithopter
plane = Ornithopter()
assert isinstance(plane, Original)
try:
    plane.fly_loop()
    raise AssertionError('loop did not execute')
except TestDone:
    assert isinstance(plane.servo_left, Servo)
    assert plane.servo_left.history[-1] == 90
assert plane.bfly.log.count > 2
print('PASS captured stock entry, manual override, low throttle arming, link loss and IMU loss')


for side, rate, expected in [('left', -135, (140,42)), ('right', 135, (140,42)), ('off', 135, (140,40))]:
    p = Original()
    p.ble.connected = True
    p.ble.rc_thr = 0
    mixer = roll.Mixer(p, {'version':1,'level':ref,'axis':axis,'right_down_shrink':side}, map_range)
    mixer.output(True, 90)
    p.ble.rc_thr = 140
    p.fly_flag = 1
    mixer.imu.accel = (0,0,1.5)
    mixer.imu.gyro = (rate,0,0)
    for _ in range(12):
        clock.ms += 20
        actual = mixer.output(True,140), mixer.output(False,40)
    assert actual == expected, (side,rate,actual,expected)
    assert mixer.log.count > 0
    clock.ms += 100
    assert mixer.output(True,140) == 140 and mixer.flight_locked
print('PASS opposite roll, monitor mode, and timing fault')


# Exercise wrapped ring writes and retained samples without a live device.
log = roll.FlightLog()
for n in range(400):
    log.add(n*40, 12.5, -54.2, 8.2, 1.08, 145, 100, 100, 140, 40, 138, 40)
assert log.count == 400
assert log.data[(399 % log.SIZE) * log.FIELDS] == 15960
print('PASS RAM log wraps')
