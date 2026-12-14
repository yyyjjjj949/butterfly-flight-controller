// Butterfly BLE v1 -- derived from the user's MicroPython dual-servo mixer.
// Local diagnostic build by default. Read BoardConfig.h before enabling outputs.
#include <Arduino.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLE2902.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include "BoardConfig.h"
#include "ControlCore.h"
#include "Imu6050.h"
#include "FlightDiagnostics.h"

constexpr char SERVICE[]="6e400001-b5a3-f393-e0a9-e50e24dcca9e";
constexpr char RX_UUID[]="6e400002-b5a3-f393-e0a9-e50e24dcca9e";
constexpr char TX_UUID[]="6e400003-b5a3-f393-e0a9-e50e24dcca9e";
constexpr char DBG_UUID[]="6e400004-b5a3-f393-e0a9-e50e24dcca9e";
bfly::Controller controller({board::OUTPUTS_VERIFIED,board::ASSIST_MIX_VERIFIED,board::ROLL_ASSIST_SIGN});
Imu6050 imu;
bfly::FlightDiagnostics diagnostics;
BLECharacteristic *telemetryChar=nullptr;
BLECharacteristic *debugChar=nullptr;
BLEServer *server=nullptr;
struct RxFrame { uint8_t bytes[20]; uint32_t time; };
QueueHandle_t rxQueue;
portMUX_TYPE eventMux=portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t connectionGeneration=0;
volatile bool bleConnected=false,queueOverflow=false;
bool pwmReady=false,wasOutput=false,watchdogReady=false;

