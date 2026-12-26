cmake_minimum_required(VERSION 3.16)

project(iot_micromodule
    VERSION 0.1.0
    DESCRIPTION "数据中心微模块物联网监控系统 - C 采集服务"
    LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Debug CACHE STRING "构建类型" FORCE)
endif()

# 第三方依赖来源：LOCAL = 使用根目录下已下载的源码（默认）；SYSTEM = 系统/vcpkg 已安装库
set(IOT_DEPS_MODE "LOCAL" CACHE STRING "第三方依赖来源：LOCAL / SYSTEM")
set(IOT_THIRD_PARTY_ROOT "${CMAKE_SOURCE_DIR}" CACHE PATH
    "第三方源码所在根目录（libmodbus / paho.mqtt.c / cJSON / mosquitto / openssl）")

option(IOT_COLLECTOR_ENABLE_TLS "启用 MQTT over TLS（需要 OpenSSL 开发包）" OFF)
option(IOT_COLLECTOR_BUILD_TESTS "构建采集服务单元测试" OFF)

list(APPEND CMAKE_MODULE_PATH "${CMAKE_SOURCE_DIR}/cmake")
include(ThirdParty)

add_subdirectory(src/collector)

message(STATUS "----------------------------------------------")
message(STATUS "IoT 采集服务配置摘要")
message(STATUS "  依赖来源      : ${IOT_DEPS_MODE}")
message(STATUS "  libmodbus     : ${IOT_MODBUS_STATUS}")
message(STATUS "  cJSON         : ${IOT_CJSON_STATUS}")
message(STATUS "  Paho MQTT C   : ${IOT_PAHO_STATUS}")
message(STATUS "  MQTT TLS      : ${IOT_COLLECTOR_ENABLE_TLS}")
message(STATUS "----------------------------------------------")
