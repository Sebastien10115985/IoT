/*
 * iot-collector 入口：加载点表 → 连接 MQTT → 周期轮询 Modbus → 发布遥测。
 *
 * 用法：
 *   iot-collector --config configs/points.example.json \
 *                 --broker tcp://127.0.0.1:1883 --prefix dc/site01/mm01
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <signal.h>
#include <stdint.h>
#include <time.h>

#if defined(_WIN32)
#  include <windows.h>
#  define iot_sleep_ms(ms) Sleep(ms)
#else
#  include <unistd.h>
#  define iot_sleep_ms(ms) usleep((useconds_t)(ms) * 1000u)
#endif

#include "point_table.h"
#include "modbus_poller.h"
#include "mqtt_publisher.h"

static volatile int g_running = 1;

static void on_signal(int sig)
{
    (void)sig;
    g_running = 0;
}

static void on_sample(const iot_device_sample_t *sample, void *user)
{
    iot_mqtt_publisher_t *pub = (iot_mqtt_publisher_t *)user;
    if (iot_mqtt_publish_device_sample(pub, sample) != 0) {
        /* TODO: 发布失败时写入本地缓存（环形队列/SQLite），恢复后补传 */
        fprintf(stderr, "[warn] publish failed: %s\n", sample->device_id);
    }
}

static void usage(const char *argv0)
{
    printf("usage: %s [--config PATH] [--broker URI] [--prefix TOPIC]\n", argv0);
}

int main(int argc, char **argv)
{
    const char *config_path = "configs/points.example.json";
    const char *broker      = "tcp://127.0.0.1:1883";
    const char *prefix      = "dc/site01/mm01";
    char errbuf[256] = {0};

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--config") == 0 && i + 1 < argc)      config_path = argv[++i];
        else if (strcmp(argv[i], "--broker") == 0 && i + 1 < argc) broker = argv[++i];
        else if (strcmp(argv[i], "--prefix") == 0 && i + 1 < argc) prefix = argv[++i];
        else { usage(argv[0]); return (strcmp(argv[i], "--help") == 0) ? 0 : 2; }
    }

    iot_point_table_t table = {0};
    if (iot_point_table_load(&table, config_path, errbuf, sizeof(errbuf)) != 0) {
        fprintf(stderr, "[error] load point table %s: %s\n", config_path, errbuf);
        return 1;
    }
    printf("[info] loaded %zu device(s) from %s\n", table.device_count, config_path);

    iot_mqtt_config_t mqtt_cfg = {
        .broker_uri   = broker,
        .client_id    = "iot-collector-01",
        .topic_prefix = prefix,
        .username     = getenv("IOT_MQTT_USERNAME"),
        .password     = getenv("IOT_MQTT_PASSWORD"),
        .qos          = 1,
        .keepalive_s  = 30
    };
    iot_mqtt_publisher_t *pub = iot_mqtt_publisher_create(&mqtt_cfg);
    if (!pub || iot_mqtt_publisher_connect(pub) != 0) {
        fprintf(stderr, "[error] mqtt connect %s failed\n", broker);
        iot_point_table_free(&table);
        return 1;
    }

    iot_poller_t *poller = iot_poller_create(&table, on_sample, pub);
    if (!poller) {
        fprintf(stderr, "[error] create poller failed\n");
        iot_mqtt_publisher_destroy(pub);
        iot_point_table_free(&table);
        return 1;
    }

    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    /* 每台设备发布 retained 在线状态，供新订阅者立即获得当前状态 */
    for (size_t i = 0; i < table.device_count; ++i)
        iot_mqtt_publish_status(pub, table.devices[i].device_id, 1);

    printf("[info] collector running, ctrl+c to stop\n");
    int64_t last_status_ms = (int64_t)time(NULL) * 1000;
    while (g_running) {
        int produced = iot_poller_run_once(poller);
        int delay = iot_poller_next_delay_ms(poller);
        if (delay < 1)   delay = 1;
        if (delay > 500) delay = 500;   /* 上限保证能响应退出与 MQTT 保活 */
        (void)produced;
        iot_sleep_ms((unsigned)delay);
        /* 周期刷新 retained 状态（30s），避免 Broker 重启后状态丢失 */
        int64_t now = (int64_t)time(NULL) * 1000;
        if (now - last_status_ms >= 30000) {
            for (size_t i = 0; i < table.device_count; ++i)
                iot_mqtt_publish_status(pub, table.devices[i].device_id, 1);
            last_status_ms = now;
        }
    }

    for (size_t i = 0; i < table.device_count; ++i)
        iot_mqtt_publish_status(pub, table.devices[i].device_id, 0);

    iot_poller_destroy(poller);
    iot_mqtt_publisher_destroy(pub);
    iot_point_table_free(&table);
    return 0;
}
