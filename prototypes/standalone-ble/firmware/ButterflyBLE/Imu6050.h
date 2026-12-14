#pragma once
#include <Wire.h>
#include "ControlCore.h"

// Body frame assumption: sensor +X forward, +Y left, +Z up. Verify mounting
// and angle signs on the bench. No yaw/height/position estimate is provided.
class Imu6050 {
 public:
  bfly::ImuState state;
  bool calibrating=false, calibrationDone=false, calibrationOK=false;
  bool begin(int sda,int scl) {
    configured_=sda>=0 && scl>=0 && sda!=scl;
    if(!configured_) return false;
    Wire.begin(sda,scl,400000); Wire.setTimeOut(5);
    for(uint8_t address : {uint8_t(0x68),uint8_t(0x69)}) {
      address_=address; uint8_t id=0;
      if(readReg(0x75,&id,1) && id==0x68) {
        state.present=writeReg(0x6B,0x01) && writeReg(0x1A,0x04) &&
          writeReg(0x19,0x04) && writeReg(0x1B,0x08) && writeReg(0x1C,0x08);
        Serial.printf("MPU6050 WHO_AM_I=0x%02X address=0x%02X\n",id,address_);
        return state.present;
      }
    }
    Serial.println("MPU6050 not identified; outputs stay locked"); return false;
  }
  bool startCalibration(uint32_t now) {
    if(!configured_ || !state.present) return false;
    state.calibrated=false; state.healthy=false; calibrating=true;
    calibrationDone=false; count_=0; calStart_=now;
    for(int i=0;i<6;i++) sums_[i]=squares_[i]=0;
    return true;
  }
  void cancelCalibration() {
    calibrating=false;calibrationDone=false;state.calibrated=false;state.healthy=false;
  }
  void update(uint32_t now,float dt) {
    if(!state.present) return;
    float v[6]; uint8_t raw[14];
    if(readReg(0x3B,raw,14)) {
      state.sampleSequence++;
      auto word=[&](int i){return int16_t(uint16_t(raw[i])<<8|raw[i+1]);};
      for(int i=0;i<3;i++) { v[i]=word(i*2)/8192.0f; v[i+3]=word(8+i*2)/65.5f; }
      state.ax=v[0]; state.ay=v[1]; state.az=v[2];
      state.gx=v[3]-offset_[0]; state.gy=v[4]-offset_[1]; state.gz=v[5]-offset_[2];
      state.accelNorm=sqrtf(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
      lastGood_=now; state.healthy=state.calibrated;
      if(calibrating) {
        for(int i=0;i<6;i++){ sums_[i]+=v[i]; squares_[i]+=v[i]*v[i]; }
        count_++;
        if(count_>=600) finishCalibration();
      } else if(state.calibrated && dt>0 && dt<=0.04f) {
        float gx=state.gx,gy=state.gy,gz=state.gz;
        // Euler body-rate conversion; reject singular attitudes via flight envelope.
        float r=state.roll*0.01745329252f,p=state.pitch*0.01745329252f;
        // Projection onto the estimated world-up axis. At rest this is ~1 g;
        // excess/deficit is a specific-force signature, not a direct lift reading.
        float ux=-sinf(p),uy=sinf(r)*cosf(p),uz=cosf(r)*cosf(p);
        state.verticalSpecific=state.ax*ux+state.ay*uy+state.az*uz;
        float t=tanf(bfly::clamp(p,-1.3f,1.3f));
        state.roll+=(gx+sinf(r)*t*gy+cosf(r)*t*gz)*dt;
        state.pitch+=(cosf(r)*gy-sinf(r)*gz)*dt;
        float norm=sqrtf(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
        if(norm>0.85f && norm<1.15f) {
          float ar=atan2f(v[1],v[2])*57.2957795f;
          float ap=atan2f(-v[0],sqrtf(v[1]*v[1]+v[2]*v[2]))*57.2957795f;
          float k=dt/(0.5f+dt);
          state.roll+=k*(ar-state.roll); state.pitch+=k*(ap-state.pitch);
        }
        state.gx=gx; state.gy=gy; state.gz=gz;
        if(!isfinite(state.roll) || !isfinite(state.pitch) || !isfinite(gx)) {
          state.healthy=false; state.calibrated=false;
        }
      }
    }
    if(uint32_t(now-lastGood_)>50) { state.healthy=false; state.calibrated=false; }
    if(calibrating && uint32_t(now-calStart_)>4000) finishCalibration(false);
  }
 private:
  uint8_t address_=0x68;
  bool configured_=false;
  uint32_t lastGood_=0,calStart_=0,count_=0;
  double sums_[6]={},squares_[6]={};
  float offset_[3]={};
  bool readReg(uint8_t reg,uint8_t *data,size_t n) {
    Wire.beginTransmission(address_); Wire.write(reg);
    if(Wire.endTransmission(false)!=0) return false;
    if(Wire.requestFrom(address_,uint8_t(n),uint8_t(true))!=n) return false;
    for(size_t i=0;i<n;i++) data[i]=Wire.read();
    return true;
  }
  bool writeReg(uint8_t reg,uint8_t value) {
    Wire.beginTransmission(address_); Wire.write(reg); Wire.write(value);
    return Wire.endTransmission()==0;
  }
  void finishCalibration(bool candidate=true) {
    bool good=candidate && count_>=600;
    float mean[6]={};
    if(count_) for(int i=0;i<6;i++) {
      mean[i]=sums_[i]/count_;
      double variance=fmax(0.0,squares_[i]/count_-double(mean[i])*mean[i]);
      if(sqrt(variance)>(i<3?0.025:1.5)) good=false;
    }
    float norm=sqrtf(mean[0]*mean[0]+mean[1]*mean[1]+mean[2]*mean[2]);
    if(norm<0.90f || norm>1.10f) good=false;
    for(int i=3;i<6;i++) if(fabsf(mean[i])>5) good=false;
    float roll=atan2f(mean[1],mean[2])*57.2957795f;
    float pitch=atan2f(-mean[0],sqrtf(mean[1]*mean[1]+mean[2]*mean[2]))*57.2957795f;
    if(fabsf(roll)>15 || fabsf(pitch)>15) good=false;
    if(good) {
      for(int i=0;i<3;i++) offset_[i]=mean[i+3];
      state.roll=roll; state.pitch=pitch; state.gx=0;
    }
    calibrating=false; calibrationDone=true; calibrationOK=good;
    state.calibrated=good; state.healthy=good;
    Serial.println(good?"CALIBRATION OK":"CALIBRATION REJECTED: keep level and still");
  }
};
