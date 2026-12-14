# MicroPython add-on for the ESP32-C3 butterfly flight controller.
# The original frozen flight loop still generates every base servo command.
import math
from errno import ENOMEM
import time
from array import array
from struct import unpack_from

RAD_TO_DEG = 180 / math.pi
ACCEL_LSB_PER_G = 4096
GYRO_LSB_PER_DPS = 32.8
ASSIST_VERSION = 2
MAX_DELTA = 3
# (minimum, maximum, factory preset)
TUNING_LIMITS = {
    'deadband_deg': (3.0, 12.0, 5.0),
    'gain': (0.04, 0.20, 0.13),
    'lead_s': (0.00, 0.12, 0.08),
    'max_delta_deg': (1.0, 3.0, 2.0),
}
SLEW_DEG_PER_SECOND = 20.0


def validate_tuning(values=None):
    if values is None:
        values = {}
    if not isinstance(values, dict) or any(name not in TUNING_LIMITS for name in values):
        raise ValueError('invalid assist parameters')
    result = {}
    for name in TUNING_LIMITS:
        low, high, default = TUNING_LIMITS[name]
        value = values.get(name, default)
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError('invalid assist parameter: ' + name)
        result[name] = value
    return result


DEFAULT_TUNING = validate_tuning()


def clamp(value, lo, hi):
    return min(hi, max(lo, value))


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def norm(a):
    return math.sqrt(dot(a, a))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def calibration(level, right_down):
    if not all(len(v) == 3 and 0.85 <= norm(v) <= 1.15 for v in (level, right_down)):
        raise ValueError('invalid stationary gravity')
    angle = math.acos(clamp(dot(level, right_down)/norm(level)/norm(right_down), -1, 1)) * RAD_TO_DEG
    if not 15 <= angle <= 45:
        raise ValueError('right-wing-down pose must differ by 15 to 45 degrees')
    # Gravity rotates oppositely to the body. Positive means right wing down.
    axis = cross(right_down, level)
    return [x/norm(level) for x in level], [x/norm(axis) for x in axis]


class IMU:
    def __init__(self):
        from machine import Pin, SoftI2C
        self.bus = SoftI2C(sda=Pin(4), scl=Pin(5), freq=400000, timeout=1500)
        self.address = 0x68
        self.raw = bytearray(14)
        if self.bus.readfrom_mem(self.address, 0x75, 1) != b'\x68':
            raise ValueError('MPU6050 identity mismatch')
        self.bus.writeto_mem(self.address, 0x6b, b'\x01')
        time.sleep_ms(50)
        # 100 Hz output, ~20 Hz gyro DLPF, ±1000 deg/s gyro, ±8 g accel.
        config = b'\x09\x04\x10\x10'
        self.bus.writeto_mem(self.address, 0x19, config)
        if self.bus.readfrom_mem(self.address, 0x19, 4) != config:
            raise ValueError('MPU6050 setup verification failed')
        time.sleep_ms(50)

    def read(self):
        self.bus.readfrom_mem_into(self.address, 0x3b, self.raw)
        ax, ay, az, _, gx, gy, gz = unpack_from('>hhhhhhh', self.raw)
        if max(abs(ax), abs(ay), abs(az), abs(gx), abs(gy), abs(gz)) >= 32700:
            raise ValueError('IMU saturated')
        return ((ax/ACCEL_LSB_PER_G, ay/ACCEL_LSB_PER_G, az/ACCEL_LSB_PER_G),
                (gx/GYRO_LSB_PER_DPS, gy/GYRO_LSB_PER_DPS, gz/GYRO_LSB_PER_DPS))

    def stationary(self, count=80):
        accel_sum = [0.0, 0.0, 0.0]
        gyro_sum = [0.0, 0.0, 0.0]
        gyro_square_sum = [0.0, 0.0, 0.0]
        first = None
        for _ in range(count):
            accel, gyro = self.read()
            if first is None:
                first = accel
            if not 0.84 < norm(accel) < 1.16 or norm(tuple(accel[i]-first[i] for i in range(3))) > 0.13:
                raise ValueError('keep butterfly still during calibration')
            for i in range(3):
                accel_sum[i] += accel[i]
                gyro_sum[i] += gyro[i]
                gyro_square_sum[i] += gyro[i] * gyro[i]
            time.sleep_ms(12)
        gravity = tuple(x/count for x in accel_sum)
        bias = tuple(x/count for x in gyro_sum)
        if norm(bias) > 20 or any(gyro_square_sum[i]/count-bias[i]**2 > 2.5**2 for i in range(3)):
            raise ValueError('gyroscope moved during calibration')
        return gravity, bias


