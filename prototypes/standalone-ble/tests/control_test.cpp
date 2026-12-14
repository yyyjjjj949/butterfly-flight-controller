#include <cassert>
#include <cstdio>
#include <cstring>
#include <random>
#include "../firmware/ButterflyBLE/ControlCore.h"
using namespace bfly;
ImuState healthy(){ ImuState i; i.present=i.calibrated=i.healthy=true; return i; }
struct Frame {
 uint8_t b[20]={0xB1,1,CONTROL,2};
 Frame(uint32_t nonce,uint32_t seq,uint8_t op=CONTROL,int throttle=0,int roll=0,int pitch=0,uint8_t flags=2){
   b[2]=op;b[3]=flags;put32(b+4,nonce);put32(b+8,seq);put16(b+12,throttle);put16(b+14,roll);put16(b+16,pitch);
 }
};
bool rx(Controller &c,Frame f,uint32_t t,ImuState i=healthy()){return c.receive(f.b,20,t,t,i);}
void arm(Controller &c,uint32_t nonce,uint32_t time=100,uint32_t seq=1){
 c.beginSession(nonce);assert(rx(c,Frame(nonce,seq),time));
 assert(rx(c,Frame(nonce,seq+1,ARM),time+1));assert(c.state==ARMED);
}
int main(){
 auto imu=healthy();
 {
  Controller c; c.beginSession(12);rx(c,Frame(12,1),0);assert(!rx(c,Frame(12,2,ARM),1));assert(c.state!=ARMED);
  assert(c.fault==BOARD_UNVERIFIED);
 }
 {
  Controller c({true,false,1});c.beginSession(12);
  assert(!rx(c,Frame(12,1,ARM),100)); // no preceding control
  assert(rx(c,Frame(12,2,CONTROL,1000),101));
  assert(!rx(c,Frame(12,3,ARM),102)); // high previous throttle
  assert(rx(c,Frame(12,4),103));
  auto missing=imu;missing.calibrated=false;
  assert(!rx(c,Frame(12,5,ARM),104,missing));
  assert(rx(c,Frame(12,6,ARM),105));
  assert(c.state==ARMED);
  assert(rx(c,Frame(12,7,CONTROL,1000,1000,-1000,3),110));
  c.step(115,.005f,imu);assert(!c.assistActive); // not bench verified
  uint32_t last=c.lastControl;
  assert(!rx(c,Frame(12,7,CONTROL,1000),200));assert(c.lastControl==last); // duplicate
  assert(!rx(c,Frame(12,6),201)); // reordered
  assert(!rx(c,Frame(99,8),202)); // wrong session
  Frame stale(12,8);assert(!c.receive(stale.b,20,0,203,imu));
  c.step(460,.005f,imu);assert(c.state==FAILSAFE&&c.fault==LINK_LOST);
  assert(rx(c,Frame(12,9),461));c.step(462,.005f,imu);assert(c.state!=ARMED);
  assert(rx(c,Frame(12,10,ARM),463));assert(c.state==ARMED); // deliberate recovery only
  assert(rx(c,Frame(12,11,CONTROL,0,0,0,0),464));assert(c.state!=ARMED);
 }
 {
  Controller c({true,true,1});arm(c,123);
  uint32_t seq=3;float priorL=90,priorR=90;
  std::mt19937 rng(17);
  for(uint32_t t=110;t<30110;t+=5){
   if(t%50==10)assert(rx(c,Frame(123,seq++,CONTROL,1+rng()%1000,int(rng()%2001)-1000,int(rng()%2001)-1000,3),t));
   imu.roll=float(int(rng()%4001)-2000)/100;imu.pitch=0;imu.gx=float(int(rng()%1001)-500)/10;
   c.step(t,.005f,imu);assert(c.state==ARMED);
   assert(c.left>=60&&c.left<=120&&c.right>=60&&c.right<=120);
   assert(fabsf(c.left-priorL)<=1.801f&&fabsf(c.right-priorR)<=1.801f);
   priorL=c.left;priorR=c.right;
  }
  assert(c.assistActive);
  assert(rx(c,Frame(123,seq++,CONTROL,0,1000,1000,3),30115));
  for(uint32_t t=30115;t<30265;t+=5)c.step(t,.005f,imu);
  assert(c.left==90&&c.right==90); // zero throttle ignores residual differential
 }
 imu=healthy();
 {
  Controller c({true,true,1});arm(c,4);c.disconnected();assert(c.state!=ARMED);
  c.beginSession(5);assert(!rx(c,Frame(4,3,ARM),120));assert(c.state!=ARMED);
  // Emergency stop remains available even if client has lost the session nonce.
  assert(rx(c,Frame(999,0,STOP),121));assert(c.fault==EMERGENCY_STOP);
 }
 {
  Controller c({true,false,1});arm(c,4);c.step(110,.05f,imu);assert(c.fault==LOOP_OVERRUN);
  arm(c,5);auto lost=imu;lost.healthy=false;c.step(110,.005f,lost);assert(c.fault==IMU_LOST);
  arm(c,6);auto tilt=imu;tilt.roll=56;
  c.step(110,.005f,tilt);assert(c.state==ARMED);c.step(210,.005f,tilt);assert(c.fault==EXCESS_TILT);
 }
 {
  Controller c({true,false,1});arm(c,7);
  assert(!rx(c,Frame(7,3,CALIBRATE,0,0,0,0),110));assert(!c.calibrationRequested);
  rx(c,Frame(7,4,STOP),111);
  assert(rx(c,Frame(7,5,CALIBRATE,0,0,0,0),112));assert(c.calibrationRequested);
  rx(c,Frame(7,6,STOP),113);assert(!c.calibrationRequested);
  assert(rx(c,Frame(7,7,CALIBRATE,0,0,0,0),114));
  c.calibrationStarted();assert(!rx(c,Frame(7,8,ARM),115));
  c.calibrationFinished(false);assert(c.fault==CALIBRATION_REJECTED);
 }
 {
  Controller c({true,false,1});arm(c,8,0xfffffff0u,0xfffffffeu);
  assert(rx(c,Frame(8,0),0xfffffff2u));
  c.step(20,.005f,imu);assert(c.state==ARMED); // millis rollover
  assert(!rx(c,Frame(8,0xffffffffu),21)); // stale across sequence rollover
  c.step(400,.005f,imu);assert(c.fault==LINK_LOST);
 }
 {
  Controller c({true,false,1});arm(c,10);
  std::mt19937 rng(42);
  for(uint32_t seq=3;seq<10003;seq++){
   Frame f(10,seq,CONTROL,500);switch(seq%6){
    case 0:f.b[3]=4;break;case 1:f.b[18]=1;break;case 2:put16(f.b+12,1001+rng()%64000);break;
    case 3:put16(f.b+14,1001+rng()%31000);break;case 4:put16(f.b+16,-1001-int(rng()%31000));break;
    case 5:f.b[1]=2;break;
   }
   assert(!c.receive(f.b,20,110,110,imu));assert(c.lastControl==100);
  }
  uint8_t telemetry[20];c.telemetry(telemetry,110,imu);assert(telemetry[0]==0xB2&&telemetry[5]==255&&u32(telemetry+16)==10);
 }
 puts("PASS: arming, replay, stale queues, reconnect, deadman, link loss, timer wrap, 6000 bounded control steps, IMU failure, tilt, calibration interlock, 10000 malformed packets");
}
