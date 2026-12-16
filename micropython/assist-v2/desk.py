import ctypes
import math
import sys
import queue
import tkinter as tk
from collections import deque
from pathlib import Path
from threading import Thread
from tkinter import filedialog, messagebox, ttk

import bench
import bfly_roll as assist
import replay

HERE = Path(__file__).resolve().parent
BG, PANEL, INK, MUTED = '#101724', '#182336', '#edf3fc', '#a9bdd9'
CYAN, TEAL, AMBER, GRID = '#65bcff', '#64e4c2', '#ffd58d', '#33445e'
POSES = ('平放机身', '右翼降低约 25°', '左翼降低约 25°', '恢复水平')
LABELS = ('倾斜死区 (°)', '补偿增益', '角速度预判 (秒)', '最大补偿 (°)')
MODES = {'只记录': 'off', '右翼低时缩左翼': 'left', '右翼低时缩右翼': 'right'}


def usb_worker(port, incoming, outgoing):
    def publish(event, value=None):
        outgoing.put((event, value))

    expected = None
    try:
        with bench.USBSession(port) as session:
            publish('ready')
            while True:
                try:
                    command, args = incoming.get_nowait()
                except queue.Empty:
                    publish('samples', session.samples())
                    continue
                try:
                    if command == 'close':
                        break
                    if command == 'pose':
                        publish('pose', session.capture())
                    elif command == 'restart_poses':
                        session.poses.clear()
                        publish('pose', [])
                    elif command == 'log':
                        session.flight_log(*args)
                        publish('log', args[0])
                    elif command == 'install':
                        expected = session.install_monitor(*args)
                        break
                    elif command == 'save':
                        expected = session.save_tuning(*args)
                        break
                except (ValueError, RuntimeError) as error:
                    publish('request_error', str(error))
        if expected and (f'BFLY READY {expected}' not in session.startup or 'BFLY ASSIST V2' not in session.startup):
            raise RuntimeError(f'文件已写入，启动未确认。串口返回：{session.startup[-400:]}')
        if expected:
            publish('done', f'v2 已启动 · {expected}')
        elif 'BLE广播已启动' in session.startup or 'BFLY READY' in session.startup:
            publish('done', 'USB 已释放，收到飞控启动消息。')
        else:
            publish('done', 'USB 已释放，已发送重启。')
    except Exception as error:
        publish('done', f'USB 操作结束 · {error}')


