#pragma once
#include "ControlCore.h"

namespace bfly {
// Read-only features. No flight commands, flash writes, lift estimate or online
// diagnosis. 200 Hz samples contribute to an AC specific-force statistic;
// three 20-byte packets carry one coherent snapshot to the phone at 10 Hz.
class FlightDiagnostics {
 public:
  void reset() { count_=0; mean_=m2_=0; clipped_=false; }
  void sample(const ImuState &imu) {
    if(imu.sampleSequence!=0) {
      if(haveSequence_ && imu.sampleSequence==sequence_) return;
      sequence_=imu.sampleSequence;haveSequence_=true;
    }
    if(!imu.healthy || !imu.calibrated) return;
    if(!isfinite(imu.accelNorm) || !isfinite(imu.gx) || !isfinite(imu.gy) || !isfinite(imu.gz)) return;
    count_++; double delta=imu.accelNorm-mean_;
    mean_+=delta/count_; m2_+=delta*(imu.accelNorm-mean_);
    clipped_=clipped_ || fabsf(imu.ax)>3.92f || fabsf(imu.ay)>3.92f || fabsf(imu.az)>3.92f ||
      fabsf(imu.gx)>490 || fabsf(imu.gy)>490 || fabsf(imu.gz)>490;
  }
  // Encode all three parts before resetting statistics. They share device time.
  void encode(uint8_t part,uint8_t *out,uint32_t now,const Controller &ctl,const ImuState &imu) const {
    out[0]=0xB3; out[1]=2; out[2]=part;
    out[3]=(imu.healthy&&imu.calibrated?1:0)|(ctl.state==ARMED?2:0)|
      (ctl.assistActive?4:0)|(clipped_?8:0)|(count_>=10?16:0);
    put32(out+4,now);
    if(part==0) {
      signedValue(out+8,imu.gx,10); signedValue(out+10,imu.gy,10); signedValue(out+12,imu.gz,10);
      signedValue(out+14,imu.ax,1000); signedValue(out+16,imu.ay,1000); signedValue(out+18,imu.az,1000);
    } else if(part==1) {
      signedValue(out+8,imu.roll,100); signedValue(out+10,imu.pitch,100);
      put16(out+12,uint16_t(ctl.left*100)); put16(out+14,uint16_t(ctl.right*100));
      put16(out+16,ctl.throttleCommand()); put16(out+18,uint16_t(ctl.rollCommand()));
    } else {
      put16(out+8,uint16_t(ctl.pitchCommand()));
      put16(out+10,uint16_t(ctl.currentPhase()*10000));
      put16(out+12,uint16_t(ctl.currentAmplitude()*100));
      signedValue(out+14,ctl.requestedMix(),100);
      put16(out+16,uint16_t(sqrt(fmax(0.0,count_?m2_/count_:0.0))*1000));
      put16(out+18,uint16_t(ctl.state)|(uint16_t(ctl.fault)<<4));
    }
  }
 private:
  uint32_t count_=0;
  double mean_=0,m2_=0;
  bool clipped_=false;
  uint32_t sequence_=0;
  bool haveSequence_=false;
  static void signedValue(uint8_t *p,float value,float scale) {
    put16(p,uint16_t(int16_t(isfinite(value)?clamp(value*scale,-32767,32767):0)));
  }
};
}
