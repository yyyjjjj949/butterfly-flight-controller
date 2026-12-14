package cn.butterfly.pilot;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
/** Executable host JVM tests. No Android hardware or external dependencies. */
public final class ControlTests {
  static int assertions=0;
  static void check(boolean ok,String label){assertions++;if(!ok)throw new AssertionError(label);}
  static String text(byte[] b){return new String(b,StandardCharsets.US_ASCII);}
  static int chan(byte[] b,int at){return Integer.parseInt(text(b).substring(at,at+3));}
  static void throwsRange(Runnable r){boolean thrown=false;try{r.run();}catch(IllegalArgumentException e){thrown=true;}check(thrown,"range rejected");}
  static void zero(byte[] b,String reason){check(chan(b,3)==0,reason);}
  public static void main(String[] args){
    byte[] f=ProtocolCodec.encode(9,7,123,88,-1);
    check(f.length==20,"20 bytes incl CRLF");
    check(text(f).equals("007009123088000000\r\n"),"verified yaw thr roll pitch ASCII order");
    check(text(ProtocolCodec.neutral()).equals("100000100100000000\r\n"),"exact stop frame");
    for(int i=0;i<4;i++){f=ProtocolCodec.encode(0,100,100,100,i);for(int j=0;j<6;j++)check(f[12+j]==(j==i?'1':'0'),"one trim bit, reserved flags zero");}
    throwsRange(()->ProtocolCodec.encode(-1,0,0,0,-1));throwsRange(()->ProtocolCodec.encode(201,0,0,0,-1));
    throwsRange(()->ProtocolCodec.encode(0,201,0,0,-1));throwsRange(()->ProtocolCodec.encode(0,0,201,0,-1));throwsRange(()->ProtocolCodec.encode(0,0,0,201,-1));throwsRange(()->ProtocolCodec.encode(0,0,0,0,4));
    ProtocolCodec.Telemetry t=ProtocolCodec.parseStatus("83%,0.0,0.0,0.0".getBytes(StandardCharsets.US_ASCII));
    check(t!=null&&t.batteryPercent==83,"battery from real status shape");check(t.reserved.length==3&&t.reserved[0].equals("0.0"),"placeholders remain reserved");
    for(String bad:new String[]{"101%,0,0,0","-1%,0,0,0","83,0,0,0","NaN%,0,0,0","83%,0,0","83%,x,0,0"})check(ProtocolCodec.parseStatus(bad.getBytes(StandardCharsets.US_ASCII))==null,"bad telemetry rejected");
    check(ProtocolCodec.parseStatus(null)==null,"null telemetry");check(ProtocolCodec.parseStatus(new byte[129])==null,"oversize telemetry");
    ControlEngine e=new ControlEngine();check(!e.arm(100),"disconnected cannot arm");check(e.nextFrame(100)==null,"disconnected cannot send");
    e.connect(1000);check(!e.isArmed(),"connect locked");zero(e.nextFrame(1000),"connect sends neutral");
    e.controls(120,100,100,100,1010);check(!e.arm(1010),"high throttle cannot arm");e.controls(0,100,100,100,1020);check(!e.arm(1521),"stale input cannot arm");
    e.controls(0,100,100,100,1600);check(e.arm(1600),"fresh zero throttle arms");e.controls(200,120,200,0,1610);f=e.nextFrame(1610);check(chan(f,3)==140,"native 70 percent cap");check(chan(f,0)==120,"amplitude independent");check(chan(f,6)==160&&chan(f,9)==40,"rate limits opposite directions");
    check(!e.configure(200,1,0,false,false),"configuration blocked while armed");check(!e.trim(0),"trim blocked while armed");
    e.controls(200,100,100,100,1700);check(!e.expire(2200),"500ms boundary stays valid");check(e.expire(2201),"watchdog stops after 500ms");zero(e.nextFrame(2201),"watchdog zero throttle");check(!e.isArmed(),"watchdog locks");
    e.controls(0,100,100,100,2300);check(e.arm(2300),"new arm explicit");e.controls(180,100,150,150,2310);e.controls(200,100,200,200,2305);f=e.nextFrame(2310);check(chan(f,6)==123,"old input discarded, expo center response");
    e.stop("test emergency");zero(e.nextFrame(2311),"emergency clears throttle");check(!e.isArmed(),"stop locks");check(e.trim(0),"trim accepted while locked");f=e.nextFrame(2311);check(f[12]=='1',"trim sent once");check(e.nextFrame(2312)[12]=='0',"trim not repeated");
    for(int i=0;i<8;i++)check(e.trim(i%4),"bounded trim queue accepts");check(!e.trim(0),"queue capacity enforced");e.stop("clear");check(e.trimQueueSize()==0,"stop clears pending trims");
    check(!e.configure(101,.6,.3,false,false),"too-low cap rejected");check(!e.configure(201,.6,.3,false,false),"too-high cap rejected");check(!e.configure(140,Double.NaN,.3,false,false),"NaN rate rejected");check(!e.configure(140,.6,Double.POSITIVE_INFINITY,false,false),"nonfinite expo rejected");
    check(e.configure(200,1,0,true,true),"reverse config accepted");e.controls(0,100,100,100,2400);check(e.arm(2400),"arm after setup");e.controls(200,100,180,30,2410);f=e.nextFrame(2410);check(chan(f,6)==20&&chan(f,9)==170,"reverse both axes");
    e.disconnect();check(!e.isReady()&&!e.isArmed(),"disconnect locks");check(e.nextFrame(2420)==null,"no frames after disconnect");e.connect(2500);zero(e.nextFrame(2500),"reconnect does not replay high throttle");check(!e.isArmed(),"reconnect requires explicit arm");
    e.controls(-20,220,-80,400,2510);check(e.arm(2510),"input clamped for arm");f=e.nextFrame(2510);check(chan(f,0)==200&&chan(f,6)==200&&chan(f,9)==0,"clamped channels after reversal");
    check(e.expire(2509),"clock reversal locks");zero(e.nextFrame(2509),"clock reversal neutral");
    for(int thr=0;thr<=200;thr++){for(int amp:new int[]{0,99,100,200}){f=ProtocolCodec.encode(thr,amp,200-thr,thr,-1);check(f.length==20&&chan(f,3)==thr&&chan(f,0)==amp&&f[16]=='0'&&f[17]=='0'&&f[18]=='\r'&&f[19]=='\n',"full channel-range encoding");}}
    System.out.println("PASS "+assertions+" assertions: codec, gates, trim pulses, cap, expo/reversal, watchdog, reconnect, telemetry.");
  }
}
