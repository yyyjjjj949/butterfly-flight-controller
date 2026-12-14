"""Build the offline Android APK with the installed SDK, without Gradle/downloads."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--sdk', default='D:/Android/Sdk')
p.add_argument('--jdk', default='C:/Users/姚景云/.jdks/ms-17.0.20.1')
p.add_argument('--work', default='D:/CodexData/workspaces/butterfly-flight-controller/work/ble-v1-build/android')
a = p.parse_args()
sdk, jdk, work = Path(a.sdk), Path(a.jdk), Path(a.work)
tools = sdk / 'build-tools/36.0.0'
android = sdk / 'platforms/android-36/android.jar'
work.mkdir(parents=True, exist_ok=True)
classes, dex = work/'classes', work/'dex'
classes.mkdir(exist_ok=True); dex.mkdir(exist_ok=True)
def run(*args):
    subprocess.run([str(x) for x in args], check=True, cwd=work)

run(jdk/'bin/javac.exe', '-encoding', 'UTF-8', '-source', '8', '-target', '8',
    '-bootclasspath', str(tools/'core-lambda-stubs.jar')+os.pathsep+str(android),
    '-d', classes, *sorted((ROOT/'android/src').rglob('*.java')))
jar = work/'classes.jar'
with zipfile.ZipFile(jar, 'w') as z:
    for f in classes.rglob('*.class'): z.write(f, f.relative_to(classes).as_posix())
run(jdk/'bin/java.exe', '-cp', tools/'lib/d8.jar', 'com.android.tools.r8.D8', '--min-api', '23',
    '--lib', android, '--output', dex, jar)
base = work/'base.apk'
run(tools/'aapt2.exe', 'link', '-o', base, '-I', android, '--manifest',
    ROOT/'android/AndroidManifest.xml', '-A', ROOT/'phone-web')
unsigned = work/'unsigned.apk'
shutil.copyfile(base, unsigned)
with zipfile.ZipFile(unsigned, 'a', zipfile.ZIP_DEFLATED) as z: z.write(dex/'classes.dex', 'classes.dex')
aligned = work/'aligned.apk'
run(tools/'zipalign.exe', '-f', '4', unsigned, aligned)
key = work/'butterfly-development.jks'
if not key.exists():
    run(jdk/'bin/keytool.exe', '-genkeypair', '-keystore', key, '-alias', 'butterfly',
        '-keyalg', 'RSA', '-keysize', '3072', '-validity', '3650', '-storepass', 'android',
        '-keypass', 'android', '-dname', 'CN=Butterfly Development,O=Course Project,C=CN')
out=ROOT/'栖蝶遥控-Android-v1.apk'
run(jdk/'bin/java.exe', '-jar', tools/'lib/apksigner.jar', 'sign', '--ks', key,
    '--ks-key-alias', 'butterfly', '--ks-pass', 'pass:android', '--key-pass', 'pass:android',
    '--out', out, aligned)
run(jdk/'bin/java.exe', '-jar', tools/'lib/apksigner.jar', 'verify', '--verbose', out)
print('APK:', out)
