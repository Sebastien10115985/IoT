# 统一解析第三方依赖。
#
# 版本基线见《物联网demo方案.docx》3.4 节：
#   libmodbus 3.2.0 (LGPL-2.1+) / Paho MQTT C 1.3.17 (EPL-2.0, EDL-1.0)
#   cJSON 1.7.19 (MIT) / OpenSSL 3.5.x LTS (Apache-2.0) / Mosquitto 2.1.4 (EPL-2.0, EDL-1.0)
#
# LOCAL 模式直接引用根目录下的源码目录；SYSTEM 模式改用 find_package / pkg-config，
# 便于使用 vcpkg、conan 或 Linux 发行版包。两种方式生成的目标名保持一致。

set(IOT_LIBMODBUS_DIR "${IOT_THIRD_PARTY_ROOT}/libmodbus")
set(IOT_PAHO_C_DIR    "${IOT_THIRD_PARTY_ROOT}/paho.mqtt.c")
set(IOT_CJSON_DIR     "${IOT_THIRD_PARTY_ROOT}/cJSON")
set(IOT_OPENSSL_DIR   "${IOT_THIRD_PARTY_ROOT}/openssl")

set(IOT_MODBUS_STATUS "未配置")
set(IOT_CJSON_STATUS  "未配置")
set(IOT_PAHO_STATUS   "未配置")

# ---------------------------------------------------------------------------
# libmodbus
# ---------------------------------------------------------------------------
if(IOT_DEPS_MODE STREQUAL "LOCAL")
    # libmodbus 3.2.0 为 autotools 工程，Windows 下需先用 src/win32/configure.js
    # 生成 config.h 与 modbus-version.h：
    #   cscript libmodbus/src/win32/configure.js
    if(EXISTS "${IOT_LIBMODBUS_DIR}/src/modbus.c"
       AND EXISTS "${IOT_LIBMODBUS_DIR}/src/config.h"
       AND EXISTS "${IOT_LIBMODBUS_DIR}/src/modbus-version.h")
        add_library(iot_modbus STATIC
            "${IOT_LIBMODBUS_DIR}/src/modbus.c"
            "${IOT_LIBMODBUS_DIR}/src/modbus-data.c"
            "${IOT_LIBMODBUS_DIR}/src/modbus-rtu.c"
            "${IOT_LIBMODBUS_DIR}/src/modbus-tcp.c")
        target_include_directories(iot_modbus PUBLIC "${IOT_LIBMODBUS_DIR}/src")
        add_library(iot::modbus ALIAS iot_modbus)
        set(IOT_MODBUS_STATUS "本地源码 (${IOT_LIBMODBUS_DIR})")
    else()
        message(STATUS
            "libmodbus 本地源码缺少 config.h / modbus-version.h。\n"
            "  请先执行: cscript \"${IOT_LIBMODBUS_DIR}/src/win32/configure.js\"\n"
            "  或改用系统库: -DIOT_DEPS_MODE=SYSTEM")
    endif()
else()
    find_package(PkgConfig QUIET)
    if(PkgConfig_FOUND)
        pkg_check_modules(MODBUS QUIET IMPORTED_TARGET libmodbus)
    endif()
    if(MODBUS_FOUND)
        add_library(iot::modbus ALIAS PkgConfig::MODBUS)
        set(IOT_MODBUS_STATUS "系统库 ${MODBUS_VERSION}")
    endif()
endif()

# ---------------------------------------------------------------------------
# cJSON（单文件库，直接编译）
# ---------------------------------------------------------------------------
if(IOT_DEPS_MODE STREQUAL "LOCAL")
    if(EXISTS "${IOT_CJSON_DIR}/cJSON.c")
        add_library(iot_cjson STATIC "${IOT_CJSON_DIR}/cJSON.c")
        target_include_directories(iot_cjson PUBLIC "${IOT_CJSON_DIR}")
        add_library(iot::cjson ALIAS iot_cjson)
        set(IOT_CJSON_STATUS "本地源码 (${IOT_CJSON_DIR})")
    endif()
else()
    find_package(cJSON CONFIG QUIET)
    if(cJSON_FOUND)
        add_library(iot::cjson ALIAS cjson)
        set(IOT_CJSON_STATUS "系统库")
    endif()
endif()

# ---------------------------------------------------------------------------
# Eclipse Paho MQTT C（异步 API，paho-mqtt3a-static）
# ---------------------------------------------------------------------------
if(IOT_DEPS_MODE STREQUAL "LOCAL")
    if(EXISTS "${IOT_PAHO_C_DIR}/CMakeLists.txt")
        set(PAHO_BUILD_SHARED        OFF CACHE BOOL "" FORCE)
        set(PAHO_BUILD_STATIC        ON  CACHE BOOL "" FORCE)
        set(PAHO_BUILD_SAMPLES       OFF CACHE BOOL "" FORCE)
        set(PAHO_BUILD_DOCUMENTATION OFF CACHE BOOL "" FORCE)
        set(PAHO_ENABLE_TESTING      OFF CACHE BOOL "" FORCE)
        set(PAHO_ENABLE_CPACK        OFF CACHE BOOL "" FORCE)
        set(PAHO_WITH_SSL            ${IOT_COLLECTOR_ENABLE_TLS} CACHE BOOL "" FORCE)
        add_subdirectory("${IOT_PAHO_C_DIR}" "${CMAKE_BINARY_DIR}/third_party/paho.mqtt.c"
                         EXCLUDE_FROM_ALL)
        add_library(iot::paho ALIAS paho-mqtt3a-static)
        set(IOT_PAHO_STATUS "本地源码 (${IOT_PAHO_C_DIR})")
    endif()
else()
    find_package(eclipse-paho-mqtt-c CONFIG QUIET)
    if(eclipse-paho-mqtt-c_FOUND)
        add_library(iot::paho ALIAS eclipse-paho-mqtt-c::paho-mqtt3a-static)
        set(IOT_PAHO_STATUS "系统库")
    endif()
endif()

# ---------------------------------------------------------------------------
# OpenSSL（仅 TLS 打开时需要；骨架阶段默认关闭）
# ---------------------------------------------------------------------------
if(IOT_COLLECTOR_ENABLE_TLS)
    find_package(OpenSSL REQUIRED)
    message(STATUS "OpenSSL: ${OPENSSL_VERSION}")
endif()