class RollFilter:
    def __init__(self, level, axis, bias, initial):
        self.level, self.axis, self.bias = level, axis, bias
        self.roll = self.accel_angle(initial)
        self.rate = 0.0
        self.pitch_axis = cross(level, axis)
        self.pitch_rate = 0.0
        self.gravity_weight = 0.0

    def accel_angle(self, accel):
        numerator = dot(cross(accel, self.level), self.axis)
        denominator = dot(accel, self.level) - dot(accel, self.axis)*dot(self.level, self.axis)
        return math.atan2(numerator, denominator)*RAD_TO_DEG

    def update(self, accel, gyro, dt):
        rate = dot(gyro, self.axis) - dot(self.bias, self.axis)
        self.rate += min(1.0, dt*20)*(rate-self.rate)
        pitch_rate = dot(gyro, self.pitch_axis) - dot(self.bias, self.pitch_axis)
        self.pitch_rate += min(1.0, dt*20)*(pitch_rate-self.pitch_rate)
        projected = self.roll + rate*dt
        magnitude_error = abs(norm(accel) - 1.0)
        self.gravity_weight = 0.0
        if magnitude_error < 0.15 and abs(dot(accel, self.axis)) < 0.70:
            difference = (self.accel_angle(accel) - projected + 180) % 360 - 180
            magnitude_weight = clamp((0.15 - magnitude_error) / 0.11, 0.0, 1.0)
            innovation_weight = clamp((25.0 - abs(difference)) / 15.0, 0.0, 1.0)
            self.gravity_weight = magnitude_weight * innovation_weight
            projected += min(0.025, dt * 0.9) * self.gravity_weight * difference
        self.roll = (projected + 180) % 360 - 180


def correction(roll, rate, tuning=DEFAULT_TUNING):
    # Reduce support as the body recovers. Do not drive the opposite wing
    # until the actual roll has crossed, even if the rate extrapolates past zero.
    predicted = roll + tuning['lead_s'] * rate
    if abs(roll) >= 65 or roll * predicted < 0:
        return 0.0
    excess = abs(predicted) - tuning['deadband_deg']
    if excess <= 0:
        return 0.0
    delta = min(tuning['max_delta_deg'], excess * tuning['gain'])
    return delta if predicted > 0 else -delta


def ramp_delta(current, target, elapsed_ms, tuning=DEFAULT_TUNING):
    if target * current < 0:
        target = 0.0
    step = SLEW_DEG_PER_SECOND * clamp(elapsed_ms, 0, 80) / 1000
    limit = tuning['max_delta_deg']
    return clamp(current + clamp(target - current, -step, step), -limit, limit)


def shrink(angle, center, delta):
    # Move only toward center, without enlarging the original stroke.
    offset = angle - clamp(center, 0, 180)
    if abs(offset) < 1:
        return angle
    movement = min(int(delta*min(1.0, abs(offset)/40) + 0.5), int(abs(offset)), MAX_DELTA)
    return angle - movement if offset > 0 else angle + movement


