#pragma once
#include <stdint.h>
#include <stddef.h>
#include <initializer_list>
#include <cmath>
#include <cstdio>
struct FakeSerial { template<class... T>void printf(const char*,T...){} void println(const char*){} };
inline FakeSerial Serial;
struct FakeWire {
 bool fail=false;int reg=0,writes=0,index=0;
 float accel[3]={0,0,1},gyro[3]={0,0,0}; uint8_t data[14]={};
 void begin(int,int,int){}void setTimeOut(int){}
 void beginTransmission(int){writes=0;}
 void write(uint8_t n){if(writes++==0)reg=n;}
 int endTransmission(bool=true){return fail?1:0;}
 size_t requestFrom(uint8_t,uint8_t n,uint8_t){
  index=0;if(fail)return 0;
  if(reg==0x75)data[0]=0x68;
  if(reg==0x3B){
   for(int i=0;i<3;i++){int16_t a=std::lround(accel[i]*8192),g=std::lround(gyro[i]*65.5);
    data[i*2]=uint16_t(a)>>8;data[i*2+1]=a;data[8+i*2]=uint16_t(g)>>8;data[9+i*2]=g;
   }
  }return n;
 }
 int read(){return data[index++];}
};
inline FakeWire Wire;
