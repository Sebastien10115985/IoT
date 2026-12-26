# 统一解析第三方依赖。
#
# 默认 LOCAL 模式只使用采集器目录内的 vendor 源码，不依赖工作区根目录或
# “依赖库和资料”目录。SYSTEM 模式可改用发行版、vcpkg 或 conan 提供的库。
#
# 版本基线：libmodbus 3.2.0 / Paho MQTT C 1.3.17 / cJSON 1.7.19。
# OpenSSL 仅在 TLS 开启时使用系统开发包；Mosquitto 是独立 Broker，不参与链接。

set(IOT_COLLECTOR_VENDOR_DIR "${CMAKE_SOURCE_DIR}/src/collector/third_party")
set(IOT_CJSON_DIR "${IOT_COLLECTOR_VENDOR_DIR}/cJSON")
set(IOT_PAHO_C_DIR "${IOT_COLLECTOR_VENDOR_DIR}/paho.mqtt.c")

set(IOT_MODBUS_STATUS "内置源码 src/collector/src/modbus (v3.2.0)")
set(IOT_CJSON_STATUS "未配置")
set(IOT_PAHO_STATUS "未配置")

# ---------------------------------------------------------------------------
# cJSON 1.7.19（单文件库，直接编译）
# ---------------------------------------------------------------------------
if(IOT_DEPS_MODE STREQUAL "LOCAL")
    if(NOT EXISTS "${IOT_CJSON_DIR}/cJSON.c")
        message(FATAL_ERROR "缺少内置 cJSON 源码：${IOT_CJSON_DIR}")
    endif()
    add_library(iot_cjson STATIC "${IOT_CJSON_DIR}/cJSON.c")
    target_include_directories(iot_cjson PUBLIC "${IOT_CJSON_DIR}")
    add_library(iot::cjson ALIAS iot_cjson)
    set(IOT_CJSON_STATUS "内置源码 src/collector/third_party/cJSON (v1.7.19)")
else()
    find_package(cJSON CONFIG QUIET)
    if(cJSON_FOUND)
        add_library(iot::cjson ALIAS cjson)
        set(IOT_CJSON_STATUS "系统库")
    endif()
endif()

# ---------------------------------------------------------------------------
# Eclipse Paho MQTT C 1.3.17（异步 API；TLS 时选择 paho-mqtt3as-static）
# ---------------------------------------------------------------------------
if(IOT_COLLECTOR_ENABLE_TLS)
    set(IOT_PAHO_LIBNAME paho-mqtt3as-static)
    set(IOT_PAHO_SYSTEM_LIBNAME eclipse-paho-mqtt-c::paho-mqtt3as-static)
else()
    set(IOT_PAHO_LIBNAME paho-mqtt3a-static)
    set(IOT_PAHO_SYSTEM_LIBNAME eclipse-paho-mqtt-c::paho-mqtt3a-static)
endif()

if(IOT_DEPS_MODE STREQUAL "LOCAL")
    if(NOT EXISTS "${IOT_PAHO_C_DIR}/CMakeLists.txt")
        message(FATAL_ERROR "缺少内置 Paho MQTT C 源码：${IOT_PAHO_C_DIR}")
    endif()
    set(PAHO_BUILD_SHARED        OFF CACHE BOOL "" FORCE)
    set(PAHO_BUILD_STATIC        ON  CACHE BOOL "" FORCE)
    set(PAHO_BUILD_SAMPLES       OFF CACHE BOOL "" FORCE)
    set(PAHO_BUILD_DOCUMENTATION OFF CACHE BOOL "" FORCE)
    set(PAHO_ENABLE_TESTING      OFF CACHE BOOL "" FORCE)
    set(PAHO_ENABLE_CPACK        OFF CACHE BOOL "" FORCE)
    set(PAHO_BUILD_DEB_PACKAGE   OFF CACHE BOOL "" FORCE)
    set(PAHO_WITH_SSL            ${IOT_COLLECTOR_ENABLE_TLS} CACHE BOOL "" FORCE)
    add_subdirectory("${IOT_PAHO_C_DIR}" "${CMAKE_BINARY_DIR}/third_party/paho.mqtt.c"
                     EXCLUDE_FROM_ALL)
    add_library(iot::paho ALIAS ${IOT_PAHO_LIBNAME})
    set(IOT_PAHO_STATUS "内置源码 src/collector/third_party/paho.mqtt.c (v1.3.17)")
else()
    find_package(eclipse-paho-mqtt-c CONFIG QUIET)
    if(eclipse-paho-mqtt-c_FOUND)
        add_library(iot::paho ALIAS ${IOT_PAHO_SYSTEM_LIBNAME})
        set(IOT_PAHO_STATUS "系统库")
    endif()
endif()

# ---------------------------------------------------------------------------
# OpenSSL（仅 TLS 打开时需要；Linux 推荐安装发行版的 libssl-dev）
# ---------------------------------------------------------------------------
if(IOT_COLLECTOR_ENABLE_TLS)
    find_package(OpenSSL REQUIRED)
    message(STATUS "OpenSSL: ${OPENSSL_VERSION}")
endif()