class FlightLog:
    SIZE = 320  # 12.8 seconds at 25 Hz
    FIELDS = 12

    def __init__(self):
        self.data = array('h', bytes(2 * self.SIZE * self.FIELDS))
        self.count = 0
        self.started = None

    def add(self, now, roll, rate, pitch_rate, acceleration, *controls):
        if self.started is None:
            self.started = now
        offset = self.count % self.SIZE * self.FIELDS
        values = (time.ticks_diff(now, self.started) % 30000, int(roll*10),
                  int(rate*10), int(pitch_rate*10), int(acceleration*1000)) + controls
        for i, value in enumerate(values):
            self.data[offset+i] = int(clamp(value, -32768, 32767))
        self.count += 1

    def dump(self):
        print('time_mod_30s_ms,roll_deg_x10,roll_rate_dps_x10,nose_down_rate_dps_x10,accel_mg,throttle,roll_stick,pitch_stick,orig_left,orig_right,out_left,out_right')
        for i in range(max(0, self.count-self.SIZE), self.count):
            offset = i % self.SIZE * self.FIELDS
            print(','.join(str(self.data[offset+j]) for j in range(self.FIELDS)))


class Mixer:
    def __init__(self, plane, cfg, map_range):
        self.plane = plane
        self.map_range = map_range
        self.side = cfg['right_down_shrink']
        self.tuning = validate_tuning(cfg.get('tuning'))
        self.assist_engaged = False
        self.filter = None
        self.imu = None
        self.log = None
        self.log_at = None
        self.sample_at = None
        self.delta = 0.0
        self.accel_norm = 1.0
        self.fault = ''
        self.ready_for_throttle = False
        self.status_drops = 0
        self.left_pair = (90, 90)
        self.in_flight = False
        self.stop = True
        self.flight_locked = False
        try:
            level, axis = cfg['level'], cfg['axis']
            self.imu = IMU()
            actual, bias = self.imu.stationary()
            if dot(actual, level)/norm(actual) < 0.965:
                raise ValueError('power on in the calibrated level pose')
            self.filter = RollFilter(level, axis, bias, actual)
            self.log = FlightLog()
            print('BFLY READY', 'monitor' if self.side == 'off' else self.side)
            print('BFLY ASSIST V2')
        except Exception as exc:
            self.fault = str(exc)
            self.filter = None
            print('BFLY MANUAL', self.fault)

    def begin_pair(self):
        plane, now = self.plane, time.ticks_ms()
        radio = plane.ble
        if not radio.connected:
            self.ready_for_throttle = False
        elif radio.rc_thr < 20:
            self.ready_for_throttle = True
        self.stop = not self.ready_for_throttle or not radio.connected or (plane.fly_flag and radio.rc_thr < 20)
        airborne = bool(plane.fly_flag and not self.stop)
        if airborne and not self.in_flight:
            self.flight_locked = self.filter is None or abs(self.filter.roll) > 15 or abs(self.filter.rate) > 80
            self.delta = 0.0
            if self.log:
                self.log.started = None
                self.log.count = 0
                self.log_at = None
        self.in_flight = airborne
        self.assist_engaged = bool(self.filter and self.side != 'off' and airborne and not self.flight_locked
                                   and abs(radio.rc_rol - 100) <= 8 and abs(radio.rc_pit - 100) <= 12)
        if not self.assist_engaged:
            self.delta = 0.0
        if self.filter is None:
            return
        elapsed = 15 if self.sample_at is None else time.ticks_diff(now, self.sample_at)
        if 0 <= elapsed < 15:
            return
        self.sample_at = now
        try:
            accel, gyro = self.imu.read()
            self.accel_norm = norm(accel)
            if not 0 <= elapsed <= 80:
                if airborne:
                    self.flight_locked = True
                elif 0.86 <= self.accel_norm <= 1.14:
                    self.filter.roll = self.filter.accel_angle(accel)
                    self.filter.rate = 0.0
                    self.filter.pitch_rate = 0.0
            else:
                self.filter.update(accel, gyro, elapsed/1000)
            if abs(self.filter.roll) >= 65 and airborne:
                self.flight_locked = True
            if self.flight_locked or abs(self.filter.roll) >= 65:
                self.assist_engaged = False
            if self.assist_engaged:
                target = correction(self.filter.roll, self.filter.rate, self.tuning)
                self.delta = ramp_delta(self.delta, target, elapsed, self.tuning)
            else:
                self.delta = 0.0
        except Exception as exc:
            self.fault = str(exc)
            self.assist_engaged = False
            self.delta = 0.0
            self.filter = None

    def output(self, is_left, angle):
        if is_left:
            self.begin_pair()
        plane, radio = self.plane, self.plane.ble
        center = plane.left_middle_position if is_left else plane.right_middle_position
        if self.stop or not radio.connected or (plane.fly_flag and radio.rc_thr < 20):
            result = int(clamp(center, 0, 180))
        elif (self.assist_engaged and self.filter
              and abs(radio.rc_rol - 100) <= 8 and abs(radio.rc_pit - 100) <= 12):
            selected = self.side == ('left' if is_left else 'right')
            if self.delta < 0:
                selected = not selected
            trim = radio.rc_left_aux if is_left else radio.rc_right_aux
            pitch = self.map_range(radio.rc_pit, 0, 200, -15, 15)
            result = shrink(angle, center + trim + (pitch if is_left else -pitch), abs(self.delta)) if selected else angle
        else:
            result = angle
        if is_left:
            self.left_pair = (angle, result)
        elif self.log and self.in_flight and self.filter:
            now = time.ticks_ms()
            if self.log_at is None or time.ticks_diff(now, self.log_at) >= 40:
                self.log_at = now
                self.log.add(now, self.filter.roll, self.filter.rate, self.filter.pitch_rate, self.accel_norm, radio.rc_thr,
                             radio.rc_rol, radio.rc_pit, self.left_pair[0], angle, self.left_pair[1], result)
        return result


