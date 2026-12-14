"""Desktop replay of measured attitude through the shared assist calculation."""
import csv
import math
from collections import namedtuple

from bfly_roll import correction, ramp_delta, shrink, validate_tuning

Point = namedtuple('Point', 'ms roll rate acceleration throttle roll_stick pitch_stick original_left original_right actual_left actual_right')
COLUMNS = ('time_mod_30s_ms', 'roll_deg_x10', 'roll_rate_dps_x10', 'accel_mg', 'throttle',
           'roll_stick', 'pitch_stick', 'orig_left', 'orig_right', 'out_left', 'out_right')


def load_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as file:
        rows = csv.DictReader(file)
        if not set(COLUMNS).issubset(rows.fieldnames or ()):
            raise ValueError('请选择飞控导出的台架 CSV（缺少必要列）。')
        points, last, elapsed = [], None, 0
        for row in rows:
            t, roll, rate, acc, *controls = (int(row[k]) for k in COLUMNS)
            if not 0 <= t < 30000:
                raise ValueError('时间戳超出飞控日志范围。')
            if last is not None:
                elapsed += (t - last) % 30000
            points.append(Point(elapsed, roll / 10, rate / 10, acc / 1000, *controls))
            last = t
    if not points:
        raise ValueError('CSV 里没有采样点。')
    return points


def preview(points, tuning, side):
    """Preview signed control and approximate per-wing extra movement.

    Stock trim and center are not in the CSV. Use 90 degrees for the
    illustrative per-wing values. Logged commands remain the actual data.
    """
    tuning = validate_tuning(tuning)
    current, last = 0.0, None
    result = []
    for point in points:
        dt = 40 if last is None else point.ms - last
        last = point.ms
        valid = (point.throttle >= 20 and abs(point.roll_stick - 100) <= 8
                 and abs(point.pitch_stick - 100) <= 12 and abs(point.roll) < 65)
        current = (ramp_delta(current, correction(point.roll, point.rate, tuning), dt, tuning)
                   if valid and 0 < dt <= 80 else 0.0)
        left = right = 0
        if side in ('left', 'right') and current:
            select_left = (side == 'left') == (current > 0)
            if select_left:
                left = shrink(point.original_left, 90, abs(current)) - point.original_left
            else:
                right = shrink(point.original_right, 90, abs(current)) - point.original_right
        result.append((current, left, right))
    return result


def metrics(points):
    n = len(points)
    return (max(abs(p.roll) for p in points), math.sqrt(sum(p.roll ** 2 for p in points) / n),
            sum(not 0.85 <= p.acceleration <= 1.15 for p in points) / n)
