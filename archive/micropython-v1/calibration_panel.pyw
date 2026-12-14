"""USB calibration and IMU preview for the Butterfly roll add-on."""
import json
import math
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk

import bfly_roll as roll
import install

POSES = (
    ('平放机身', '让左右翼根等高。机身保持静止，再点击采集。'),
    ('右翼降低', '只绕机头到机尾这条轴转动。让右翼降低约 25°，保持住再点击采集。'),
    ('左翼降低', '换另一侧，让左翼降低约 25°，机头俯仰保持不变。'),
    ('恢复平放', '回到第一次采集的位置。保持静止，点击写入。'),
)


def gravity_angle(reference, accel):
    cosine = roll.dot(reference, accel) / roll.norm(reference) / roll.norm(accel)
    return math.degrees(math.acos(roll.clamp(cosine, -1, 1)))


class Calibration:
    def __init__(self):
        self.step = 0
        self.level = None
        self.filter = None
        self.bias = (0, 0, 0)

    def capture(self, gravity, bias):
        if self.step == 0:
            self.level, self.bias = gravity, bias
        elif self.step == 1:
            if not 15 <= gravity_angle(self.level, gravity) <= 45:
                raise ValueError('右翼倾角需在 15° 到 45° 之间。建议约 25°，摆稳后再采集。')
            level, axis = roll.calibration(self.level, gravity)
            self.filter = roll.RollFilter(level, axis, self.bias, level)
        elif self.step == 2:
            angle = self.filter.accel_angle(gravity)
            if not -45 <= angle <= -15 or abs(roll.dot(gravity, self.filter.axis)) > 0.15:
                raise ValueError(f'左翼复核读数 {angle:+.1f}°。请降低左翼约 25°，保持机头角度，再采集。')
        elif gravity_angle(self.level, gravity) > 7:
            raise ValueError('机身还没有回到第一次采集的平放角度。摆平后再点击写入。')
        self.step += 1

    def reading(self, accel, gyro):
        movement = roll.norm(tuple(a - b for a, b in zip(gyro, self.bias)))
        if not 0.84 < roll.norm(accel) < 1.16:
            return None, False, movement
        if self.filter:
            return self.filter.accel_angle(accel), True, movement
        return gravity_angle(self.level, accel) if self.level is not None else None, False, movement


def serial_session(port, requests, events):
    def emit(kind, value=None):
        events.put((kind, value))

    result = 'idle'
    try:
        with install.Board(port) as board:
            try:
                board.verify_device()
                original = board.require_known_boot()
                names = board.files()
                previous_config = board.read_file(install.CONFIG) if original != install.ORIGINAL_BOOT and 'bfly_config.json' in names else None
                module = (install.PACKAGE / 'bfly_roll.py').read_bytes()
                if ('bfly_roll.py' not in names
                        or board.file_hash(install.MODULE) != install.hashlib.sha256(module).hexdigest()):
                    board.write_file(install.MODULE, module)
                board.exec('import bfly_roll, json; _panel_imu = bfly_roll.IMU()')
                calibration = Calibration()
                emit('ready')
                while True:
                    try:
                        request = requests.get(timeout=0.13)
                    except Empty:
                        accel, gyro = json.loads(board.exec('print(json.dumps(_panel_imu.read()))'))
                        emit('reading', calibration.reading(accel, gyro))
                        continue
                    if request == 'stop':
                        break
                    if request == 'restore':
                        emit('message', '正在恢复原飞控并重启…')
                        board.write_file(install.BOOT, install.ORIGINAL_BOOT)
                        result = 'restored'
                        break
                    if request == 'reset':
                        calibration = Calibration()
                        emit('step', 0)
                        continue
                    emit('message', '正在采集，请保持机身静止…')
                    try:
                        gravity, bias = json.loads(board.exec('print(json.dumps(_panel_imu.stationary()))'))
                        calibration.capture(gravity, bias)
                    except ValueError as error:
                        emit('retry', str(error))
                        continue
                    except RuntimeError as error:
                        if 'during calibration' not in str(error):
                            raise
                        emit('retry', '采集时检测到晃动。把机身摆稳，再点一次。')
                        continue
                    if calibration.step < len(POSES):
                        emit('step', calibration.step)
                        continue
                    emit('message', '正在保存校准、校验写入并重启…')
                    config = {'version': 1, 'level': calibration.filter.level,
                              'axis': calibration.filter.axis, 'right_down_shrink': 'off'}
                    board.write_file(install.CONFIG, json.dumps(config).encode('ascii'))
                    board.write_file(install.BOOT, install.NEW_BOOT)
                    result = 'installed'
                    break
            finally:
                startup = board.restart()
        if result == 'installed' and 'BFLY READY monitor' not in startup:
            emit('message', '未确认监测模式启动，正在恢复原飞控…')
            with install.Board(port) as recovery:
                try:
                    recovery.require_known_boot()
                    if previous_config is not None:
                        recovery.write_file(install.CONFIG, previous_config)
                    recovery.write_file(install.BOOT, original)
                finally:
                    recovery.restart()
            raise RuntimeError('未确认监测模式启动，已还原本次操作前的启动脚本。' + ('\n' + startup[-180:] if startup else ''))
        emit('done', result)
    except Exception as error:
        emit('error', str(error))


