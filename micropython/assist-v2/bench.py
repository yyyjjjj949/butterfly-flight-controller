"""Serial bench session. The original flight loop is paused while attached."""
import inspect
import json
from pathlib import Path

import bfly_roll as assist


def available_ports():
    from serial.tools import list_ports
    return [item.device for item in list_ports.comports() if (item.vid, item.pid) == (0x303A, 0x1001)]


class USBSession:
    def __init__(self, port):
        import install
        self.install = install
        self.board = install.Board(port)
        self.poses = []

    def __enter__(self):
        self.board.__enter__()
        try:
            self.board.verify_device()
            self.boot = self.board.require_known_boot()
            code = ('import json, time\nfrom struct import unpack_from\n'
                    f'ACCEL_LSB_PER_G = {assist.ACCEL_LSB_PER_G}\n'
                    f'GYRO_LSB_PER_DPS = {assist.GYRO_LSB_PER_DPS}\n' +
                    '\n'.join(inspect.getsource(fun) for fun in (assist.dot, assist.norm, assist.IMU)) +
                    '\nimport math\nimu = IMU()\nstarted = time.ticks_ms()\n'
                    'def sample():\n return time.ticks_diff(time.ticks_ms(), started), imu.read()\n')
            self.board.exec(f'_desk = {{}}\nexec({ascii(code)}, _desk)')
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        try:
            self.startup = self.board.restart()
        finally:
            self.board.__exit__(None, None, None)

    def samples(self):
        return json.loads(self.board.exec('import json,time\n_rows = []\nfor _i in range(4):\n _rows.append(_desk["sample"]())\n time.sleep_ms(20)\nprint(json.dumps(_rows))'))

    def capture(self):
        gravity, bias = json.loads(self.board.exec('print(_desk["json"].dumps(_desk["imu"].stationary()))'))
        poses = self.poses + [(gravity, bias)]
        if len(poses) >= 2:
            level, axis = assist.calibration(poses[0][0], poses[1][0])
            filt = assist.RollFilter(level, axis, poses[0][1], gravity)
            if len(poses) == 3 and not -45 <= filt.roll <= -15:
                raise ValueError(f'左翼降低时读数为 {filt.roll:+.1f}°，请重新摆放再采集。')
            if len(poses) == 4 and (abs(filt.roll) > 5 or assist.dot(gravity, level) / assist.norm(gravity) < 0.985):
                raise ValueError('请先恢复水平并保持静止，再采集。')
        self.poses = poses
        return poses

    def flight_log(self, path):
        output = self.board.exec('_log = getattr(getattr(globals().get("plane"), "bfly", None), "log", None)\n_log.dump() if _log else print("NO_LOG")', timeout=25)
        if not output.startswith('time_mod_30s_ms,') or len(output.splitlines()) < 2:
            raise ValueError('板上没有可导出的台架记录。')
        Path(path).write_text(output + '\n', encoding='utf-8')

    def install_monitor(self, tuning):
        if len(self.poses) != 4:
            raise ValueError('请先完成四个姿态的校准。')
        level, axis = assist.calibration(self.poses[0][0], self.poses[1][0])
        config = {'version': 1, 'level': level, 'axis': axis,
                  'right_down_shrink': 'off', 'tuning': assist.validate_tuning(tuning)}
        api, board = self.install, self.board
        names = board.files()
        previous = {name: board.read_file(name) for name in (api.MODULE, api.CONFIG) if name[1:] in names}
        try:
            board.write_file(api.CONFIG, json.dumps(config).encode('ascii'))
            board.write_file(api.MODULE, (api.PACKAGE / 'bfly_roll.py').read_bytes())
            board.write_file(api.BOOT, api.NEW_BOOT)
        except Exception as error:
            # Files that did not previously exist can remain inactive with the original boot.
            try:
                for name, data in previous.items():
                    board.write_file(name, data)
                board.write_file(api.BOOT, self.boot)
            except Exception as recovery:
                raise RuntimeError(f'安装失败，串口恢复未完成：{recovery}') from error
            raise
        return 'monitor'

    def save_tuning(self, tuning, side):
        api, board = self.install, self.board
        if self.boot != api.NEW_BOOT:
            raise ValueError('请先安装并校准 v2。')
        import hashlib
        expected = hashlib.sha256((api.PACKAGE / 'bfly_roll.py').read_bytes()).hexdigest()
        if board.file_hash(api.MODULE) != expected:
            raise ValueError('板上的辅助程序与这个 v2 包不一致，请先安装 v2。')
        previous = board.read_file(api.CONFIG)
        config = json.loads(previous)
        if side not in ('off', 'left', 'right'):
            raise ValueError('未知补偿方向。')
        config.update(tuning=assist.validate_tuning(tuning), right_down_shrink=side)
        try:
            board.write_file(api.CONFIG, json.dumps(config).encode('ascii'))
        except Exception as error:
            try:
                board.write_file(api.CONFIG, previous)
            except Exception as recovery:
                raise RuntimeError(f'保存失败，旧配置恢复未完成：{recovery}') from error
            raise
        return 'monitor' if side == 'off' else side
