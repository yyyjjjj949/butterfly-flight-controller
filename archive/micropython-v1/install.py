"""Windows serial installer and log reader for the Butterfly roll add-on."""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    raise SystemExit('缺少 pyserial。用当前 Python 运行 python -m pip install pyserial 后重试。')

PACKAGE = Path(__file__).resolve().parent
EXPECTED_USB = (0x303A, 0x1001)
BOOT = '/boot.py'
CONFIG = '/bfly_config.json'
MODULE = '/bfly_roll.py'
ORIGINAL_BOOT = (PACKAGE/'original_boot.py').read_bytes().lstrip(b'\xef\xbb\xbf').replace(b'\r\n', b'\n')
NEW_BOOT = ORIGINAL_BOOT + b'\n' + (PACKAGE/'boot_addon.py').read_bytes()
FINGERPRINT = json.loads((PACKAGE/'firmware_identity.json').read_text(encoding='utf-8'))


class Board:
    def __init__(self, port):
        self.port = port
        self.link = serial.Serial(port=None, baudrate=115200, timeout=0.12, write_timeout=5)
        self.link.dtr = False
        self.link.rts = False
        self.raw = False

    def __enter__(self):
        ports = {item.device.upper(): item for item in list_ports.comports()}
        match = ports.get(self.port.upper())
        if match is None:
            raise RuntimeError(f'{self.port} 未连接。请接 USB 并关闭占用串口的工具。')
        if (match.vid, match.pid) != EXPECTED_USB:
            raise RuntimeError(f'{self.port} 的 USB 标识不符合这块 ESP32-C3。')
        self.link.port = match.device
        try:
            self.link.open()
            self.link.reset_input_buffer()
            self.link.write(b'\r\x03\x03')
            time.sleep(0.3)
            self.link.reset_input_buffer()
            self.link.write(b'\x01')
            self.receive(b'raw REPL; CTRL-B to exit\r\n>', 6)
            self.raw = True
            return self
        except BaseException:
            if self.link.is_open:
                self.link.close()
            raise

    def receive(self, suffix, seconds):
        until = time.monotonic() + seconds
        buf = bytearray()
        if len(suffix) == 1:
            while time.monotonic() < until:
                ch = self.link.read_until(suffix, size=65536)
                buf.extend(ch)
                if buf.endswith(suffix):
                    return bytes(buf[:-len(suffix)])
        else:
            while time.monotonic() < until:
                buf.extend(self.link.read(1))
                if buf.endswith(suffix):
                    return bytes(buf[:-len(suffix)])
        raise TimeoutError(f'串口没有返回完整响应。最后接收 {bytes(buf[-160:])!r}')

    def exec(self, source, timeout=8):
        data = source.encode('ascii')
        for start in range(0, len(data), 192):
            self.link.write(data[start:start+192])
            time.sleep(0.01)
        self.link.write(b'\x04')
        if self.receive(b'OK', 5):
            raise RuntimeError('REPL 返回了意外数据。')
        result = self.receive(b'\x04', timeout)
        error = self.receive(b'\x04', 5)
        self.receive(b'>', 3)
        if error.strip():
            raise RuntimeError(error.decode('utf-8', errors='replace').strip())
        return result.decode('utf-8', errors='replace').strip()

    def restart(self):
        if self.raw:
            self.link.write(b'\x02')
            self.receive(b'>>> ', 5)
            self.raw = False
        self.link.write(b'\x04')
        until = time.monotonic() + 5
        captured = bytearray()
        while time.monotonic() < until:
            captured.extend(self.link.read(self.link.in_waiting or 1))
        return captured.decode('utf-8', errors='replace').strip()

    def __exit__(self, exc_type, exc, tb):
        if self.link.is_open:
            try:
                if self.raw:
                    self.link.write(b'\x02')
            finally:
                self.link.close()

    def read_file(self, path):
        answer = self.exec(f'import binascii\nwith open({path!r}, "rb") as f:\n print(binascii.hexlify(f.read()).decode())')
        return bytes.fromhex(answer)

    def files(self):
        return json.loads(self.exec('import os,json;print(json.dumps(os.listdir("/")))'))

    def write_file(self, path, payload):
        temp_path = path + '.new'
        self.exec(f'with open({temp_path!r}, "wb") as f:\n pass')
        for start in range(0, len(payload), 256):
            part = payload[start:start+256].hex()
            self.exec(f'import binascii\nwith open({temp_path!r}, "ab") as f:\n f.write(binascii.unhexlify({part!r}))')
        expected = hashlib.sha256(payload).hexdigest()
        if self.file_hash(temp_path) != expected:
            raise RuntimeError(f'{path} 上传校验失败。')
        self.exec(f'import os;os.rename({temp_path!r},{path!r})')
        if self.file_hash(path) != expected:
            raise RuntimeError(f'{path} 保存校验失败。')

    def file_hash(self, path):
        return self.exec(f'import binascii,hashlib\nwith open({path!r}, "rb") as f:\n print(binascii.hexlify(hashlib.sha256(f.read()).digest()).decode())')

    def verify_device(self):
        version = self.exec('import os; print(os.uname().machine)')
        if 'ESP32C3' not in version.upper():
            raise RuntimeError('串口连接的芯片不是预期的 ESP32-C3。')
        start = FINGERPRINT['start']
        size = FINGERPRINT['size']
        digest = self.exec(f'''import binascii,esp,hashlib
_image_hash = hashlib.sha256()
_image_buf = bytearray(1024)
for _offset in range({start}, {start+size}, 1024):
 if {start+size}-_offset < 1024:
  _image_buf = bytearray({start+size}-_offset)
 esp.flash_read(_offset, _image_buf)
 _image_hash.update(_image_buf)
print(binascii.hexlify(_image_hash.digest()).decode())
del _image_buf, _image_hash, _offset
''', timeout=30)
        if digest != FINGERPRINT['sha256']:
            raise RuntimeError('板上程序与备份的版本不同，请先核对实际设备。')
        print('板上程序版本已通过核对。')

    def require_known_boot(self):
        content = self.read_file(BOOT).replace(b'\r\n', b'\n')
        if content not in (ORIGINAL_BOOT, NEW_BOOT.replace(b'\r\n', b'\n')):
            raise RuntimeError('发现自定义 boot.py，已保留它。请先合并或备份启动脚本。')
        return content


