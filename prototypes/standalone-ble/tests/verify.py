"""Run host tests, phone mock tests and the ESP32-C3 firmware build. No serial I/O."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import datetime as dt

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--compiler',default='D:/jitu/ucrt64/bin/g++.exe')
p.add_argument('--node',default='D:/node/node.exe')
p.add_argument('--arduino-cli',default='D:/嵌入式系统/期中/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe')
p.add_argument('--work',default='D:/CodexData/workspaces/butterfly-flight-controller/work/ble-v1-build')
p.add_argument('--wsl',action='store_true',help='Run C++ host tests in the existing WSL distro')
p.add_argument('--wsl-distro',default='CNLab8-Ubuntu')
a=p.parse_args();work=Path(a.work);work.mkdir(parents=True,exist_ok=True)
os.environ['PATH']=str(Path(a.compiler).parent)+os.pathsep+os.environ['PATH']
os.environ['TEST_OUTPUT']=str(work)
logs=[]
def run(label,args):
    print(label,flush=True)
    r=subprocess.run([str(s) for s in args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    text=r.stdout.decode('utf-8',errors='replace')
    logs.append({'check':label,'exit_code':r.returncode,'output':text})
    (ROOT/'验证结果.json').write_text(json.dumps({'time':dt.datetime.now().astimezone().isoformat(),'hardware_tested':False,'checks':logs},ensure_ascii=False,indent=2),encoding='utf-8')
    print(text,flush=True)
    if r.returncode:raise SystemExit(r.returncode)

def linux_path(path):
    s=str(path).replace('\\','/');return '/mnt/'+s[0].lower()+s[2:]
for name in ('control','imu','diagnostics'):
    if a.wsl:
        prefix=['wsl','-d',a.wsl_distro,'--','env','TMPDIR='+linux_path(work)]
        compiler=linux_path(work/'linux-tools/usr/bin/x86_64-linux-gnu-g++-13')
        cmd=prefix+[compiler,'-B/usr/lib/gcc/x86_64-linux-gnu/13/',
            '-isystem','/usr/lib/gcc/x86_64-linux-gnu/13/include',
            '-std=c++17','-O2','-Wall','-Wextra','-Werror']
        if name=='imu':cmd+=['-I',linux_path(ROOT/'tests/fakes')]
        run(f'{name} compile (WSL)',cmd+[linux_path(ROOT/f'tests/{name}_test.cpp'),'-o',linux_path(work/f'{name}_test-linux')])
        run(f'{name} test (WSL)',prefix+[linux_path(work/f'{name}_test-linux')])
    else:
        cmd=[a.compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror']
        if name=='imu':cmd+=['-I',ROOT/'tests/fakes']
        run(f'{name} compile',cmd+[ROOT/f'tests/{name}_test.cpp','-o',work/f'{name}_test.exe'])
        run(f'{name} test',[work/f'{name}_test.exe'])
run('phone UI with simulated BLE',[a.node,ROOT/'tests/phone_test.cjs'])
run('Web Bluetooth with simulated GATT',[a.node,ROOT/'tests/web_ble_test.cjs'])
run('debug analysis with synthetic IMU windows',[a.node,ROOT/'tests/analysis_test.cjs'])
run('debug recording and review UI',[a.node,ROOT/'tests/debug_phone_test.cjs'])
config=work/'arduino-cli.yaml'
config.write_text('directories:\n  data: D:/CodexData/Arduino15\n  downloads: D:/CodexData/cache/arduino/downloads\n  user: D:/CodexData/ArduinoSketchbook\nbuild_cache:\n  path: D:/CodexData/cache/arduino/build-cache\n',encoding='utf-8')
run('ESP32-C3 firmware compile',[a.arduino_cli,'compile','--config-file',config,
    '--fqbn','esp32:esp32:esp32c3:CDCOnBoot=cdc','--build-path',work/'firmware',
    '--output-dir',ROOT/'firmware-bin',ROOT/'firmware/ButterflyBLE'])
print('All offline checks passed. No board was flashed or actuated.')