class ServerEvents:public BLEServerCallbacks {
 void onConnect(BLEServer*) override {
   portENTER_CRITICAL(&eventMux); bleConnected=true; connectionGeneration++; portEXIT_CRITICAL(&eventMux);
 }
 void onDisconnect(BLEServer*) override {
   portENTER_CRITICAL(&eventMux); bleConnected=false; connectionGeneration++; portEXIT_CRITICAL(&eventMux);
 }
};
class RxEvents:public BLECharacteristicCallbacks {
 void onWrite(BLECharacteristic *ch) override {
   String v=ch->getValue();
   if(v.length()!=20) return;
   RxFrame frame; memcpy(frame.bytes,v.c_str(),20); frame.time=millis();
   if(xQueueSend(rxQueue,&frame,0)!=pdTRUE) {
     portENTER_CRITICAL(&eventMux); queueOverflow=true; portEXIT_CRITICAL(&eventMux);
   }
 }
};
bool validPins() {
  if(!board::OUTPUTS_VERIFIED) return false;
  // ESP32-C3: avoid flash, USB, boot strapping and invalid pins in this profile.
  auto safe=[](int pin){ return pin>=0 && pin<=10 && pin!=2 && pin!=8 && pin!=9; };
  return safe(board::LEFT_SERVO) && safe(board::RIGHT_SERVO) &&
    board::LEFT_SERVO!=board::RIGHT_SERVO && board::LEFT_SERVO!=board::SDA_PIN &&
    board::LEFT_SERVO!=board::SCL_PIN && board::RIGHT_SERVO!=board::SDA_PIN &&
    board::RIGHT_SERVO!=board::SCL_PIN;
}
void stopPWM() {
  if(pwmReady) { ledcWrite(board::LEFT_SERVO,0); ledcWrite(board::RIGHT_SERVO,0); }
  wasOutput=false;
}
uint32_t angleDuty(float angle) {
  float us=board::SERVO_CENTER_US+(angle-90)*(board::SERVO_MAX_US-board::SERVO_MIN_US)/180.0f;
  return uint32_t(bfly::clamp(us,board::SERVO_MIN_US,board::SERVO_MAX_US)*16383/20000);
}
void setup() {
  Serial.begin(115200);
  rxQueue=xQueueCreate(8,sizeof(RxFrame));
  if(!rxQueue) while(true) delay(1000); // no PWM has been attached
  if(board::OUTPUTS_VERIFIED && !validPins()) {
    Serial.println("Invalid/conflicting servo pins. Halted without PWM.");
    while(true) delay(1000);
  }
  if(validPins()) {
    bool a=ledcAttach(board::LEFT_SERVO,50,14);
    bool b=ledcAttach(board::RIGHT_SERVO,50,14);
    pwmReady=a&&b;
    if(!pwmReady) {
      if(a) ledcWrite(board::LEFT_SERVO,0);
      if(b) ledcWrite(board::RIGHT_SERVO,0);
      Serial.println("PWM setup failed. Halted."); while(true) delay(1000);
    }
    stopPWM();
  }
  imu.begin(board::SDA_PIN,board::SCL_PIN);
  BLEDevice::init("Butterfly-BLE-v1");
  server=BLEDevice::createServer(); server->setCallbacks(new ServerEvents());
  BLEService *service=server->createService(BLEUUID(SERVICE),24); // room for debug characteristic + descriptors
  telemetryChar=service->createCharacteristic(TX_UUID,BLECharacteristic::PROPERTY_NOTIFY|BLECharacteristic::PROPERTY_READ);
  telemetryChar->addDescriptor(new BLE2902());
  debugChar=service->createCharacteristic(DBG_UUID,BLECharacteristic::PROPERTY_NOTIFY|BLECharacteristic::PROPERTY_READ);
  debugChar->addDescriptor(new BLE2902());
  auto *rx=service->createCharacteristic(RX_UUID,BLECharacteristic::PROPERTY_WRITE);
  rx->setCallbacks(new RxEvents()); service->start();
  auto *adv=BLEDevice::getAdvertising(); adv->addServiceUUID(SERVICE); adv->setScanResponse(true); adv->start();
  // Reset protection if the control task wedges. Normal failsafe is 350 ms.
  esp_task_wdt_config_t wd={}; wd.timeout_ms=1000; wd.idle_core_mask=0; wd.trigger_panic=true;
  esp_err_t err=esp_task_wdt_init(&wd);
  if(err==ESP_ERR_INVALID_STATE) err=esp_task_wdt_reconfigure(&wd);
  if(err==ESP_OK) watchdogReady=esp_task_wdt_add(nullptr)==ESP_OK;
  Serial.printf("Butterfly v1 / outputs=%s / IMU=%s / BLE ready\n",pwmReady?"VERIFIED":"LOCKED",imu.state.present?"MPU6050":"not identified");
}
void loop() {
  static uint32_t lastTick=micros(),seenGeneration=0,lastNotify=0;
  uint32_t now=millis();
  uint32_t gen; bool connected,overflow;
  portENTER_CRITICAL(&eventMux);
  gen=connectionGeneration; connected=bleConnected; overflow=queueOverflow; queueOverflow=false;
  portEXIT_CRITICAL(&eventMux);
  if(gen!=seenGeneration) {
    stopPWM(); xQueueReset(rxQueue); seenGeneration=gen;
    diagnostics.reset();
    if(connected) controller.beginSession(esp_random());
    else { controller.disconnected(); BLEDevice::startAdvertising(); }
  }
  if(overflow) { controller.stop(bfly::QUEUE_OVERFLOW); stopPWM(); xQueueReset(rxQueue); }
  RxFrame frame;
  for(int i=0;i<8 && xQueueReceive(rxQueue,&frame,0)==pdTRUE;i++) {
    controller.receive(frame.bytes,20,frame.time,now,imu.state);
    if(controller.state!=bfly::ARMED) stopPWM();
  }
  if(imu.calibrating && controller.state!=bfly::CALIBRATING) imu.cancelCalibration();
  if(controller.calibrationRequested) {
    controller.calibrationRequested=false; stopPWM();
    if(imu.startCalibration(now)) controller.calibrationStarted();
    else controller.calibrationFinished(false);
  }
  uint32_t us=micros(),elapsed=us-lastTick;
  if(elapsed>=5000) {
    lastTick=us;
    float dt=elapsed*1e-6f;
    imu.update(now,dt);
    if(imu.calibrationDone) {
      imu.calibrationDone=false; controller.calibrationFinished(imu.calibrationOK);
    }
    controller.step(now,dt,imu.state);
    diagnostics.sample(imu.state);
    if(controller.state==bfly::ARMED && pwmReady) {
      ledcWrite(board::LEFT_SERVO,angleDuty(controller.left));
      ledcWrite(board::RIGHT_SERVO,angleDuty(controller.right)); wasOutput=true;
    } else if(wasOutput) stopPWM();
    if(watchdogReady) esp_task_wdt_reset();
  }
  if(uint32_t(now-lastNotify)>=100) {
    lastNotify=now; uint8_t t[20]; controller.telemetry(t,now,imu.state);
    telemetryChar->setValue(t,20);
    if(connected) telemetryChar->notify();
    for(uint8_t part=0;part<3;part++) {
      uint8_t d[20]; diagnostics.encode(part,d,now,controller,imu.state);
      debugChar->setValue(d,20);
      if(connected) debugChar->notify();
    }
    diagnostics.reset();
  }
  delay(1);
}
