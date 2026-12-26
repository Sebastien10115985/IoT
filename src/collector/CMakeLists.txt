# libmodbus 3.2.0 随仓库 vendor（LGPL-2.1+，见 src/modbus/COPYING.LESSER）。
# config.h 同时支持 Windows 与 Linux，无需运行 autotools/configure。
set(IOT_MODBUS_SOURCES
    src/modbus/modbus.c
    src/modbus/modbus-data.c
    src/modbus/modbus-rtu.c
    src/modbus/modbus-tcp.c)

set(IOT_COLLECTOR_SOURCES
    src/main.c
    src/point_table.c
    src/modbus_poller.c
    src/mqtt_publisher.c
    ${IOT_MODBUS_SOURCES})

add_executable(iot-collector ${IOT_COLLECTOR_SOURCES})

target_include_directories(iot-collector PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/include"
    "${CMAKE_CURRENT_SOURCE_DIR}/src/modbus")

target_compile_definitions(iot-collector PRIVATE IOT_HAVE_MODBUS=1)

if(TARGET iot::cjson)
    target_link_libraries(iot-collector PRIVATE iot::cjson)
    target_compile_definitions(iot-collector PRIVATE IOT_HAVE_CJSON=1)
else()
    message(WARNING "未找到 cJSON，点表解析将编译为占位实现（stub）")
endif()

if(TARGET iot::paho)
    target_link_libraries(iot-collector PRIVATE iot::paho)
    target_compile_definitions(iot-collector PRIVATE IOT_HAVE_PAHO=1 PAHO_MQTT_STATIC=1)
else()
    message(WARNING "未找到 Paho MQTT C，MQTT 发布将编译为占位实现（stub）")
endif()

if(IOT_COLLECTOR_ENABLE_TLS)
    target_link_libraries(iot-collector PRIVATE OpenSSL::SSL OpenSSL::Crypto)
    target_compile_definitions(iot-collector PRIVATE IOT_MQTT_TLS=1)
endif()

if(MSVC)
    target_compile_options(iot-collector PRIVATE /W4 /utf-8)
    # 强制预包含精简 config.h，使 HAVE_NETINET_* 等宏早于 modbus-tcp.c 顶部条件编译
    target_compile_options(iot-collector PRIVATE /FIconfig.h)
else()
    target_compile_options(iot-collector PRIVATE -Wall -Wextra -include config.h)
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    # 在 -std=c11 下暴露 usleep、gai_strerror 等 POSIX/GNU 接口声明。
    target_compile_definitions(iot-collector PRIVATE _GNU_SOURCE)
endif()

if(WIN32)
    # libmodbus / Paho 在 Windows 下都需要 Winsock2（MSVC 与 MinGW 同样需要）
    target_link_libraries(iot-collector PRIVATE ws2_32)
endif()

install(TARGETS iot-collector RUNTIME DESTINATION bin)
