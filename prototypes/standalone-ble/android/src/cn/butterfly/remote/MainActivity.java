package cn.butterfly.remote;

import android.Manifest;
import android.app.*;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.*;
import android.webkit.*;
import android.view.WindowManager;
import android.widget.ArrayAdapter;
import org.json.JSONObject;
import java.util.*;

/** Offline WebView UI + native BLE. No server, account or internet permission. */
public class MainActivity extends Activity {
  static final UUID SERVICE=UUID.fromString("6e400001-b5a3-f393-e0a9-e50e24dcca9e");
  static final UUID RX=UUID.fromString("6e400002-b5a3-f393-e0a9-e50e24dcca9e");
  static final UUID TX=UUID.fromString("6e400003-b5a3-f393-e0a9-e50e24dcca9e");
  static final UUID DBG=UUID.fromString("6e400004-b5a3-f393-e0a9-e50e24dcca9e");
  static final UUID CCCD=UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
  final Handler ui=new Handler(Looper.getMainLooper());
  WebView web; BluetoothAdapter adapter; BluetoothLeScanner scanner;
  BluetoothGatt gatt; BluetoothGattCharacteristic rx,tx,debug;
  boolean ready=false,pendingWrite=false,scanning=false,destroyed=false;
  String pendingExport=null;
  AlertDialog chooser; ArrayAdapter<String> items;
  final ArrayList<BluetoothDevice> devices=new ArrayList<>();
  final Runnable scanTimeout=()->{stopScan();if(devices.isEmpty())error("没有发现 Butterfly-BLE-v1，请确认已烧录新程序且已供电");};
  final Runnable writeTimeout=()->{finishWrite(false);closeGatt(true);};
  final Runnable connectTimeout=()->{error("蓝牙连接超时，请靠近飞控后重试");closeGatt(true);};

