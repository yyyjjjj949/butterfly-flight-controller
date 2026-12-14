#include <cassert>
#include <cstdio>
#include "../firmware/ButterflyBLE/Imu6050.h"
void samples(Imu6050 &imu){for(uint32_t t=5;t<=3000;t+=5)imu.update(t,.005f);}
int main(){
 Imu6050 unconfigured;assert(!unconfigured.begin(-1,-1));assert(!unconfigured.startCalibration(0));
 Imu6050 imu;assert(imu.begin(6,7));assert(!imu.state.calibrated);assert(imu.startCalibration(0));
 samples(imu);assert(imu.calibrationDone&&imu.calibrationOK&&imu.state.healthy);
 assert(fabsf(imu.state.roll)<.01f&&fabsf(imu.state.pitch)<.01f);
 Wire.fail=true;imu.update(3060,.005f);assert(!imu.state.healthy&&!imu.state.calibrated);
 Wire=FakeWire{};Imu6050 moving;moving.begin(6,7);moving.startCalibration(0);
 for(uint32_t t=5;t<=3000;t+=5){Wire.gyro[0]=(t/5)%2?10:-10;moving.update(t,.005f);}
 assert(moving.calibrationDone&&!moving.calibrationOK);
 Wire=FakeWire{};Wire.accel[0]=.5f;Wire.accel[2]=.8660254f;
 Imu6050 tilted;tilted.begin(6,7);tilted.startCalibration(0);samples(tilted);assert(!tilted.calibrationOK);
 Wire=FakeWire{};Imu6050 timeout;timeout.begin(6,7);timeout.startCalibration(0);
 Wire.fail=true;timeout.update(4001,.005f);assert(timeout.calibrationDone&&!timeout.calibrationOK);
 Wire=FakeWire{};Imu6050 cancelled;cancelled.begin(6,7);cancelled.startCalibration(0);
 cancelled.cancelCalibration();samples(cancelled);assert(!cancelled.calibrating&&!cancelled.state.calibrated&&!cancelled.calibrationDone);
 puts("PASS: WHO_AM_I path with simulated bus, stationary calibration, moving/tilted rejection, I2C failure, calibration timeout (not a physical sensor test)");
}
