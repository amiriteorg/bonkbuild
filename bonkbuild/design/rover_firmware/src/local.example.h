// Copy to local.h and fill it in. It is about your network and your one robot, so keep it out of git.
#pragma once
#define WIFI_NAME "your network"
#define WIFI_PASSWORD "your password"

// Which way round the motors and encoders ended up. Send "T L" and "T R" with the wheels off the ground:
// wheel turns backwards: change its MOTOR to -1. Turns forward but its count falls: change its ENCODER to -1.
#define LEFT_MOTOR 1
#define RIGHT_MOTOR 1
#define LEFT_ENCODER 1
#define RIGHT_ENCODER 1
