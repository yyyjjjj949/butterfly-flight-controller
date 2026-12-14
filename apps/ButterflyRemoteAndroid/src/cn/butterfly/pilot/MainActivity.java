package cn.butterfly.pilot;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.location.LocationManager;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.View;
import android.view.WindowManager;
import android.webkit.*;
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** Fully offline UI with a native BLE transport and native control watchdog. */
public final class MainActivity extends Activity {
    static final UUID SERVICE = UUID.fromString(ProtocolCodec.SERVICE);
    static final UUID RX = UUID.fromString(ProtocolCodec.RX);
    static final UUID TX = UUID.fromString(ProtocolCodec.TX);
    static final UUID BINARY_DEBUG = UUID.fromString("6e400004-b5a3-f393-e0a9-e50e24dcca9e");
    static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
    final Handler main = new Handler(Looper.getMainLooper());
    final ControlEngine engine = new ControlEngine();
    final Map<String, BluetoothDevice> devices = new LinkedHashMap<>();
    final Map<String, Integer> signal = new HashMap<>();
    BluetoothAdapter adapter;
    BluetoothLeScanner scanner;
    BluetoothGatt gatt;
    BluetoothGattCharacteristic rx, tx;
    WebView web;
    boolean scanning, showAll, busy, foreground, destroyed, closeAfterNeutral;
    String stage = "idle", deviceName = "未连接蝴蝶", address = "", lastError = "";
    long sentAt, lastAck, ackCount, telemetryAt, connectedAt, lastUiSnapshot;
    int scanRssi = -127;
    byte[] inFlight;
    String pendingExport;
    ProtocolCodec.Telemetry telemetry;
    final int[] trimAck = new int[2];