class ServoTap:
    def __init__(self, servo, mixer, is_left):
        self.servo = servo
        self.mixer = mixer
        self.is_left = is_left
        self.write = servo.write_angle

    def write_angle(self, angle):
        try:
            result = self.mixer.output(self.is_left, angle)
        except Exception as exc:
            self.mixer.fault = str(exc)
            self.mixer.filter = None
            self.mixer.log = None
            radio, plane = self.mixer.plane.ble, self.mixer.plane
            result = angle if radio.connected and self.mixer.ready_for_throttle and radio.rc_thr >= 20 else (
                plane.left_middle_position if self.is_left else plane.right_middle_position)
        return self.write(result)


def install_hook(cfg):
    import Kang_Flyer_Ornithopter as flight
    level, axis = cfg['level'], cfg['axis']
    if (cfg.get('version') != 1 or cfg['right_down_shrink'] not in ('off', 'left', 'right')
            or len(level) != 3 or len(axis) != 3
            or not 0.98 <= norm(level) <= 1.02 or not 0.98 <= norm(axis) <= 1.02
            or not abs(dot(level, axis)) < 0.03):
        raise ValueError('invalid saved calibration')
    validate_tuning(cfg.get('tuning'))
    original = flight.Ornithopter
    if getattr(original, '_bfly_v1', False):
        return

    class Assisted(original):
        _bfly_v1 = True

        def fly_loop(self):
            left, right = self.servo_left, self.servo_right
            self.bfly = Mixer(self, cfg, flight.map_range)
            self.servo_left = ServoTap(left, self.bfly, True)
            self.servo_right = ServoTap(right, self.bfly, False)
            radio = self.ble
            send_status = radio.send_status
            mixer = self.bfly
            last_drop = None

            def send_status_guarded(battery, status1, status2, status3):
                nonlocal last_drop
                now = time.ticks_ms()
                if last_drop is not None and time.ticks_diff(now, last_drop) < 250:
                    return
                last_drop = None
                try:
                    return send_status(battery, status1, status2, status3)
                except OSError as exc:
                    if not exc.args or exc.args[0] != ENOMEM:
                        raise
                    # Pause BLE status notifications briefly so control can keep running.
                    last_drop = now
                    mixer.status_drops += 1

            try:
                radio.send_status = send_status_guarded
                return original.fly_loop(self)
            finally:
                self.servo_left = left
                self.servo_right = right
                left.write_angle(self.left_middle_position)
                right.write_angle(self.right_middle_position)
                radio.send_status = send_status

    flight.Ornithopter = Assisted

