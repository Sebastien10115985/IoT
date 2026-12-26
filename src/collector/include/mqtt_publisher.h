/*
 * MQTT 发布器 —— 对应方案第五章消息契约。
 * 主题：{prefix}/{device_id}/telemetry、{prefix}/{device_id}/status
 * QoS 1；status 使用 Retained + LWT（遗嘱）上报在线状态。
 */
#ifndef IOT_MQTT_PUBLISHER_H
#define IOT_MQTT_PUBLISHER_H

#include "modbus_poller.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const char *broker_uri;    /* tcp://127.0.0.1:1883 或 ssl://host:8883 */
    const char *client_id;     /* 建议 iot-collector-<hostname> */
    const char *topic_prefix;  /* 默认 "iot/mm01" */
    const char *username;      /* 可为 NULL */
    const char *password;      /* 可为 NULL，生产环境走环境变量而非配置文件 */
    int         qos;           /* 默认 1 */
    int         keepalive_s;   /* 默认 30 */
} iot_mqtt_config_t;

typedef struct iot_mqtt_publisher iot_mqtt_publisher_t;

/* 配置重载请求回调：由主循环执行加载与切换，避免回调线程操作活动点表。 */
typedef void (*iot_config_reload_cb)(const char *config_path, int version, void *user);

iot_mqtt_publisher_t *iot_mqtt_publisher_create(const iot_mqtt_config_t *cfg);

/* 建立连接并注册遗嘱消息（status=offline, retained）。 */
int  iot_mqtt_publisher_connect(iot_mqtt_publisher_t *pub);

int  iot_mqtt_is_connected(const iot_mqtt_publisher_t *pub);

/* 发布一条设备级聚合遥测；返回 0 表示已投递（异步发送，QoS1 由库保证重传）。 */
int  iot_mqtt_publish_device_sample(iot_mqtt_publisher_t *pub, const iot_device_sample_t *sample);

/* 发布在线状态，online=1/0；retained，供新订阅者立即获得当前状态。 */
int  iot_mqtt_publish_status(iot_mqtt_publisher_t *pub, const char *device_id, int online);

/* 订阅 {prefix}/config/reload 并注册重载回调（主循环执行实际切换）。 */
void iot_mqtt_publisher_set_reload_callback(iot_mqtt_publisher_t *pub,
                                            iot_config_reload_cb cb, void *user);

/* 发布配置重载结果到 {prefix}/config/status，status=applied/rejected。 */
int  iot_mqtt_publish_config_status(iot_mqtt_publisher_t *pub, int version,
                                    const char *status, const char *reason);

void iot_mqtt_publisher_destroy(iot_mqtt_publisher_t *pub);

#ifdef __cplusplus
}
#endif
#endif /* IOT_MQTT_PUBLISHER_H */
