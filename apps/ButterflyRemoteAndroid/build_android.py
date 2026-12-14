"""Offline Android build using an installed JDK and Android SDK; no Gradle downloads."""
import argparse, hashlib, json, os, shutil, subprocess, zipfile, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ["JAVA_TOOL_OPTIONS"]="-Dfile.encoding=UTF-8 -Dsun.stdout.encoding=UTF-8 -Dsun.stderr.encoding=UTF-8 -Duser.language=en -Duser.country=US"
from pathlib import Path
ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
p = argparse.ArgumentParser()
p.add_argument('--sdk', default='D:/Android/Sdk')
p.add_argument('--jdk', default='C:/Users/姚景云/.jdks/ms-17.0.20.1')
p.add_argument('--work', default=str(PROJECT/'work/2026-12-03-flight-source-6e8b/android-remote/build'))
p.add_argument('--out', default=str(PROJECT/'outputs/2026-12-03-flight-source-6e8b/android-remote'))
p.add_argument('--key', default=str(PROJECT/'work/ble-v1-build/android/butterfly-development.jks'))
a=p.parse_args(); sdk,jdk,work,out,key=map(Path,(a.sdk,a.jdk,a.work,a.out,a.key))
work.mkdir(parents=True,exist_ok=True); out.mkdir(parents=True,exist_ok=True)
tools=sdk/'build-tools/36.0.0'; android=sdk/'platforms/android-36/android.jar'
def run(*args):
    r=subprocess.run([str(x) for x in args],cwd=work,encoding='utf-8',errors='replace',stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    print(r.stdout,end='')
    if r.returncode: raise RuntimeError(f'{Path(str(args[0])).name} failed: {r.returncode}')
    return r.stdout
# Unique build dirs prevent stale .class or dex files without deleting source or earlier output.
import tempfile
build=Path(tempfile.mkdtemp(prefix='build-',dir=work)); classes=build/'classes'; dex=build/'dex'; test=build/'tests'
for folder in (classes,dex,test):folder.mkdir()
src=ROOT/'src/cn/butterfly/pilot'
run(jdk/'bin/javac.exe','-encoding','UTF-8','-d',test,src/'ProtocolCodec.java',src/'ControlEngine.java',ROOT/'tests/cn/butterfly/pilot/ControlTests.java')
test_result=run(jdk/'bin/java.exe','-cp',test,'cn.butterfly.pilot.ControlTests')
run(jdk/'bin/javac.exe','-encoding','UTF-8','-source','8','-target','8','-bootclasspath',str(tools/'core-lambda-stubs.jar')+os.pathsep+str(android),'-d',classes,*sorted((ROOT/'src').rglob('*.java')))
jar=build/'classes.jar'
with zipfile.ZipFile(jar,'w') as z:
    for f in sorted(classes.rglob('*.class')):z.write(f,f.relative_to(classes).as_posix())
run(jdk/'bin/java.exe','-cp',tools/'lib/d8.jar','com.android.tools.r8.D8','--min-api','26','--lib',android,'--output',dex,jar)
resources=build/'compiled-res.zip'
run(tools/'aapt2.exe','compile','--dir',ROOT/'res','-o',resources)
base=build/'base.apk'
run(tools/'aapt2.exe','link','-o',base,'-I',android,'--manifest',ROOT/'AndroidManifest.xml','-A',ROOT/'assets',resources)
unsigned=build/'unsigned.apk';shutil.copyfile(base,unsigned)
with zipfile.ZipFile(unsigned,'a',zipfile.ZIP_DEFLATED) as z:
    for f in sorted(dex.glob('*.dex')):z.write(f,f.name)
aligned=build/'aligned.apk';run(tools/'zipalign.exe','-f','4',unsigned,aligned)
if not key.is_file():
    key=work/'butterfly-development.jks'
    if not key.is_file():run(jdk/'bin/keytool.exe','-genkeypair','-keystore',key,'-alias','butterfly','-keyalg','RSA','-keysize','3072','-validity','3650','-storepass','android','-keypass','android','-dname','CN=Butterfly Development,O=Course Project,C=CN')
apk=out/'栖蝶遥控-安卓实机版-v1.0.0.apk'
run(jdk/'bin/java.exe','-jar',tools/'lib/apksigner.jar','sign','--ks',key,'--ks-key-alias','butterfly','--ks-pass','pass:android','--key-pass','pass:android','--out',apk,aligned)
verify=run(jdk/'bin/java.exe','-jar',tools/'lib/apksigner.jar','verify','--verbose','--print-certs',apk)
align=run(tools/'zipalign.exe','-c','4',apk)
badging=run(tools/'aapt2.exe','dump','badging',apk)
assert "package: name='cn.butterfly.pilot'" in badging
assert "minSdkVersion:'26'" in badging or "sdkVersion:'26'" in badging
assert 'android.permission.INTERNET' not in badging
with zipfile.ZipFile(apk) as z:
    for name in ['classes.dex','assets/index.html','assets/style.css','assets/app.js','AndroidManifest.xml']:assert name in z.namelist(),name
sha=hashlib.sha256(apk.read_bytes()).hexdigest()
(out/'APK-SHA256.txt').write_text(sha+'  '+apk.name+'\n',encoding='utf-8')
(out/'build-verification.txt').write_text(test_result+'\n'+verify+'\n'+align+'\n'+badging+'\nSHA256 '+sha+'\n',encoding='utf-8')
print('APK:',apk);print('SHA256:',sha)
