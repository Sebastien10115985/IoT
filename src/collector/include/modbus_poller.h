/*
 * Modbus 轮询调度 —— 对应方案第六章。
 * 每个设备一条独立连接（多 Socket），按 poll_interval_ms 调度，失败重连并上报质量位。
 */
#ifndef IOT_MODBUS_POLLER_H
#define IOT_MODBUS_POLLER_H

#include "point_table.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct iot_poller iot_poller_t;

/* 采样质量：good=正常 / bad=本次读取失败 / stale=连续失败后保持旧值 */
typedef enum {
    IOT_QUALITY_GOOD = 0,
    IOT_QUALITY_BAD,
    IOT_QUALITY_STALE
} iot_quality_t;

typedef struct {
    char          device_id[IOT_MAX_ID_LEN];
    char          key[IOT_MAX_KEY_LEN];
    int64_t       timestamp_ms;   /* 毫秒时间戳 */
    uint32_t      seq;            /* 单调递增序号，用于断线重连后对齐 */
    iot_quality_t quality;
    double        value;          /* 已按 scale/offset 换算为工程量 */
    const char   *unit;
} iot_sample_t;

typedef void (*iot_sample_cb)(const iot_sample_t *sample, void *user);

/* 创建调度器；cb 在每个测点读取完成后被调用。 */
iot_poller_t *iot_poller_create(const iot_point_table_t *table,
                                iot_sample_cb cb, void *user);

/* 执行一轮到期设备的轮询，返回本次产生的采样数；不阻塞等待下一周期。 */
int  iot_poller_run_once(iot_poller_t *poller);

/* 距离下一次到期轮询的毫秒数，供主循环 select/sleep 使用。 */
int  iot_poller_next_delay_ms(iot_poller_t *poller);

void iot_poller_destroy(iot_poller_t *poller);

#ifdef __cplusplus
}
#endif
#endif /* IOT_MODBUS_POLLER_H */
