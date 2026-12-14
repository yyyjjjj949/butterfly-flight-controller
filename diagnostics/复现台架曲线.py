import argparse
import csv
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use('Agg')
from matplotlib import font_manager, pyplot as plt
from matplotlib.ticker import MultipleLocator

HERE = Path(__file__).resolve().parent
BLUE = '#15669C'
ORANGE = '#AA5016'
GREEN = '#337965'
GRAY = '#506578'
INK = '#132E49'


def read_log(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(f)]
    assert len(rows) > 1
    t = [0]
    for a, b in zip(rows, rows[1:]):
        delta = (b['time_mod_30s_ms'] - a['time_mod_30s_ms']) % 30000
        if not 0 < delta < 15000:
            raise ValueError(f'Unexpected timestamp sequence: {path}')
        t.append(t[-1] + delta)
    return ([x / 1000 for x in t], [r['roll_deg_x10'] / 10 for r in rows],
            [r['roll_rate_dps_x10'] / 10 for r in rows], [r['accel_mg'] / 1000 for r in rows])


def init_style():
    for path in (Path('C:/Windows/Fonts/msyh.ttc'), Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')):
        if path.is_file():
            font_manager.fontManager.addfont(path)
            plt.rcParams['font.family'] = font_manager.FontProperties(fname=path).get_name()
            break
    plt.rcParams.update({'axes.unicode_minus': False, 'font.size': 11,
                         'axes.labelcolor': INK, 'text.color': INK,
                         'xtick.color': GRAY, 'ytick.color': GRAY, 'axes.edgecolor': '#C9D5DF'})


def layout(title, sub, footer, rows=1, cols=1):
    fig, axes = plt.subplots(rows, cols, figsize=(10.8, 6.075), squeeze=False)
    fig.subplots_adjust(left=.104, right=.96, top=.74, bottom=.19, wspace=.23, hspace=.15)
    fig.text(.095, .912, title, fontsize=23, weight='bold')
    fig.text(.095, .846, sub, fontsize=11, color=GRAY)
    fig.text(.095, .06, footer, fontsize=10, color=GRAY)
    for ax in axes.flat:
        ax.spines[['top', 'right']].set_visible(False)
        ax.grid(axis='y', alpha=.32)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_locator(MultipleLocator(2))
    return fig, axes


def emit(fig, dest, name):
    fig.savefig(dest / f'{name}.png', dpi=230, facecolor='white')
    plt.close(fig)


def stats(dest, readings):
    def write():
        yield ['原始文件', '采样点数', '记录时长_s', '中位记录间隔_ms', '横滚最小_deg', '横滚最大_deg',
               '加速度模长最小_g', '加速度模长最大_g', '模长超出0.85至1.15g的点数']
        for key, (t, ang, rate, g) in readings.items():
            yield [f'flight-20261122-{key}.csv', len(t), f'{t[-1]:.3f}',
                   round(median((b-a)*1000 for a,b in zip(t, t[1:]))), min(ang), max(ang), min(g), max(g),
                   sum(not .85 <= x <= 1.15 for x in g)]
    with (dest / '七轮台架日志统计.csv').open('w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows(write())


def main():
    parser = argparse.ArgumentParser(description='复现仿生蝴蝶中期检查的台架图，默认读取同目录原始日志。')
    parser.add_argument('--input', type=Path, default=HERE / '原始日志')
    parser.add_argument('--output', type=Path, default=HERE)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    data = {p.stem.rsplit('-', 1)[-1]: read_log(p) for p in sorted(args.input.glob('flight-20261122-*.csv'))}
    init_style()
    stats(args.output, data)

    f, axs = layout('左倾测试读数为负，右倾轮次出现正值', '符号约定：左翼低为负，右翼低为正。两轮均为人工倾斜台架测试，时间为日志导出时间。',
                    '来源：2026-11-22 台架 CSV。人工动作未与日志同步标记；尚需用固定角度夹具复核方向与误差。', cols=2)
    for ax, tag, label, color in zip(axs[0], ('212140', '211935'), ('左翼降低测试', '右翼降低测试'), (BLUE, ORANGE)):
        t, a, _, _ = data[tag]
        ax.axhline(0, color=GRAY, lw=1, ls='--', alpha=.7)
        ax.plot(t, a, lw=1.9, color=color)
        ax.set(ylim=(-36, 14), xlim=(0, 14), xlabel='记录相对时间（秒）')
        ax.set_title(f'{label}  ·  {tag[:2]}:{tag[2:4]}:{tag[4:]}', loc='left', fontsize=12, color=color)
        ax.text(.04, .07, f'{min(a):+.1f}° 至 {max(a):+.1f}°', transform=ax.transAxes, fontsize=10,
                bbox={'facecolor':'white','alpha':.9,'edgecolor':'none','pad':2})
    axs[0, 0].set_ylabel('横滚角（°）')
    emit(f, args.output, '图1_左右倾斜方向')

    t, a, r, g = data['213605']
    f, axs = layout('扑翼中持续记录横滚角和角速度', f'2026-11-22 21:36:05 导出的台架记录  ·  {len(t)} 个采样点  ·  约 {t[-1]:.1f} 秒',
                    '两条曲线来自同一次台架测试；角度与角速度量纲不同，横坐标统一从该段记录的首个采样点起算。', rows=2)
    for ax, y, color, label in zip(axs[:,0], (a,r), (BLUE, GREEN), ('横滚角（°）', '角速度（°/s）')):
        ax.axhline(0, color=GRAY, lw=1, ls='--', alpha=.7)
        ax.plot(t, y, color=color, lw=1.45)
        ax.set(xlim=(0, 14), ylabel=label)
    axs[0,0].tick_params(labelbottom=False)
    axs[1,0].set_xlabel('记录相对时间（秒）')
    emit(f, args.output, '图2_横滚角与角速度')

    outside = sum(not .85 <= x <= 1.15 for x in g)
    f, axs = layout('扑翼时，加速度模长频繁偏离 1 g', f'同一轮台架数据：{outside}/{len(g)} 个记录点（{outside/len(g):.1%}）落在校正模长范围之外。',
                    '浅绿色区间为代码中加速度校正的模长条件；进入区间后还需检查轴向分量和角度差。')
    ax = axs[0,0]
    ax.axhspan(.85, 1.15, color='#C4E9DA', alpha=.85, zorder=0, label='模长条件：0.85–1.15 g')
    ax.plot(t, g, color=BLUE, lw=1.1, alpha=.85, label='实测加速度模长')
    ax.set(xlim=(0, 14), ylim=(0, 2.5), ylabel='加速度模长（g）', xlabel='记录相对时间（秒）')
    ax.legend(loc='upper right', frameon=True, fontsize=10)
    emit(f, args.output, '图3_扑翼时的加速度模长')
    print(f'{len(data)} runs, {sum(len(d[0]) for d in data.values())} samples; {outside}/{len(g)} outside nominal gravity gate')


if __name__ == '__main__':
    main()