  @Override public void onCreate(Bundle saved){
    super.onCreate(saved);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    getWindow().setStatusBarColor(0xfff2efe5); getWindow().setNavigationBarColor(0xfff2efe5);
    BluetoothManager manager=(BluetoothManager)getSystemService(BLUETOOTH_SERVICE);
    adapter=manager==null?null:manager.getAdapter();
    web=new WebView(this);
    web.setBackgroundColor(0xfff2efe5);
    WebSettings s=web.getSettings(); s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);
    s.setAllowFileAccess(true);s.setAllowContentAccess(false);
    s.setAllowFileAccessFromFileURLs(false);s.setAllowUniversalAccessFromFileURLs(false);
    web.addJavascriptInterface(new Bridge(),"NativeBLE");
    web.setWebViewClient(new WebViewClient(){
      @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){return true;}
      @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){
        if(!r.getUrl().toString().startsWith("file:///android_asset/"))
          return new WebResourceResponse("text/plain","utf-8",new java.io.ByteArrayInputStream(new byte[0]));
        return null;
      }
    });
    setContentView(web);web.loadUrl("file:///android_asset/index.html");
  }
  void js(String code){if(!destroyed&&web!=null)web.evaluateJavascript(code,null);}
  void error(String text){js("window.onNativeError&&window.onNativeError("+JSONObject.quote(text)+")");}
  class Bridge {
    @JavascriptInterface public void connect(){ui.post(()->beginConnect());}
    @JavascriptInterface public void disconnect(){ui.post(()->{stopScan();if(chooser!=null)chooser.dismiss();closeGatt(true);});}
    @JavascriptInterface public void write(String hex){ui.post(()->send(hex));}
    @JavascriptInterface public void saveFile(String name,String text,String mime){ui.post(()->{
      if(pendingExport!=null||text.length()>8_000_000){js("window.onNativeExport('导出请求过大或已有请求进行中')");return;}
      if(!name.matches("butterfly-flight-[0-9]+\\.(csv|json)"))return;
      pendingExport=text;
      Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
        .setType(mime.equals("application/json")?"application/json":"text/csv").putExtra(Intent.EXTRA_TITLE,name);
      try{startActivityForResult(intent,99);}catch(Exception e){pendingExport=null;js("window.onNativeExport('无法打开系统文件保存器')");}
    });}
  }
  boolean permissions(){
    if(Build.VERSION.SDK_INT>=31)return checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN)==PackageManager.PERMISSION_GRANTED&&checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)==PackageManager.PERMISSION_GRANTED;
    return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED;
  }
  void beginConnect(){
    if(adapter==null){error("此手机不支持 BLE 蓝牙");return;}
    if(!permissions()){
      requestPermissions(Build.VERSION.SDK_INT>=31?new String[]{Manifest.permission.BLUETOOTH_SCAN,Manifest.permission.BLUETOOTH_CONNECT}:new String[]{Manifest.permission.ACCESS_FINE_LOCATION},77);return;
    }
    if(!adapter.isEnabled()){startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE),88);return;}
    startScan();
  }
  @Override public void onRequestPermissionsResult(int request,String[] names,int[] grants){
    super.onRequestPermissionsResult(request,names,grants);
    if(request==77){if(permissions())beginConnect();else error("需要附近设备权限；Android 6–11 还需要定位权限及系统定位开关");}
  }
  @Override protected void onActivityResult(int request,int result,Intent data){
    super.onActivityResult(request,result,data);
    if(request==88){if(result==RESULT_OK)beginConnect();else error("请开启蓝牙后重试");}
    if(request==99){
      String text=pendingExport;pendingExport=null;
      if(result!=RESULT_OK||data==null||data.getData()==null||text==null){js("window.onNativeExport('已取消导出，记录仍保留')");return;}
      android.net.Uri uri=data.getData();
      new Thread(()->{
        try(java.io.OutputStream stream=getContentResolver().openOutputStream(uri)){
          if(stream==null)throw new java.io.IOException("no output stream");
          stream.write(text.getBytes(java.nio.charset.StandardCharsets.UTF_8));
          ui.post(()->js("window.onNativeExport('调试记录已保存')"));
        }catch(Exception e){ui.post(()->js("window.onNativeExport('保存失败，记录仍保留，可重试')"));}
      },"debug-export").start();
    }
  }
  void startScan(){
    stopScan();closeGatt(false);devices.clear();
    scanner=adapter.getBluetoothLeScanner();
    if(scanner==null){error("无法启动蓝牙扫描");return;}
    items=new ArrayAdapter<>(this,android.R.layout.simple_list_item_1,new ArrayList<String>());
    chooser=new AlertDialog.Builder(this).setTitle("选择你的蝴蝶飞控")
      .setAdapter(items,(dialog,index)->{if(index>=devices.size())return;BluetoothDevice d=devices.get(index);stopScan();connectDevice(d);})
      .setNegativeButton("取消",(dialog,which)->{stopScan();js("window.onNativeDisconnected()");})
      .setOnCancelListener(dialog->{stopScan();js("window.onNativeDisconnected()");}).create();
    chooser.show();scanning=true;
    try{
      scanner.startScan(Collections.singletonList(new ScanFilter.Builder().setServiceUuid(new ParcelUuid(SERVICE)).build()),new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),scanCallback);
      ui.postDelayed(scanTimeout,10000);
    }catch(Exception e){stopScan();error("扫描失败："+e.getMessage());}
  }
  final ScanCallback scanCallback=new ScanCallback(){
    @Override public void onScanResult(int type,ScanResult result){ui.post(()->{
      if(!scanning)return;
      BluetoothDevice d=result.getDevice();
      for(BluetoothDevice old:devices)if(old.getAddress().equals(d.getAddress()))return;
      devices.add(d);String name=d.getName();
      items.add((name==null?"Butterfly BLE":name)+"\n"+d.getAddress()+"  ·  "+result.getRssi()+" dBm");
    });}
    @Override public void onScanFailed(int code){ui.post(()->{stopScan();error("蓝牙扫描失败，错误 "+code);});}
  };
  void stopScan(){
    ui.removeCallbacks(scanTimeout);
    if(scanning&&scanner!=null)try{scanner.stopScan(scanCallback);}catch(Exception ignored){}
    scanning=false;
  }
  void connectDevice(BluetoothDevice d){
    closeGatt(false);
    try{gatt=d.connectGatt(this,false,callback,BluetoothDevice.TRANSPORT_LE);ui.postDelayed(connectTimeout,12000);}
    catch(Exception e){error("连接失败："+e.getMessage());}
  }
  void closeGatt(boolean notify){
    ui.removeCallbacks(connectTimeout);ui.removeCallbacks(writeTimeout);
    ready=false;rx=tx=debug=null;finishWrite(false);
    BluetoothGatt old=gatt;gatt=null;
    if(old!=null)try{old.disconnect();old.close();}catch(Exception ignored){}
    if(notify)js("window.onNativeDisconnected&&window.onNativeDisconnected()");
  }
  void send(String hex){
    if(!ready||gatt==null||rx==null||pendingWrite||!hex.matches("[0-9a-fA-F]{40}")){
      js("window.onNativeWrite(false)");return;
    }
    byte[] b=new byte[20];for(int i=0;i<20;i++)b[i]=(byte)Integer.parseInt(hex.substring(i*2,i*2+2),16);
    pendingWrite=true;rx.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);rx.setValue(b);
    try{if(!gatt.writeCharacteristic(rx)){finishWrite(false);return;}ui.postDelayed(writeTimeout,650);}
    catch(Exception e){finishWrite(false);closeGatt(true);}
  }
  void finishWrite(boolean ok){
    if(!pendingWrite)return;
    pendingWrite=false;ui.removeCallbacks(writeTimeout);js("window.onNativeWrite("+ok+")");
  }
  void value(byte[] bytes){
    if(bytes==null||bytes.length!=20)return;
    StringBuilder h=new StringBuilder();for(byte b:bytes)h.append(String.format(Locale.ROOT,"%02x",b&255));
    String callback=(bytes[0]&255)==0xb3?"onNativeDebug":"onNativeTelemetry";
    js("window."+callback+"&&window."+callback+"("+JSONObject.quote(h.toString())+")");
  }
  final BluetoothGattCallback callback=new BluetoothGattCallback(){
    @Override public void onConnectionStateChange(BluetoothGatt g,int status,int next){ui.post(()->{
      if(g!=gatt)return;
      if(status==BluetoothGatt.GATT_SUCCESS&&next==BluetoothProfile.STATE_CONNECTED){if(!g.discoverServices()){error("服务发现失败");closeGatt(true);}}
      else if(next==BluetoothProfile.STATE_DISCONNECTED||status!=BluetoothGatt.GATT_SUCCESS){closeGatt(true);}
    });}
    @Override public void onServicesDiscovered(BluetoothGatt g,int status){ui.post(()->{
      if(g!=gatt)return;
      BluetoothGattService service=g.getService(SERVICE);
      if(status!=BluetoothGatt.GATT_SUCCESS||service==null){error("这不是 Butterfly BLE v1 固件");closeGatt(true);return;}
      rx=service.getCharacteristic(RX);tx=service.getCharacteristic(TX);debug=service.getCharacteristic(DBG);
      BluetoothGattDescriptor cccd=tx==null?null:tx.getDescriptor(CCCD);
      if(rx==null||tx==null||debug==null||cccd==null||!g.setCharacteristicNotification(tx,true)||!g.setCharacteristicNotification(debug,true)){error("遥控蓝牙服务不完整");closeGatt(true);return;}
      cccd.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
      if(!g.writeDescriptor(cccd)){error("无法订阅飞控状态");closeGatt(true);}
    });}
    @Override public void onDescriptorWrite(BluetoothGatt g,BluetoothGattDescriptor d,int status){ui.post(()->{
      if(g!=gatt)return;
      if(status!=BluetoothGatt.GATT_SUCCESS){error("状态订阅失败");closeGatt(true);return;}
      if(d.getCharacteristic().getUuid().equals(TX)) {
        BluetoothGattDescriptor debugCccd=debug==null?null:debug.getDescriptor(CCCD);
        if(debugCccd==null){error("调试服务不完整");closeGatt(true);return;}
        debugCccd.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
        if(!g.writeDescriptor(debugCccd)){error("无法订阅调试状态");closeGatt(true);}
        return;
      }
      ui.removeCallbacks(connectTimeout);ready=true;js("window.onNativeConnected()");
      // Firmware also notifies every 100 ms; this read obtains the session immediately.
      g.readCharacteristic(tx); // notifications stream DBG; never overlap GATT reads
    });}
    @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int status){ui.post(()->{if(g==gatt&&c.getUuid().equals(RX))finishWrite(status==BluetoothGatt.GATT_SUCCESS);});}
    @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int status){byte[] b=c.getValue();ui.post(()->{if(g==gatt&&status==BluetoothGatt.GATT_SUCCESS)value(b);});}
    @Override public void onCharacteristicChanged(BluetoothGatt g,BluetoothGattCharacteristic c){byte[] b=c.getValue();ui.post(()->{if(g==gatt)value(b);});}
    @Override public void onCharacteristicChanged(BluetoothGatt g,BluetoothGattCharacteristic c,byte[] b){ui.post(()->{if(g==gatt)value(b);});}
  };
  @Override protected void onPause(){
    // Native lifecycle protection does not depend on WebView timers continuing.
    js("window.onNativePause&&window.onNativePause()");stopScan();
    if(chooser!=null)chooser.dismiss();
    closeGatt(true);super.onPause();
  }
  @Override protected void onDestroy(){destroyed=true;stopScan();closeGatt(false);if(web!=null){web.removeJavascriptInterface("NativeBLE");web.destroy();}super.onDestroy();}
}
