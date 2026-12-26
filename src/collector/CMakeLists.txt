set(IOT_COLLECTOR_SOURCES
    src/main.c
    src/point_table.c
    src/modbus_poller.c
    src/mqtt_publisher.c)

add_executable(iot-collector ${IOT_COLLECTOR_SOURCES})

target_include_directories(iot-collector PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/include")

if(TARGET iot::modbus)
    target_link_libraries(iot-collector PRIVATE iot::modbus)
    target_compile_definitions(iot-collector PRIVATE IOT_HAVE_MODBUS=1)
else()
    message(WARNING "未找到 libmodbus，采集服务将编译为占位实现（stub）")
endif()

if(TARGET iot::cjson)
    target_link_libraries(iot-collector PRIVATE iot::cjson)
    target_compile_definitions(iot-collector PRIVATE IOT_HAVE_CJSON=1)
else()
    message(WARNING "未找到 cJSON，点表解析将编译为占位实现（stub）")
endif()

if(TARGET iot::paho)
    target_link_libraries(iot-collector PRIVATE iot::paho)
    target_compile_definitions(iot-collector PRIVATE IOT_HAVE_PAHO=1)
else()
    message(WARNING "未找到 Paho MQTT C，MQTT 发布将编译为占位实现（stub）")
endif()

if(IOT_COLLECTOR_ENABLE_TLS)
    target_link_libraries(iot-collector PRIVATE OpenSSL::SSL OpenSSL::Crypto)
    target_compile_definitions(iot-collector PRIVATE IOT_MQTT_TLS=1)
endif()

if(MSVC)
    target_compile_options(iot-collector PRIVATE /W4 /utf-8)
    target_link_libraries(iot-collector PRIVATE ws2_32)
else()
    target_compile_options(iot-collector PRIVATE -Wall -Wextra)
endif()

install(TARGETS iot-collector RUNTIME DESTINATION bin)