def settled_pose(board, prompt):
    input(prompt + '。保持不动并按回车。')
    return json.loads(board.exec('print(json.dumps(_setup_imu.stationary()[0]))'))


def setup(board):
    board.verify_device()
    old_boot = board.require_known_boot()
    names = board.files()
    if old_boot == ORIGINAL_BOOT and 'bfly_config.json' in names:
        # Restores may leave package files for later reinstall; their contents are validated at boot.
        print('将重新采集姿态校准。')
    board.write_file(MODULE, (PACKAGE/'bfly_roll.py').read_bytes())
    print(board.exec('import bfly_roll, json; _setup_imu = bfly_roll.IMU(); print("MPU6050 ready")'))
    level = settled_pose(board, '把机身摆在平飞姿态，左右翼根等高')
    down = settled_pose(board, '只绕机头到机尾这根轴转动，让右翼降低约 25°')
    result = board.exec(f'''_setup_level, _setup_axis = bfly_roll.calibration({level!r}, {down!r})
_setup_filter = bfly_roll.RollFilter(_setup_level, _setup_axis, (0,0,0), _setup_level)
print(json.dumps([_setup_level, _setup_axis]))
''')
    reference, axis = json.loads(result)
    other_side = settled_pose(board, '换成左翼降低约 25°，机头俯仰角保持不变')
    angle = float(board.exec(f'print(_setup_filter.accel_angle({other_side!r}))'))
    if not -45 <= angle <= -15:
        raise RuntimeError(f'左右姿态没有通过复核，左低角度读数为 {angle:.1f}°。')
    settled_pose(board, '恢复平飞姿态，准备重启')
    config = {'version': 1, 'level': reference, 'axis': axis, 'right_down_shrink': 'off'}
    board.write_file(CONFIG, json.dumps(config).encode('ascii'))
    board.write_file(BOOT, NEW_BOOT)
    print('已安装监测模式。完成支架试验后可启用横滚补偿。')


def set_mode(board, side):
    board.verify_device()
    if board.require_known_boot() == ORIGINAL_BOOT:
        raise RuntimeError('请先运行安装和校准。')
    config = json.loads(board.read_file(CONFIG))
    config['right_down_shrink'] = side
    board.write_file(CONFIG, json.dumps(config).encode('ascii'))
    if side != 'off':
        print('请先在系留台架确认补偿方向。若机身越翻越快，立即收油，切回只记录。')
    print(f'保存补偿模式 {side}。')


def flight_log(board):
    data = board.exec('print("BFLY_STATE", plane.bfly.fault, plane.bfly.side); plane.bfly.log.dump() if plane.bfly.log else print("NO_LOG")', timeout=22)
    lines = data.splitlines()
    if len(lines) < 3 or 'time_mod_30s_ms,' not in lines[1]:
        raise RuntimeError('没有可导出的有效起飞记录。' + data)
    path = PACKAGE/f'flight-{datetime.now():%Y%m%d-%H%M%S}.csv'
    path.write_text('\n'.join(lines[1:])+'\n', encoding='utf-8')
    print(lines[0])
    print(f'{len(lines)-2} 行飞行记录已写入 {path}')


def main():
    parser = argparse.ArgumentParser(description='蝶翼防翻 v1 安装和飞行记录')
    parser.add_argument('operation', nargs='?', choices=('setup','left','right','off','restore','log'))
    parser.add_argument('--port', default='COM7')
    options = parser.parse_args()
    operation = options.operation
    if operation is None:
        print('1 安装并校准　2 右低时缩小左翼扑幅　3 右低时缩小右翼扑幅　4 只记录　5 恢复原程序　6 导出日志')
        operation = {'1':'setup','2':'left','3':'right','4':'off','5':'restore','6':'log'}.get(input('选择操作：').strip())
        if operation is None:
            return 0
    print('请先落地，断开手机遥控。安装、校准或切换模式时请断开舵机供电。重启时机身应平放。')
    if input('准备好后输入 Y，其他键退出：').strip().lower() != 'y':
        return 0
    with Board(options.port) as board:
        try:
            if operation == 'setup':
                setup(board)
            elif operation in ('left','right','off'):
                set_mode(board, operation)
            elif operation == 'restore':
                board.verify_device()
                board.require_known_boot()
                board.write_file(BOOT, ORIGINAL_BOOT)
                print('已恢复原启动脚本。附加文件仍在，原程序启动时不会加载它们。')
            else:
                flight_log(board)
        finally:
            startup = board.restart()
            if startup:
                print(startup)
    expected_mode = {'setup':'monitor', 'off':'monitor', 'left':'left', 'right':'right'}.get(operation)
    if expected_mode and f'BFLY READY {expected_mode}' not in startup:
        print('未验证到所选模式启动。请检查启动输出，或选择恢复原程序。')
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as error:
        print(f'操作中止。{error}')
        sys.exit(1)

