#pragma once
#include <stdint.h>
#include <stddef.h>
#include <math.h>

namespace bfly {
constexpr uint32_t LINK_TIMEOUT_MS = 350;
constexpr uint32_t QUEUE_MAX_AGE_MS = 150;
enum State : uint8_t { LOCKED, READY, ARMED, FAILSAFE, CALIBRATING };
enum Fault : uint8_t { OK, BOARD_UNVERIFIED, IMU_NOT_READY, LINK_LOST,
  DEADMAN_RELEASED, EMERGENCY_STOP, IMU_LOST, LOOP_OVERRUN, EXCESS_TILT,
  QUEUE_OVERFLOW, CALIBRATION_REJECTED, LINK_DISCONNECTED, ARM_REJECTED };
enum Op : uint8_t { CONTROL=1, ARM=2, STOP=3, CALIBRATE=4 };
inline float clamp(float v,float lo,float hi) { return v<lo?lo:(v>hi?hi:v); }
inline float approach(float a,float b,float d) { return a+clamp(b-a,-d,d); }
inline uint16_t u16(const uint8_t *p) { return uint16_t(p[0])|(uint16_t(p[1])<<8); }
inline uint32_t u32(const uint8_t *p) { return uint32_t(u16(p))|(uint32_t(u16(p+2))<<16); }
inline void put16(uint8_t *p,uint16_t n) { p[0]=n; p[1]=n>>8; }
inline void put32(uint8_t *p,uint32_t n) { put16(p,n); put16(p+2,n>>16); }
struct ImuState {
  bool present=false, calibrated=false, healthy=false;
  float roll=0,pitch=0,gx=0,gy=0,gz=0;
  float ax=0,ay=0,az=0,accelNorm=0,verticalSpecific=0;
  uint32_t sampleSequence=0;
};
struct Settings { bool outputsVerified=false, assistVerified=false; float assistSign=1; };
struct Command { uint16_t throttle=0; int16_t roll=0,pitch=0; bool deadman=false,assist=false; };

class Controller {
 public:
  explicit Controller(Settings cfg={}):cfg_(cfg) { fault=cfg.outputsVerified?OK:BOARD_UNVERIFIED; }
  State state=LOCKED;
  Fault fault=OK;
  float left=90,right=90;
  bool assistActive=false, calibrationRequested=false;
  bool connected=false;
  uint32_t nonce=0;
  uint32_t lastControl=0;
  bool hasControl=false;
  uint16_t throttleCommand() const { return cmd_.throttle; }
  int16_t rollCommand() const { return cmd_.roll; }
  int16_t pitchCommand() const { return cmd_.pitch; }
  float requestedMix() const { return diff_; }
  float requestedBias() const { return bias_; }
  float currentAmplitude() const { return amplitude_; }
  float currentPhase() const { return phase_; }
  void beginSession(uint32_t token) {
    stop(OK); connected=true; nonce=token?token:1; haveSeq_=false; hasControl=false;
  }
  void disconnected() { connected=false; nonce=0; haveSeq_=false; hasControl=false; stop(LINK_DISCONNECTED); }
  void stop(Fault why) {
    state=(why==OK)?LOCKED:FAILSAFE; fault=why; cmd_={}; hasControl=false;
    calibrationRequested=false;
    assistActive=false; amplitude_=0; diff_=0; bias_=0; phase_=0; tiltTiming_=false;
    // Do not move to centre here: hardware must immediately remove PWM on stop.
  }
  void calibrationStarted() { stop(OK); state=CALIBRATING; }
  void calibrationFinished(bool success) { stop(success?OK:CALIBRATION_REJECTED); }
  // Called only from the main loop, never a BLE callback. rxTime is arrival time.
  bool receive(const uint8_t *p,size_t n,uint32_t rxTime,uint32_t now,const ImuState &imu) {
    if(n!=20 || p[0]!=0xB1 || p[1]!=1 || p[2]<CONTROL || p[2]>CALIBRATE) return false;
    if(p[2]==STOP) { stop(EMERGENCY_STOP); return true; } // always accept emergency stop
    if(!connected || u32(p+4)!=nonce || uint32_t(now-rxTime)>QUEUE_MAX_AGE_MS) return false;
    if((p[3]&~3)!=0 || p[18]!=0 || p[19]!=0) return false;
    uint32_t seq=u32(p+8);
    if(haveSeq_ && (uint32_t(seq-seq_)==0 || uint32_t(seq-seq_)>=0x80000000u)) return false;
    Command next{u16(p+12),int16_t(u16(p+14)),int16_t(u16(p+16)),bool(p[3]&2),bool(p[3]&1)};
    if(next.throttle>1000 || next.roll < -1000 || next.roll>1000 || next.pitch < -1000 || next.pitch>1000) return false;
    seq_=seq; haveSeq_=true;
    if(p[2]==CALIBRATE) {
      if(state==ARMED || state==CALIBRATING || next.deadman || next.throttle!=0 || next.roll || next.pitch) return false;
      stop(OK); calibrationRequested=true; return true;
    }
    if(p[2]==ARM) {
      bool neutral=next.throttle==0 && next.roll==0 && next.pitch==0;
      if(state==ARMED || state==CALIBRATING) return false;
      if(!cfg_.outputsVerified) { fault=BOARD_UNVERIFIED; return false; }
      if(!imu.healthy || !imu.calibrated) { fault=IMU_NOT_READY; return false; }
      if(!neutral || !next.deadman || !hasControl || !cmd_.deadman || cmd_.throttle!=0 ||
         cmd_.roll!=0 || cmd_.pitch!=0 || uint32_t(now-lastControl)>150 ||
         fabsf(imu.roll)>20 || fabsf(imu.pitch)>20 || (next.assist && !cfg_.assistVerified)) {
        fault=ARM_REJECTED; return false;
      }
      cmd_=next; state=ARMED; fault=OK; phase_=0; left=right=90; amplitude_=0;
      return true;
    }
    if(state==CALIBRATING) return false;
    if(!next.deadman) { stop(DEADMAN_RELEASED); return true; }
    // Unverified assistance is never silently enabled; manual control is retained.
    next.assist=next.assist && cfg_.assistVerified;
    cmd_=next; lastControl=rxTime; hasControl=true;
    if((state==LOCKED || state==FAILSAFE) && next.throttle==0 && next.roll==0 && next.pitch==0 &&
       cfg_.outputsVerified && imu.healthy && imu.calibrated) { state=READY; fault=OK; }
    return true;
  }
  void step(uint32_t now,float dt,const ImuState &imu) {
    assistActive=false;
    if(state!=ARMED) return;
    if(!connected || !hasControl || uint32_t(now-lastControl)>=LINK_TIMEOUT_MS) { stop(LINK_LOST); return; }
    if(dt<=0 || dt>0.04f) { stop(LOOP_OVERRUN); return; }
    if(!imu.healthy || !imu.calibrated) { stop(IMU_LOST); return; }
    bool tilted=fabsf(imu.roll)>55 || fabsf(imu.pitch)>55;
    if(tilted && !tiltTiming_) { tiltTiming_=true; tiltStart_=now; }
    if(!tilted) tiltTiming_=false;
    if(tiltTiming_ && uint32_t(now-tiltStart_)>=100) { stop(EXCESS_TILT); return; }
    float t=cmd_.throttle/1000.0f;
    float amp=cmd_.throttle==0?0:(8+12*t);
    amplitude_=approach(amplitude_,amp,20*dt); // soft start, 1 second to maximum amplitude
    float correction=0;
    if(cmd_.assist && cmd_.throttle>0) {
      correction=cfg_.assistSign*clamp(-0.15f*imu.roll-0.025f*imu.gx,-3,3);
      assistActive=true; // experimental roll damping only, after bench sign verification
    }
    diff_=approach(diff_,clamp(3*cmd_.roll/1000.0f+correction,-6,6),20*dt);
    bias_=approach(bias_,3*cmd_.pitch/1000.0f,20*dt);
    phase_=fmodf(phase_+6.283185307f*(1+1.5f*t)*dt,6.283185307f);
    float wave=cosf(phase_);
    float l=90+bias_+clamp(amplitude_-diff_,0,26)*wave;
    float r=90-bias_-clamp(amplitude_+diff_,0,26)*wave;
    if(cmd_.throttle==0) l=r=90; // neutral throttle means no flapping, including residual mix
    left=approach(left,clamp(l,60,120),360*dt);
    right=approach(right,clamp(r,60,120),360*dt);
  }
  void telemetry(uint8_t *out,uint32_t now,const ImuState &imu) const {
    out[0]=0xB2; out[1]=1; out[2]=state;
    out[3]=(cfg_.outputsVerified?1:0)|(imu.calibrated&&imu.healthy?2:0)|
      (cfg_.assistVerified?4:0)|(assistActive?8:0)|(imu.present?16:0);
    out[4]=fault; out[5]=255; // battery UNKNOWN; never invent cell voltage or divider
    put16(out+6,uint16_t(int16_t(clamp(imu.roll*100,-18000,18000))));
    put16(out+8,uint16_t(int16_t(clamp(imu.pitch*100,-18000,18000))));
    put16(out+10,uint16_t(left*100)); put16(out+12,uint16_t(right*100));
    put16(out+14,hasControl?uint16_t(uint32_t(now-lastControl)>65535?65535:now-lastControl):65535);
    put32(out+16,nonce);
  }
 private:
  Settings cfg_;
  Command cmd_;
  uint32_t seq_=0,tiltStart_=0;
  bool haveSeq_=false,tiltTiming_=false;
  float amplitude_=0,diff_=0,bias_=0,phase_=0;
};
}
