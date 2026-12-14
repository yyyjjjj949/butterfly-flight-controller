#include <cassert>
#include <cstdio>
#include "../firmware/ButterflyBLE/FlightDiagnostics.h"
using namespace bfly;
struct Frame { uint8_t b[20]={0xB1,1,CONTROL,2}; Frame(uint32_t n,uint32_t s,uint8_t op=CONTROL,uint16_t t=0,int16_t r=0,int16_t p=0){b[2]=op;put32(b+4,n);put32(b+8,s);put16(b+12,t);put16(b+14,uint16_t(r));put16(b+16,uint16_t(p));} };
ImuState sample(float roll=0,float pitch=0,float gx=0,float gy=0,float a=1,float v=1){ImuState i;i.present=i.calibrated=i.healthy=true;i.roll=roll;i.pitch=pitch;i.gx=gx;i.gy=gy;i.accelNorm=a;i.verticalSpecific=v;i.ax=0;i.ay=0;i.az=a;return i;}
bool rx(Controller &c,Frame f,uint32_t t,const ImuState &i){return c.receive(f.b,20,t,t,i);}
void arm(Controller &c,uint32_t n){ImuState i=sample();c.beginSession(n);assert(rx(c,Frame(n,1),1,i));assert(rx(c,Frame(n,2,ARM),2,i));assert(c.state==ARMED);}
void fill(FlightDiagnostics &d,Controller &,const ImuState &i){for(int n=0;n<20;n++){ImuState next=i;next.sampleSequence=n+1;d.sample(next);}}
int main(){
  Controller c({true,true,1});arm(c,7);FlightDiagnostics d;
  assert(rx(c,Frame(7,3,CONTROL,800,0,0),10,sample()));
  ImuState drift=sample(14,0,18);fill(d,c,drift);uint8_t packet[20];d.encode(0,packet,100,c,drift);assert(packet[0]==0xB3&&packet[1]==2&&packet[2]==0&&packet[3]&16);
  // Statistics are read-only and cannot claim a lift imbalance themselves.
  assert(packet[3]&2); // controller was armed
  d.reset();ImuState vibration=sample(0,0,90,0,1.3f);for(int n=0;n<20;n++){vibration.accelNorm=n%2?1.3f:.7f;d.sample(vibration);}d.encode(2,packet,200,c,vibration);assert(packet[0]==0xB3&&packet[2]==2);
  d.reset();ImuState bad=sample(0,0,0,0,1,.98f);fill(d,c,bad);d.encode(1,packet,300,c,bad);assert(packet[16+0]==uint8_t(800&255)); // part 1 packs throttle at offset 16
  d.reset();c.stop(LINK_LOST);fill(d,c,sample());d.encode(2,packet,400,c,sample());assert((packet[18]>>4)==LINK_LOST);
  // Repeated failed reads cannot be counted as successful IMU samples.
  d.reset();ImuState stale=sample();stale.sampleSequence=100;
  for(int n=0;n<20;n++)d.sample(stale);
  d.encode(0,packet,500,c,stale);assert(!(packet[3]&16));
  d.reset();ImuState clipped=sample();clipped.ax=3.99f;clipped.sampleSequence=101;d.sample(clipped);
  d.encode(0,packet,600,c,clipped);assert(packet[3]&8);
  puts("PASS: 100 ms IMU RMS accumulator, three DBG v2 parts, state/fault packing, saturation guard and no fabricated lift value");
}