class Panel:
    def __init__(self, root):
        self.root = root
        self.requests = Queue()
        self.events = Queue()
        self.worker = None
        self.closing = False
        self.step = 0
        root.title('仿生蝴蝶 · 飞控校准')
        root.geometry('760x580')
        root.minsize(740, 550)
        root.configure(bg='#edf3f2')
        root.protocol('WM_DELETE_WINDOW', self.close)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('TButton', padding=(15, 8), font=('Microsoft YaHei UI', 10))
        style.configure('Primary.TButton', background='#086a5c', foreground='white')
        style.map('Primary.TButton', background=[('disabled', '#bac8c4'), ('active', '#055246')],
                  foreground=[('disabled', '#425b56')])
        body = tk.Frame(root, bg='#edf3f2', padx=26, pady=20)
        body.pack(fill='both', expand=True)
        self.label(body, '飞控校准', 23, '#102e2a', bold=True).pack(anchor='w')
        self.device = self.label(body, 'COM7 · ESP32-C3', 10, '#426661')
        self.device.pack(anchor='w', pady=(3, 14))
        card = tk.Frame(body, bg='#102e2a')
        card.pack(fill='x')
        self.canvas = tk.Canvas(card, bg='#102e2a', height=163, highlightthickness=0)
        self.canvas.pack(fill='x')
        self.canvas.bind('<Configure>', lambda _event: self.draw(None, False))
        self.rate = self.label(card, 'MPU6050 · 等待读数', 10, '#bbd8d1', bg='#102e2a')
        self.rate.pack(pady=(0, 10))
        self.progress = ttk.Progressbar(body, maximum=len(POSES))
        self.progress.pack(fill='x', pady=(17, 9))
        self.heading = self.label(body, '连接飞控', 15, '#102e2a', bold=True)
        self.heading.pack(anchor='w')
        self.hint = self.label(body, '保持舵机断开，用 USB 连接飞控。', 11, '#294a44', wrap=600)
        self.hint.pack(anchor='w', pady=(5, 5))
        self.message = self.label(body, '', 10, '#086a5c', wrap=605)
        self.message.pack(anchor='w', fill='x', pady=(0, 9))
        actions = tk.Frame(body, bg='#edf3f2')
        actions.pack(fill='x', side='bottom', before=self.progress)
        self.capture_button = ttk.Button(actions, text='采集当前姿态', style='Primary.TButton', command=lambda: self.send('capture'))
        self.capture_button.pack(side='left')
        self.reset_button = ttk.Button(actions, text='重新采集', command=lambda: self.send('reset'))
        self.reset_button.pack(side='left', padx=8)
        self.restore_button = ttk.Button(actions, text='恢复原飞控', command=lambda: self.send('restore'))
        self.restore_button.pack(side='right')
        self.connect_button = ttk.Button(actions, text='连接 COM7', command=self.connect)
        self.connect_button.pack(side='right', padx=7)
        self.enable(False)
        root.after(50, self.poll)
        root.after(250, self.connect)

    @staticmethod
    def label(parent, text, size, color, bg='#edf3f2', bold=False, wrap=0):
        return tk.Label(parent, text=text, fg=color, bg=bg, font=('Microsoft YaHei UI', size, 'bold' if bold else 'normal'),
                        justify='left', anchor='w', wraplength=wrap)

    def enable(self, active):
        for button in (self.capture_button, self.reset_button, self.restore_button):
            button.configure(state='normal' if active else 'disabled')

    def connect(self):
        if self.worker is not None:
            return
        self.connect_button.configure(state='disabled')
        self.enable(False)
        self.device.configure(text='COM7 · 正在核对飞控和读取 MPU6050')
        self.message.configure(text='')
        self.worker = Thread(target=serial_session, args=('COM7', self.requests, self.events), daemon=True)
        self.worker.start()

    def send(self, request):
        self.enable(False)
        self.requests.put(request)

    def show_step(self, step):
        self.step = step
        self.progress.configure(value=step)
        title, hint = POSES[step]
        self.heading.configure(text=f'{step + 1} / {len(POSES)}   {title}')
        self.hint.configure(text=hint)
        self.message.configure(text='')
        self.capture_button.configure(text='校验并写入防翻程序' if step == 3 else '采集当前姿态')
        self.enable(True)

    def draw(self, angle, signed):
        canvas = self.canvas
        canvas.delete('all')
        width = canvas.winfo_width()
        center = width / 2
        canvas.create_line(center-118, 78, center+118, 78, fill='#84a69f', dash=(4, 5))
        if angle is not None and signed:
            rad = math.radians(angle)
            dx, dy = 110*math.cos(rad), 110*math.sin(rad)
            canvas.create_line(center-dx, 78-dy, center+dx, 78+dy, width=5, fill='#84e6cc', capstyle='round')
        canvas.create_oval(center-6, 72, center+6, 84, outline='', fill='#e6f8f2')
        text = '—' if angle is None else f'{angle:+.1f}°' if signed else f'{angle:.1f}°'
        label = '等待水平采样' if angle is None else '相对平放夹角' if not signed else '右翼低' if angle > 3 else '左翼低' if angle < -3 else '接近水平'
        canvas.create_text(center, 25, text=text, fill='#e6f8f2', font=('Segoe UI', 23, 'bold'))
        canvas.create_text(center, 145, text=label, fill='#bbd8d1', font=('Microsoft YaHei UI', 10))
        canvas.create_text(54, 78, text='左翼', fill='#bbd8d1', font=('Microsoft YaHei UI', 10))
        canvas.create_text(width-54, 78, text='右翼', fill='#bbd8d1', font=('Microsoft YaHei UI', 10))

    def poll(self):
        while True:
            try:
                event, value = self.events.get_nowait()
            except Empty:
                break
            if event == 'reading':
                angle, signed, speed = value
                self.draw(angle, signed)
                self.rate.configure(text=f'MPU6050 实时读数   ·   角速度大小 {speed:.1f} °/s')
            elif event == 'ready':
                self.root.title('仿生蝴蝶 · COM7 已连接 · 采集校准')
                self.device.configure(text='COM7 · ESP32-C3 已核对 · MPU6050 已连接')
                self.show_step(0)
            elif event == 'step':
                self.show_step(value)
            elif event == 'message':
                self.message.configure(text=value)
            elif event == 'retry':
                self.message.configure(text=value)
                self.enable(True)
            else:
                self.worker = None
                self.requests = Queue()
                self.enable(False)
                self.connect_button.configure(state='normal')
                self.rate.configure(text='串口已释放')
                if event == 'error':
                    self.root.title('仿生蝴蝶 · COM7 操作中止')
                    self.device.configure(text='COM7 · 操作中止')
                    self.message.configure(text=value)
                elif value == 'installed':
                    self.root.title('仿生蝴蝶 · 安装成功 · 监测模式')
                    self.progress.configure(value=len(POSES))
                    self.heading.configure(text='安装成功 · 监测模式')
                    self.hint.configure(text='已确认飞控重启。可以用原手机 App 检查蓝牙连接。')
                    self.message.configure(text='已校验写入。当前记录横滚数据，防翻补偿关闭。')
                    self.device.configure(text='COM7 · 已收到 BFLY READY monitor')
                elif value == 'restored':
                    self.progress.configure(value=0)
                    self.heading.configure(text='原飞控已恢复')
                    self.hint.configure(text='已还原原启动脚本。')
                    self.message.configure(text='')
        if self.closing and self.worker is None:
            self.root.destroy()
            return
        self.root.after(50, self.poll)

    def close(self):
        self.closing = True
        if self.worker is None:
            self.root.destroy()
            return
        self.send('stop')
        self.message.configure(text='正在完成串口操作并让飞控重启…')


if __name__ == '__main__':
    root = tk.Tk()
    Panel(root)
    root.mainloop()

