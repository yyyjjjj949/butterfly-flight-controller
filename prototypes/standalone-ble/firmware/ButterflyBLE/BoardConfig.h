#pragma once

// The archive uses GPIO4/5 for servo signals. The user's V2.1.1 PCB
// has a different power circuit: these values are NOT a verified pinout.
namespace board {
constexpr bool OUTPUTS_VERIFIED = false; // verify signals, polarity, supply and travel first
constexpr int LEFT_SERVO = 4;
constexpr int RIGHT_SERVO = 5;
constexpr int SDA_PIN = -1;             // fill from THIS board's schematic/continuity test
constexpr int SCL_PIN = -1;
constexpr bool ASSIST_MIX_VERIFIED = false; // verify body axes and correction direction
constexpr float ROLL_ASSIST_SIGN = 1.0f;
constexpr int SERVO_MIN_US = 1000;       // provisional: actual servo/linkage must be checked
constexpr int SERVO_MAX_US = 2000;
constexpr int SERVO_CENTER_US = 1500;
// GPIO8 is deliberately untouched: its boost-voltage role is unverified.
// No battery ADC/divider is assumed, and no power converter is switched.
}
