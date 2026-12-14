"""Run existing offline checks without opening a serial port or building device firmware."""
import argparse
import ast
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--components', default='python,cpp,web,android', help='Comma-separated python,cpp,web,android')
    parser.add_argument('--work', type=Path, default=ROOT/'work/offline-checks')
    parser.add_argument('--compiler', default=shutil.which('g++') or 'g++')
    parser.add_argument('--node', default=shutil.which('node') or 'node')
    parser.add_argument('--javac', default=shutil.which('javac') or 'javac')
    parser.add_argument('--java', default=shutil.which('java') or 'java')
    args = parser.parse_args()
    components = set(args.components.split(','))
    if not components or not components <= {'python','cpp','web','android'}:
        parser.error('Unknown component')
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['TEST_OUTPUT'] = str(args.work)
    env['PATH'] = str(Path(args.compiler).resolve().parent) + os.pathsep + env.get('PATH','')
    summary = {'started_at':dt.datetime.now(dt.timezone.utc).isoformat(), 'hardware_exercised':False, 'checks':[]}
    report = args.work/'verification.json'
    def save():
        report.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def run(label, command):
        print(label, flush=True)
        try:
            process = subprocess.run([str(s) for s in command],cwd=args.work,env=env,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',timeout=120)
            item = {'name':label, 'exit_code':process.returncode, 'output':process.stdout}
        except (OSError,subprocess.TimeoutExpired) as error:
            item = {'name':label,'exit_code':-1,'output':str(error)}
        summary['checks'].append(item)
        save()
        print(item['output'],end='' if item['output'].endswith('\n') else '\n',flush=True)
        if item['exit_code']:
            raise RuntimeError(label+' failed')
    try:
        if 'python' in components:
            count=0
            for folder in ('micropython/assist-v2','apps/ButterflyRemoteAndroid','prototypes/standalone-ble','tools'):
                for script in (ROOT/folder).rglob('*.py'):
                    ast.parse(script.read_text(encoding='utf-8-sig'),filename=str(script))
                    count+=1
            summary['checks'].append({'name':'Python source parsing','exit_code':0,'output':str(count)+' files parsed'})
            package=ROOT/'micropython/assist-v2'
            run('MicroPython assist and BLE recovery', [sys.executable,'-B',package/'tests/test_bench_ble_recovery.py',package])
            run('Boot hook and simulated IMU registers', [sys.executable,'-B',ROOT/'tools/test_boot_host.py',package])
        prototype=ROOT/'prototypes/standalone-ble'
        if 'cpp' in components:
            for name in ('control','imu','diagnostics'):
                target=args.work/(name+('-test.exe' if os.name=='nt' else '-test'))
                cmd=[args.compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror']
                if name=='imu':cmd += ['-I',prototype/'tests/fakes']
                run(name+' C++ compile',cmd+[prototype/f'tests/{name}_test.cpp','-o',target])
                run(name+' C++ checks',[target])
        if 'web' in components:
            run('Flight diagnosis with synthetic IMU data',[args.node,prototype/'tests/analysis_test.cjs'])
            for script in [*(ROOT/'apps/ButterflyRemoteAndroid/assets').glob('*.js'),*(prototype/'phone-web').glob('*.js')]:
                run('JavaScript syntax: '+script.name,[args.node,'--check',script])
        if 'android' in components:
            app=ROOT/'apps/ButterflyRemoteAndroid'
            classes=args.work/'java-classes'
            classes.mkdir(exist_ok=True)
            source=app/'src/cn/butterfly/pilot'
            run('Android protocol and control engine compile',[args.javac,'-encoding','UTF-8','-d',classes,source/'ProtocolCodec.java',source/'ControlEngine.java',app/'tests/cn/butterfly/pilot/ControlTests.java'])
            run('Android protocol and control engine checks',[args.java,'-ea','-cp',classes,'cn.butterfly.pilot.ControlTests'])
    except Exception as error:
        summary['status']='failed'
        summary['error']=str(error)
        save()
        raise
    summary['status']='passed'
    summary['finished_at']=dt.datetime.now(dt.timezone.utc).isoformat()
    save()
    print('Offline checks passed. Report: '+str(report))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