class Desk:
    def __init__(self, root):
        self.root = root
        scale = float(root.tk.call('tk', 'scaling'))
        root.tk.call('tk', 'scaling', min(scale, 1.40))
        root.title('蝶翼实验台 · 姿态辅助 v2')
        root.geometry('1160x760')
        root.minsize(1000, 715)
        root.configure(bg=BG)
        self.requests, self.events = queue.Queue(), queue.Queue()
        self.worker = None
        self.connected = self.pending = self.closing = False
        self.points = []
        self.live = deque(maxlen=500)
        self.filtered = self.last = None
        self.poses = []
        self.mode = tk.StringVar(value='只记录')
        self.port = tk.StringVar(value='COM9')
        self.status = tk.StringVar(value='离线 · 可以回放随包附带的台架数据')
        self.source = tk.StringVar(value='台架回放')
        self.metrics = tk.StringVar()
        self.pose_text = tk.StringVar(value='连接 USB 后可采集校准姿态')
        self.values = {k: tk.StringVar(value=f'{v[2]:g}') for k, v in assist.TUNING_LIMITS.items()}
        self.style()
        self.build()
        self.load(HERE / 'examples' / '台架记录.csv')
        self.refresh_ports(quiet=True)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.after(60, self.poll)

    def style(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('.', font=('Microsoft YaHei UI', 10), background=PANEL, foreground=INK)
        style.configure('TButton', padding=(9, 5), background='#263a55', borderwidth=0)
        style.map('TButton', background=[('active', '#385774')], foreground=[('disabled', '#91a0b4')])
        style.configure('TCombobox', padding=4, fieldbackground='#273752', foreground=INK, arrowcolor=INK)
        style.map('TCombobox', fieldbackground=[('readonly', '#273752')], foreground=[('readonly', INK)])
        style.configure('TEntry', padding=4, fieldbackground='#273752', foreground=INK, insertcolor=INK)

    def label(self, parent, text='', variable=None, color=INK, size=10, bold=False, bg=PANEL, **kwargs):
        return tk.Label(parent, text=text, textvariable=variable, bg=bg, fg=color,
                        font=('Microsoft YaHei UI', size, 'bold' if bold else 'normal'), **kwargs)

    def build(self):
        header = tk.Frame(self.root, bg=BG, padx=22, pady=15)
        header.pack(fill='x')
        self.label(header, '蝶翼实验台', size=24, bold=True, bg=BG).pack(side='left')
        self.label(header, '  姿态辅助 v2', color=TEAL, size=12, bg=BG).pack(side='left', padx=6)
        self.label(header, variable=self.status, color=MUTED, bg=BG).pack(side='right')
        main = tk.Frame(self.root, bg=BG)
        main.pack(fill='both', expand=True, padx=22)
        chart = tk.Frame(main, bg=PANEL, padx=14, pady=12)
        chart.pack(side='left', fill='both', expand=True)
        right = tk.Frame(main, bg=PANEL, padx=14, pady=12, width=310)
        right.pack(side='right', fill='y', padx=(14, 0))
        self.label(chart, variable=self.source, size=15, bold=True).pack(anchor='w')
        self.label(chart, variable=self.metrics, color=MUTED, anchor='w').pack(fill='x', pady=(4, 8))
        self.canvas = tk.Canvas(chart, height=425, bg=BG, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _: self.draw())
        chart_bar = tk.Frame(chart, bg=PANEL)
        chart_bar.pack(fill='x', pady=(8, 0))
        for title, handler in (('打开 CSV', self.choose_log), ('示例记录', self.demo), ('导出板上日志', self.export_log)):
            button = ttk.Button(chart_bar, text=title, command=handler)
            button.pack(side='left', padx=(0, 6))
            if handler == self.export_log:
                self.log_button = button
        self.label(right, '补偿参数', size=15, bold=True).pack(anchor='w')
        for label, (name, limits) in zip(LABELS, assist.TUNING_LIMITS.items()):
            row = tk.Frame(right, bg=PANEL)
            row.pack(fill='x', pady=(5, 0))
            self.label(row, label).pack(side='left')
            field = ttk.Entry(row, width=8, textvariable=self.values[name])
            field.pack(side='right')
            field.bind('<Return>', lambda _: self.preview_now())
            self.label(row, f'{limits[0]:g}–{limits[1]:g}', color=MUTED, size=9).pack(side='right', padx=6)
        ttk.Combobox(right, textvariable=self.mode, values=tuple(MODES), state='readonly', width=23).pack(fill='x', pady=(9, 6))
        ttk.Button(right, text='刷新离线预览', command=self.preview_now).pack(fill='x')
        self.label(right, '先比较参数，再做同条件台架验证。', color=MUTED, size=9).pack(anchor='w', pady=(4, 10))
        self.label(right, 'USB 台架', size=15, bold=True).pack(anchor='w')
        row = tk.Frame(right, bg=PANEL)
        row.pack(fill='x', pady=5)
        self.ports = ttk.Combobox(row, textvariable=self.port, width=10)
        self.ports.pack(side='left')
        ttk.Button(row, text='刷新串口', command=self.refresh_ports).pack(side='right')
        self.connection = ttk.Button(right, text='连接 USB 台架', command=self.toggle_connection)
        self.connection.pack(fill='x', pady=(0, 5))
        self.label(right, variable=self.pose_text, anchor='w', justify='left', wraplength=265).pack(fill='x', pady=4)
        self.controls = {}
        for key, title, handler in (
                ('pose', '采集当前姿态', lambda: self.send('pose')),
                ('restart_poses', '重做姿态校准', lambda: self.send('restart_poses')),
                ('install', '安装 v2 · 监测模式', self.confirm_install),
                ('save', '保存参数与模式到板', self.confirm_save)):
            button = ttk.Button(right, text=title, command=handler)
            button.pack(fill='x', pady=(0, 4))
            self.controls[key] = button
        self.label(self.root, '右翼低为正   ·   预览基于固定的实测姿态   ·   USB 台架请断开舵机供电',
                   color=MUTED, bg=BG, size=9).pack(anchor='w', padx=22, pady=9)
        self.enable_controls()

    def enable_controls(self):
        ready = self.connected and not self.pending
        for key, button in self.controls.items():
            enabled = ready and (key != 'install' or len(self.poses) == 4) and (key != 'pose' or len(self.poses) < 4)
            button.configure(state='normal' if enabled else 'disabled')
        self.log_button.configure(state='normal' if ready else 'disabled')
        self.connection.configure(state='disabled' if self.pending else 'normal',
                                  text='断开并恢复飞控' if self.worker else '连接 USB 台架')

    def refresh_ports(self, quiet=False):
        try:
            ports = bench.available_ports()
        except ImportError:
            ports = []
            if not quiet:
                messagebox.showerror('串口依赖', 'USB 台架需要 pyserial。离线回放可以直接使用。')
        self.ports.configure(values=ports)
        if len(ports) == 1:
            self.port.set(ports[0])

    def tuning(self):
        return assist.validate_tuning({k: float(v.get()) for k, v in self.values.items()})

    def load(self, path):
        self.points = replay.load_csv(path)
        self.source.set(f'台架回放 · {Path(path).name}')
        self.preview_now()

    def demo(self):
        self.load(HERE / 'examples' / '台架记录.csv')

    def choose_log(self):
        path = filedialog.askopenfilename(title='打开台架日志', filetypes=[('CSV', '*.csv')])
        if path:
            try:
                self.load(path)
            except (OSError, ValueError) as error:
                messagebox.showerror('无法打开', str(error))

    def preview_now(self):
        try:
            self.tuning()
        except ValueError as error:
            messagebox.showerror('参数超出范围', str(error))
            return
        self.draw()

    def draw(self):
        cv = self.canvas
        cv.delete('all')
        is_live = self.source.get().startswith('USB')
        points = list(self.live) if is_live else self.points
        if not points:
            self.metrics.set('等待采样')
            return
        width, height = max(cv.winfo_width(), 300), max(cv.winfo_height(), 300)
        peak, rms, vibrate = replay.metrics(points)
        self.metrics.set(f'{len(points)} 点    横滚峰值 {peak:.1f}°    RMS {rms:.1f}°    加速度越界 {vibrate:.0%}')
        try:
            preview = replay.preview(points, self.tuning(), MODES[self.mode.get()]) if not is_live else []
        except ValueError:
            preview = []
        angle_bound = max(20.0, math.ceil(peak / 10) * 10)
        rate_bound = max(30.0, math.ceil(max(abs(p.rate) for p in points) / 30) * 30)
        layout = [
            ('横滚角 (°)', angle_bound, [(CYAN, [p.roll for p in points])]),
            ('横滚角速度 (°/s)', rate_bound, [(TEAL, [p.rate for p in points])]),
            ('加速度模长 (g)' if is_live else '舵机改变量 (°)',
             max(2.0, max(p.acceleration for p in points)) if is_live else max(3.0, max(abs(p.actual_left - p.original_left) for p in points), max(abs(p.actual_right - p.original_right) for p in points)),
             [(AMBER, [p.acceleration for p in points])] if is_live else [
                 (CYAN, [p.actual_left - p.original_left for p in points]),
                 (TEAL, [p.actual_right - p.original_right for p in points]),
                 (AMBER, [left if left else right for _, left, right in preview])])]
        x0, x1 = 57, width - 12
        span = max(1, points[-1].ms - points[0].ms)
        x_vals = [x0 + (p.ms - points[0].ms) * (x1 - x0) / span for p in points]
        section = (height - 26) / 3
        for i, (title, bound, series) in enumerate(layout):
            top = 25 + section * i
            bottom = top + section - 18
            low = 0.0 if is_live and i == 2 else -bound
            cv.create_text(12, top - 11, text=title, fill=INK, anchor='w', font=('Microsoft YaHei UI', 10))
            for fraction in (0, .5, 1):
                y = top + fraction * (bottom - top)
                cv.create_line(x0, y, x1, y, fill=GRID)
                cv.create_text(x0 - 5, y, text=f'{bound - fraction * (bound - low):g}', fill=MUTED, anchor='e')
            for color, values in series:
                coords = [coordinate for x, value in zip(x_vals, values)
                          for coordinate in (x, bottom - (value - low) * (bottom - top) / (bound - low))]
                if len(coords) >= 4:
                    cv.create_line(*coords, fill=color, width=1.8)
        cv.create_text(x0, height - 10, text='0 s', fill=MUTED, anchor='w')
        cv.create_text(x1, height - 10, text=f'{span / 1000:.2f} s', fill=MUTED, anchor='e')

    def toggle_connection(self):
        if self.worker:
            self.send('close')
            return
        if not self.port.get().strip().upper().startswith('COM'):
            messagebox.showerror('需要串口', '选择一个 COM 串口。')
            return
        if not messagebox.askokcancel('进入 USB 台架', '请断开舵机电源与手机遥控。连接后会暂停飞控程序，断开时会重启。'):
            return
        self.requests, self.events = queue.Queue(), queue.Queue()
        self.pending = True
        self.status.set('正在检查板型与 MPU6050…')
        self.worker = Thread(target=usb_worker, args=(self.port.get().strip().upper(), self.requests, self.events), daemon=True)
        self.enable_controls()
        self.worker.start()

    def send(self, command, *args):
        self.pending = True
        self.enable_controls()
        self.requests.put((command, args))

    def confirm_install(self):
        try:
            values = self.tuning()
        except ValueError as error:
            messagebox.showerror('参数超出范围', str(error))
            return
        if messagebox.askokcancel('安装 MicroPython 姿态辅助 v2', '机身应水平，舵机保持断电。将写入校准和 v2 文件，并以只记录模式启动。'):
            self.send('install', values)

    def confirm_save(self):
        try:
            values = self.tuning()
        except ValueError as error:
            messagebox.showerror('参数超出范围', str(error))
            return
        self.send_if_confirmed(values)

    def send_if_confirmed(self, values):
        label = self.mode.get()
        hint = '启用前请在固定台架上确认补偿方向。\n' if MODES[label] != 'off' else ''
        if messagebox.askokcancel('保存到板并重启', f'目标模式为「{label}」。\n{hint}机身应水平，舵机保持断电。'):
            self.send('save', values, MODES[label])

    def export_log(self):
        path = filedialog.asksaveasfilename(defaultextension='.csv', initialdir=str(HERE),
                                            initialfile='台架日志.csv', filetypes=[('CSV', '*.csv')])
        if path:
            self.send('log', path)

    def process_samples(self, rows):
        if not self.poses:
            _, (accel, gyro) = rows[-1]
            self.metrics.set(f'加速度模长 {assist.norm(accel):.2f} g    角速度模长 {assist.norm(gyro):.1f} °/s    采集校准后显示有符号横滚')
            return
        for ms, (accel, gyro) in rows:
            dt = 20 if self.last is None else ms - self.last
            self.last = ms
            if self.filtered is None:
                level, axis = (assist.calibration(self.poses[0][0], self.poses[1][0]) if len(self.poses) >= 2 else
                               (self.poses[0][0], None))
                if axis is None:
                    self.metrics.set(f'加速度模长 {assist.norm(accel):.2f} g    降低右翼并采集，以识别横滚轴')
                    continue
                self.filtered = assist.RollFilter(level, axis, self.poses[0][1], accel)
            if 0 < dt <= 80:
                self.filtered.update(accel, gyro, dt / 1000)
            elif .85 <= assist.norm(accel) <= 1.15:
                self.filtered.roll = self.filtered.accel_angle(accel)
            self.live.append(replay.Point(ms, self.filtered.roll, self.filtered.rate, assist.norm(accel), 0, 100, 100, 0, 0, 0, 0))
        if self.source.get().startswith('USB') and self.live:
            self.draw()

    def poll(self):
        for _ in range(30):
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == 'ready':
                self.connected, self.pending = True, False
                self.status.set('USB 已连接 · 飞控程序暂停，正在采样')
                self.source.set('USB 实时姿态')
                self.poses = []
                self.pose_text.set(f'1 / 4 · {POSES[0]}')
                self.live.clear()
                self.filtered = self.last = None
                self.draw()
                if self.closing:
                    self.requests.put(('close', ()))
            elif event == 'samples':
                self.process_samples(value)
            elif event == 'pose':
                self.pending = False
                self.poses = value
                self.filtered = self.last = None
                self.live.clear()
                self.source.set('USB 实时姿态')
                step = len(value)
                self.pose_text.set(f'{step + 1} / 4 · {POSES[step]}' if step < 4 else '四个姿态已确认，可以安装监测版。')
            elif event == 'log':
                self.pending = False
                try:
                    self.load(value)
                except (OSError, ValueError) as error:
                    self.status.set(str(error))
            elif event == 'request_error':
                self.pending = False
                if not self.closing:
                    messagebox.showerror('台架操作', value)
            elif event == 'done':
                self.worker = None
                self.connected = self.pending = False
                self.status.set(value)
                self.pose_text.set('重新连接 USB 后可采集校准姿态')
            self.enable_controls()
        if self.closing and not self.worker:
            self.root.destroy()
            return
        self.root.after(60, self.poll)

    def close(self):
        self.closing = True
        if self.worker:
            self.requests.put(('close', ()))
        else:
            self.root.destroy()


if __name__ == '__main__':
    if sys.platform == 'win32':
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    Desk(window)
    window.mainloop()
