"""Local HTTPS launcher for Chrome / iPhone Bluefy. No public deployment.
Requires Python 3.10+ and cryptography. All keys stay in --work on D:.
"""
import argparse
import datetime as dt
import http.server
import ipaddress
from pathlib import Path
import socket
import ssl
import threading
from cryptography import x509
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument('--ip', help='LAN IPv4 of this computer (optional)')
p.add_argument('--work', default='D:/CodexData/workspaces/butterfly-flight-controller/work/ble-v1-build/local-https')
p.add_argument('--https-port',type=int,default=8443)
p.add_argument('--http-port',type=int,default=8000)
a=p.parse_args()
work=Path(a.work);work.mkdir(parents=True,exist_ok=True)
ips={'127.0.0.1'}
try: ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
except OSError: pass
if a.ip: ips.add(str(ipaddress.ip_address(a.ip)))
ips={s for s in ips if ipaddress.ip_address(s).version==4}
now=dt.datetime.now(dt.timezone.utc)
def save_key(path,key):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
keyfile=work/'ca-key.pem';pem=work/'ca.pem';cer=work/'butterfly-local-ca.cer'
ca_key=serialization.load_pem_private_key(keyfile.read_bytes(),password=None) if keyfile.exists() else rsa.generate_private_key(public_exponent=65537,key_size=3072)
ca=x509.load_pem_x509_certificate(pem.read_bytes()) if pem.exists() else None
try:
    if ca is None: raise x509.ExtensionNotFound('Missing certificate',x509.oid.ExtensionOID.SUBJECT_KEY_IDENTIFIER)
    ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier)
    ca.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
except x509.ExtensionNotFound:
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Butterfly Local Development CA')])
    ca=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=5))
        .not_valid_after(now+dt.timedelta(days=3650)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
        .add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
        .sign(ca_key,hashes.SHA256()))
    save_key(keyfile,ca_key);pem.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
cer.write_bytes(ca.public_bytes(serialization.Encoding.DER))
server_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
server_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Butterfly Local Remote')])
cert=(x509.CertificateBuilder().subject_name(server_name).issuer_name(ca.subject).public_key(server_key.public_key())
    .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=5))
    .not_valid_after(now+dt.timedelta(days=30)).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
    .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]+[x509.IPAddress(ipaddress.ip_address(ip)) for ip in sorted(ips)]),critical=False)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
    .add_extension(x509.KeyUsage(True,False,True,False,False,False,False,False,False),critical=True)
    .add_extension(x509.SubjectKeyIdentifier.from_public_key(server_key.public_key()),critical=False)
    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
    .sign(ca_key,hashes.SHA256()))
save_key(work/'server-key.pem',server_key)
(work/'server.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))

class Panel(http.server.SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT/'phone-web'),**kwargs)
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('Permissions-Policy','bluetooth=(self)')
        super().end_headers()
class Setup(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/ca.cer':
            b=cer.read_bytes();self.send_response(200);self.send_header('Content-Type','application/x-x509-ca-cert')
            self.send_header('Content-Disposition','attachment; filename=butterfly-local-ca.cer')
        else:
            links=''.join(f'<p><a href="https://{ip}:{a.https_port}/">https://{ip}:{a.https_port}/</a></p>' for ip in sorted(ips) if ip!='127.0.0.1')
            b=('<!doctype html><meta name="viewport" content="width=device-width"><meta charset="utf-8">'
               '<h2>栖蝶 · iPhone 设置</h2><p>手机和电脑连同一个 Wi-Fi。</p>'
               '<p>1. 用 Safari <a href="/ca.cer">下载本机开发证书</a>。</p>'
               '<p>2. 设置 → 通用 → VPN 与设备管理，安装 Butterfly Local Development CA。</p>'
               '<p>3. 设置 → 通用 → 关于本机 → 证书信任设置，开启该证书完全信任。</p>'
               '<p>4. 把下面对应电脑 Wi-Fi 的地址复制到 Bluefy 打开，允许蓝牙。</p>'+links+
               '<p>证书只用于本地开发。停止使用后，可在设置中删除。安卓直接使用 APK，无需这些步骤。</p>').encode()
            self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)

https=http.server.ThreadingHTTPServer(('0.0.0.0',a.https_port),Panel)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(work/'server.pem',work/'server-key.pem')
https.socket=ctx.wrap_socket(https.socket,server_side=True)
setup=http.server.ThreadingHTTPServer(('0.0.0.0',a.http_port),Setup)
threading.Thread(target=setup.serve_forever,daemon=True).start()
print('Android: install the included APK (no computer/server required after installation).')
print('iPhone: install Bluefy; use Safari for the setup URL, then Bluefy for the HTTPS panel:')
for ip in sorted(ips):
    if ip!='127.0.0.1':print(f'  Setup http://{ip}:{a.http_port}/   Panel https://{ip}:{a.https_port}/')
print('Use the actual Wi-Fi IPv4 shown in ipconfig; ignore VPN/VM adapters. Ctrl+C stops the service.',flush=True)
try:https.serve_forever()
except KeyboardInterrupt:pass
finally:https.server_close();setup.shutdown();setup.server_close()