    @Override public void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams layout = getWindow().getAttributes();
            layout.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(layout);
        }
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
            | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        BluetoothManager manager = (BluetoothManager)getSystemService(BLUETOOTH_SERVICE);
        adapter = manager == null ? null : manager.getAdapter();
        web = new WebView(this);
        web.setBackgroundColor(0xff111d20);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        web.addJavascriptInterface(new Bridge(), "Pilot");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (!request.getUrl().toString().startsWith("file:///android_asset/"))
                    return new WebResourceResponse("text/plain", "utf-8", new ByteArrayInputStream(new byte[0]));
                return null;
            }
            @Override public void onPageFinished(WebView view, String url) { snapshot(); }
        });
        setContentView(web);
        web.loadUrl("file:///android_asset/index.html");
        main.post(tick);
    }
    void event(String type, JSONObject data) {
        if (destroyed || web == null) return;
        JSONObject wrapper = new JSONObject();
        try { wrapper.put("type", type); wrapper.put("data", data); }
        catch (JSONException ignored) { return; }
        web.evaluateJavascript("window.onPilotEvent&&window.onPilotEvent(" + wrapper + ")", null);
    }
    JSONObject message(String text) {
        JSONObject obj = new JSONObject(); try { obj.put("message", text); } catch (JSONException ignored) {} return obj;
    }
    void error(String text) { lastError = text; event("error", message(text)); snapshot(); }
    void notice(String text) { event("notice", message(text)); }
    void snapshot() {
        JSONObject obj = new JSONObject();
        long now = SystemClock.uptimeMillis();
        try {
            obj.put("native", true).put("stage", stage).put("ready", engine.isReady())
                .put("armed", engine.isArmed()).put("name", deviceName).put("address", address)
                .put("rssi", scanRssi == -127 ? JSONObject.NULL : scanRssi)
                .put("ackCount", ackCount).put("busy", busy).put("lastError", lastError)
                .put("stopReason", engine.stopReason()).put("throttleLimit", engine.throttleLimit())
                .put("ackAgeMs", lastAck == 0 ? JSONObject.NULL : now - lastAck)
                .put("battery", telemetry == null ? JSONObject.NULL : telemetry.batteryPercent)
                .put("telemetryAgeMs", telemetry == null ? JSONObject.NULL : now - telemetryAt)
                .put("rawStatus", telemetry == null ? "" : telemetry.raw)
                .put("leftTrim", trimAck[0]).put("rightTrim", trimAck[1]);
            event("snapshot", obj);
        } catch (JSONException ignored) {}
    }
    final class Bridge {
        @JavascriptInterface public void ready() { main.post(() -> snapshot()); }
        @JavascriptInterface public void scan(boolean all) { main.post(() -> { showAll = all; beginScan(); }); }
        @JavascriptInterface public void connect(String addr) {
            main.post(() -> { BluetoothDevice device = devices.get(addr); if (device != null) connectDevice(device); });
        }
        @JavascriptInterface public void disconnect() { main.post(() -> stopAndDisconnect("主动断开")); }
        @JavascriptInterface public void controls(int thr, int amp, int rol, int pit) {
            final long received = SystemClock.uptimeMillis();
            main.post(() -> engine.controls(thr, amp, rol, pit, received));
        }
        @JavascriptInterface public void arm() { main.post(() -> {
            if (!foreground || !engine.arm(SystemClock.uptimeMillis())) { error("请连接蝴蝶、油门归零后再解锁"); return; }
            notice("遥控已解锁；油门超过 50% 开始扑翼"); snapshot();
        }); }
        @JavascriptInterface public void stop() { main.post(() -> stopNow("手动急停")); }
        @JavascriptInterface public void trim(int index) { main.post(() -> {
            if (!engine.trim(index)) error("请先锁定遥控，再逐次微调"); else pump();
        }); }
        @JavascriptInterface public void configure(String text) {
            if (text == null || text.length() > 1024) return;
            main.post(() -> { try {
                JSONObject obj = new JSONObject(text);
                if (!engine.configure(obj.getInt("limit"), obj.getDouble("rate"), obj.getDouble("expo"),
                        obj.getBoolean("reverseRoll"), obj.getBoolean("reversePitch")))
                    error("参数未应用：请锁定遥控并检查参数范围");
                else { notice("手机端参数已应用"); snapshot(); }
            } catch (JSONException exception) { error("参数格式不正确"); } });
        }
        @JavascriptInterface public void saveFile(String name, String text) {
            if (text == null || text.length() > 4000000 || name == null
                    || !name.matches("butterfly-[0-9]+\\.csv")) return;
            main.post(() -> {
                if (engine.isArmed()) { error("请先收油并锁定遥控，再导出记录"); return; }
                if (pendingExport != null) { error("已有保存请求"); return; }
                pendingExport = text;
                Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("text/csv").putExtra(Intent.EXTRA_TITLE, name);
                try { startActivityForResult(intent, 99); }
                catch (Exception exception) { pendingExport = null; error("无法打开系统保存器"); }
            });
        }
    }
    boolean permissions() {
        if (Build.VERSION.SDK_INT >= 31) return checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED
            && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }
    void beginScan() {
        if (!foreground || destroyed) return;
        if (engine.isArmed()) { error("请先锁定遥控，再扫描设备"); return; }
        if (adapter == null) { error("手机不支持 BLE 蓝牙"); return; }
        if (!permissions()) {
            requestPermissions(Build.VERSION.SDK_INT >= 31 ? new String[]{Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT}
                : new String[]{Manifest.permission.ACCESS_FINE_LOCATION}, 77); return;
        }
        try {
            if (!adapter.isEnabled()) { startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), 88); return; }
            if (Build.VERSION.SDK_INT < 31) {
                LocationManager location = (LocationManager)getSystemService(LOCATION_SERVICE);
                if (location != null && !location.isProviderEnabled(LocationManager.GPS_PROVIDER)
                        && !location.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                    error("Android 8–11 扫描 BLE 还需要打开系统定位开关");
                    startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)); return;
                }
            }
            closeGatt(false); stopScan(); devices.clear(); signal.clear();
            scanner = adapter.getBluetoothLeScanner();
            if (scanner == null) { error("蓝牙扫描器尚未就绪，请重试"); return; }
            scanning = true; stage = "scanning"; lastError = "";
            scanner.startScan(null, new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(), scanCallback);
            main.postDelayed(scanTimeout, 10000); snapshot();
        } catch (Exception exception) { stopScan(); error("扫描失败：" + exception.getMessage()); }
    }
    final Runnable scanTimeout = () -> { stopScan(); notice(devices.isEmpty() ? "未找到蝴蝶；请关闭其他手机上的蓝牙连接后重试" : "扫描完成，请选择蝴蝶"); };
    final ScanCallback scanCallback = new ScanCallback() {
        @Override public void onScanResult(int type, ScanResult result) { main.post(() -> {
            if (!scanning) return;
            try {
                BluetoothDevice device = result.getDevice(); String name = device.getName();
                if (name == null && result.getScanRecord() != null) name = result.getScanRecord().getDeviceName();
                List<ParcelUuid> services = result.getScanRecord() == null ? null : result.getScanRecord().getServiceUuids();
                boolean matches = name != null && (name.toLowerCase(Locale.ROOT).contains("butterfly") || name.contains("蝴蝶"));
                if (!showAll && !matches && (services == null || !services.contains(new ParcelUuid(SERVICE)))) return;
                String addr = device.getAddress(); devices.put(addr, device); signal.put(addr, result.getRssi());
                JSONObject obj = new JSONObject();
                obj.put("name", name == null ? "未命名 BLE 设备" : name).put("address", addr).put("rssi", result.getRssi());
                event("device", obj);
            } catch (Exception exception) { error("读取扫描结果失败，请检查附近设备权限"); }
        }); }
        @Override public void onScanFailed(int code) { main.post(() -> { stopScan(); error("蓝牙扫描失败，代码 " + code); }); }
    };
    void stopScan() {
        main.removeCallbacks(scanTimeout);
        if (scanning && scanner != null) try { scanner.stopScan(scanCallback); } catch (Exception ignored) {}
        scanning = false; if ("scanning".equals(stage)) stage = "idle"; snapshot();
    }
    void connectDevice(BluetoothDevice device) {
        if (engine.isArmed() || !foreground || destroyed) return;
        stopScan(); closeGatt(false);
        try {
            deviceName = device.getName() == null ? "Kang_Butterfly" : device.getName();
            address = device.getAddress(); scanRssi = signal.containsKey(address) ? signal.get(address) : -127; stage = "connecting"; lastError = "";
            gatt = device.connectGatt(this, false, callback, BluetoothDevice.TRANSPORT_LE);
            main.postDelayed(connectTimeout, 12000); snapshot();
        } catch (Exception exception) { closeGatt(true); error("连接失败：" + exception.getMessage()); }
    }
    final Runnable connectTimeout = () -> { closeGatt(true); error("蓝牙连接超时，请确认蝴蝶未被其他手机占用"); };
    final Runnable closeDeadline = () -> { closeGatt(true); notice("连接已关闭；停止指令若未获确认，无法确认机翼已停"); };
    void stopNow(String reason) {
        engine.stop(reason); event("stopped", message(reason)); pump(); snapshot();
    }
    void stopAndDisconnect(String reason) {
        stopScan();
        if (engine.isReady()) {
            closeAfterNeutral = true; stopNow(reason);
            main.removeCallbacks(closeDeadline); main.postDelayed(closeDeadline, 750);
        } else closeGatt(true);
    }
    void closeGatt(boolean notify) {
        main.removeCallbacks(connectTimeout); main.removeCallbacks(closeDeadline);
        engine.disconnect(); busy = false; closeAfterNeutral = false; inFlight = null;
        rx = tx = null; stage = "idle"; telemetry = null;
        BluetoothGatt old = gatt; gatt = null;
        if (old != null) try { old.disconnect(); old.close(); } catch (Exception ignored) {}
        if (notify) { event("disconnected", message("蓝牙已断开，遥控已锁定")); snapshot(); }
    }
    final Runnable tick = new Runnable() {
        @Override public void run() {
            if (destroyed) return;
            long now = SystemClock.uptimeMillis();
            if (engine.expire(now)) { event("stopped", message(engine.stopReason())); snapshot(); }
            if (busy && now - sentAt > 700) {
                stopNow("蓝牙写入超时"); closeGatt(true); error("蓝牙写入超时，已断开并锁定遥控");
            } else pump();
            if (now - lastUiSnapshot >= 250) { lastUiSnapshot = now; snapshot(); }
            main.postDelayed(this, 100);
        }
    };
    void pump() {
        if (busy || !engine.isReady() || gatt == null || rx == null) return;
        if (!foreground && !closeAfterNeutral) return;
        byte[] payload = engine.nextFrame(SystemClock.uptimeMillis());
        if (payload == null) return;
        busy = true; inFlight = payload; sentAt = SystemClock.uptimeMillis();
        rx.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT); rx.setValue(payload);
        try {
            if (!gatt.writeCharacteristic(rx)) { closeGatt(true); error("发送未被蓝牙系统接受，遥控已锁定"); }
        } catch (Exception exception) { closeGatt(true); error("蓝牙写入失败，遥控已锁定"); }
    }
    void value(byte[] bytes) {
        ProtocolCodec.Telemetry sample = ProtocolCodec.parseStatus(bytes);
        if (sample == null) return;
        telemetry = sample; telemetryAt = SystemClock.uptimeMillis(); snapshot();
    }
    final BluetoothGattCallback callback = new BluetoothGattCallback() {
        @Override public void onConnectionStateChange(BluetoothGatt g, int status, int next) { main.post(() -> {
            if (g != gatt) return;
            if (!foreground) { closeGatt(true); return; }
            if (status == BluetoothGatt.GATT_SUCCESS && next == BluetoothProfile.STATE_CONNECTED) {
                stage = "subscribing";
                if (!g.discoverServices()) { closeGatt(true); error("无法发现飞控服务"); }
                snapshot();
            } else if (next == BluetoothProfile.STATE_DISCONNECTED || status != BluetoothGatt.GATT_SUCCESS) {
                closeGatt(true); if (status != BluetoothGatt.GATT_SUCCESS) error("蓝牙连接中断，状态 " + status);
            }
        }); }
        @Override public void onServicesDiscovered(BluetoothGatt g, int status) { main.post(() -> {
            if (g != gatt) return;
            if (!foreground) { closeGatt(true); return; }
            BluetoothGattService service = g.getService(SERVICE);
            if (status != BluetoothGatt.GATT_SUCCESS || service == null) { closeGatt(true); error("设备没有当前蝴蝶的 BLE 服务"); return; }
            if (service.getCharacteristic(BINARY_DEBUG) != null) { closeGatt(true); error("检测到另一版二进制飞控，不能使用此遥控协议"); return; }
            rx = service.getCharacteristic(RX); tx = service.getCharacteristic(TX);
            if (rx == null || tx == null || (rx.getProperties() & BluetoothGattCharacteristic.PROPERTY_WRITE) == 0
                    || (tx.getProperties() & BluetoothGattCharacteristic.PROPERTY_NOTIFY) == 0) {
                closeGatt(true); error("飞控的读写特征与当前协议不匹配"); return;
            }
            BluetoothGattDescriptor descriptor = tx.getDescriptor(CCCD);
            if (descriptor == null || !g.setCharacteristicNotification(tx, true)) { closeGatt(true); error("无法订阅飞控状态"); return; }
            descriptor.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
            if (!g.writeDescriptor(descriptor)) { closeGatt(true); error("飞控状态订阅未被接受"); }
        }); }
        @Override public void onDescriptorWrite(BluetoothGatt g, BluetoothGattDescriptor descriptor, int status) { main.post(() -> {
            if (g != gatt) return;
            if (!foreground) { closeGatt(true); return; }
            if (status != BluetoothGatt.GATT_SUCCESS) { closeGatt(true); error("订阅状态失败，代码 " + status); return; }
            main.removeCallbacks(connectTimeout);
            stage = "ready"; telemetry = null; telemetryAt = lastAck = ackCount = 0;
            trimAck[0] = trimAck[1] = 0; connectedAt = SystemClock.uptimeMillis();
            engine.connect(connectedAt); notice("已连接；油门归零后可解锁遥控"); pump(); snapshot();
        }); }
        @Override public void onCharacteristicWrite(BluetoothGatt g, BluetoothGattCharacteristic characteristic, int status) { main.post(() -> {
            if (g != gatt || !busy) return;
            byte[] frame = inFlight; busy = false; inFlight = null;
            if (status != BluetoothGatt.GATT_SUCCESS) {
                closeGatt(true); error("指令未获蓝牙确认，已断开；微调不会自动重发"); return;
            }
            lastAck = SystemClock.uptimeMillis(); ackCount++;
            if (frame != null) {
                for (int i = 0; i < 4; i++) if (frame[12 + i] == '1') trimAck[i / 2] += i % 2 == 0 ? 1 : -1;
                JSONObject sent = new JSONObject();
                try { sent.put("frame", new String(frame, StandardCharsets.US_ASCII).trim()).put("ack", ackCount); event("ack", sent); }
                catch (JSONException ignored) {}
                if (closeAfterNeutral && ProtocolCodec.throttle(frame) == 0) {
                    closeGatt(true); notice("停止指令获蓝牙确认，连接已关闭"); return;
                }
            }
            if (!engine.isArmed() && frame != null && ProtocolCodec.throttle(frame) != 0) pump();
        }); }
        @Override public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic characteristic) {
            final byte[] bytes = characteristic.getValue() == null ? null : characteristic.getValue().clone();
            main.post(() -> { if (g == gatt && characteristic.getUuid().equals(TX)) value(bytes); });
        }
        @Override public void onReadRemoteRssi(BluetoothGatt g, int rssi, int status) {
            main.post(() -> { if (g == gatt && status == BluetoothGatt.GATT_SUCCESS) { scanRssi = rssi; snapshot(); } });
        }
    };
    @Override public void onRequestPermissionsResult(int request, String[] names, int[] grants) {
        super.onRequestPermissionsResult(request, names, grants);
        if (request == 77) { if (permissions()) main.postDelayed(this::beginScan, 250); else error("需要附近设备权限；Android 8–11 还需要定位权限"); }
    }
    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 88 && result == RESULT_OK) main.postDelayed(this::beginScan, 250);
        if (request == 99) {
            final String text = pendingExport; pendingExport = null;
            if (result != RESULT_OK || data == null || data.getData() == null || text == null) { notice("已取消导出，记录仍保留"); return; }
            final Uri uri = data.getData();
            new Thread(() -> {
                try (OutputStream stream = getContentResolver().openOutputStream(uri)) {
                    if (stream == null) throw new IOException("empty stream");
                    stream.write(text.getBytes(StandardCharsets.UTF_8)); main.post(() -> notice("操控记录已保存"));
                } catch (Exception exception) { main.post(() -> error("保存失败，记录仍保留，可重试")); }
            }, "butterfly-export").start();
        }
    }
    @Override protected void onResume() { super.onResume(); foreground = true; engine.stop("返回界面后等待重新解锁"); if (web != null) snapshot(); }
    @Override protected void onPause() { foreground = false; stopAndDisconnect("切到后台，停止并锁定"); super.onPause(); }
    @Override public void onBackPressed() { if (engine.isArmed()) stopNow("返回键停止"); else super.onBackPressed(); }
    @Override protected void onDestroy() {
        destroyed = true; main.removeCallbacksAndMessages(null); stopScan(); closeGatt(false);
        if (web != null) { web.removeJavascriptInterface("Pilot"); web.destroy(); web = null; }
        super.onDestroy();
    }
}