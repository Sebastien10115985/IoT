/*
 * MQTT 发布器实现（Eclipse Paho MQTT C，异步 API）。
 * 未启用 IOT_HAVE_PAHO 时提供占位实现，仅打印主题与报文，便于前端/后端先行联调。
 */
#include "mqtt_publisher.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef IOT_HAVE_PAHO
#  include "MQTTAsync.h"
#endif

#ifdef IOT_HAVE_CJSON
#  include "cJSON.h"
#endif

#define IOT_TOPIC_LEN 160

struct iot_mqtt_publisher {
    iot_mqtt_config_t cfg;
    char              client_id[64];
    char              prefix[64];
#ifdef IOT_HAVE_PAHO
    MQTTAsync         client;
#endif
    int               connected;
    iot_config_reload_cb reload_cb;
    void             *reload_user;
};

iot_mqtt_publisher_t *iot_mqtt_publisher_create(const iot_mqtt_config_t *cfg)
{
    iot_mqtt_publisher_t *pub;

    if (!cfg || !cfg->broker_uri) return NULL;
    pub = (iot_mqtt_publisher_t *)calloc(1, sizeof(*pub));
    if (!pub) return NULL;
    pub->cfg = *cfg;
    snprintf(pub->client_id, sizeof(pub->client_id), "%s",
             cfg->client_id ? cfg->client_id : "iot-collector");
    snprintf(pub->prefix, sizeof(pub->prefix), "%s",
             cfg->topic_prefix ? cfg->topic_prefix : "dc/site01/mm01");
    return pub;
}

#ifdef IOT_HAVE_PAHO

static void on_connection_lost(void *context, char *cause)
{
    iot_mqtt_publisher_t *pub = (iot_mqtt_publisher_t *)context;
    pub->connected = 0;
    /* TODO: 指数退避自动重连（MQTTAsync_setCallbacks + MQTTAsync_reconnect） */
    fprintf(stderr, "[warn] mqtt connection lost: %s\n", cause ? cause : "unknown");
}

static void on_connect(void *context, MQTTAsync_successData *response)
{
    iot_mqtt_publisher_t *pub = (iot_mqtt_publisher_t *)context;
    char topic[IOT_TOPIC_LEN];
    (void)response;
    pub->connected = 1;
    printf("[info] mqtt connected\n");
    if (pub->reload_cb) {
        snprintf(topic, sizeof(topic), "%s/config/reload", pub->prefix);
        MQTTAsync_subscribe(pub->client, topic, pub->cfg.qos, NULL);
        printf("[info] subscribed config reload: %s\n", topic);
    }
}

static int on_message_arrived(void *context, char *topic_name, int topic_len,
                              MQTTAsync_message *message)
{
    iot_mqtt_publisher_t *pub = (iot_mqtt_publisher_t *)context;
    (void)topic_len;
    if (pub && pub->reload_cb && message && message->payload &&
        topic_name && strstr(topic_name, "/config/reload") != NULL) {
#if defined(IOT_HAVE_CJSON)
        char *text = (char *)malloc((size_t)message->payloadlen + 1);
        if (text) {
            cJSON *root;
            cJSON *path_item, *ver_item;
            memcpy(text, message->payload, (size_t)message->payloadlen);
            text[message->payloadlen] = '\0';
            root = cJSON_Parse(text);
            if (root) {
                path_item = cJSON_GetObjectItemCaseSensitive(root, "config_path");
                ver_item  = cJSON_GetObjectItemCaseSensitive(root, "version");
                if (cJSON_IsString(path_item) && cJSON_IsNumber(ver_item))
                    pub->reload_cb(path_item->valuestring, (int)ver_item->valuedouble, pub->reload_user);
                cJSON_Delete(root);
            }
            free(text);
        }
#endif
    }
    return 1; /* 返回 1 由 Paho 释放 message 与 topic_name */
}

static void on_connect_failure(void *context, MQTTAsync_failureData *response)
{
    (void)context;
    fprintf(stderr, "[error] mqtt connect failed, code=%d\n", response ? response->code : -1);
}

int iot_mqtt_publisher_connect(iot_mqtt_publisher_t *pub)
{
    MQTTAsync_connectOptions opts = MQTTAsync_connectOptions_initializer;
    MQTTAsync_willOptions    will = MQTTAsync_willOptions_initializer;
    char                     status_topic[IOT_TOPIC_LEN];
    int rc;

    if (!pub) return -1;
    rc = MQTTAsync_create(&pub->client, pub->cfg.broker_uri, pub->client_id,
                          MQTTCLIENT_PERSISTENCE_NONE, NULL);
    if (rc != MQTTASYNC_SUCCESS) return -1;

    MQTTAsync_setCallbacks(pub->client, pub, on_connection_lost,
                           on_message_arrived, NULL);

    /* 遗嘱：采集服务异常掉线时，由 Broker 代为发布 offline（retained） */
    snprintf(status_topic, sizeof(status_topic), "%s/service/status", pub->prefix);
    will.topicName = status_topic;
    will.message   = "{\"online\":false,\"reason\":\"lwt\"}";
    will.retained  = 1;
    will.qos       = pub->cfg.qos;

    opts.keepAliveInterval = pub->cfg.keepalive_s;
    opts.cleansession      = 1;
    opts.automaticReconnect = 1;
    opts.minRetryInterval  = 2;
    opts.maxRetryInterval  = 30;
    opts.will              = &will;
    opts.onSuccess         = on_connect;
    opts.onFailure         = on_connect_failure;
    opts.context           = pub;
    opts.username          = pub->cfg.username;
    opts.password          = pub->cfg.password;
    /* TODO: TLS（IOT_COLLECTOR_ENABLE_TLS）时填充 opts.ssl，使用 OpenSSL 3.5 LTS */

    return MQTTAsync_connect(pub->client, &opts) == MQTTASYNC_SUCCESS ? 0 : -1;
}

static int publish(iot_mqtt_publisher_t *pub, const char *topic,
                   const char *payload, int retained)
{
    MQTTAsync_message msg = MQTTAsync_message_initializer;
    int rc;

    msg.payload    = (void *)payload;
    msg.payloadlen = (int)strlen(payload);
    msg.qos        = pub->cfg.qos;
    msg.retained   = retained;
    rc = MQTTAsync_sendMessage(pub->client, topic, &msg, NULL);
    return rc == MQTTASYNC_SUCCESS ? 0 : -1;
}

#else /* !IOT_HAVE_PAHO */

int iot_mqtt_publisher_connect(iot_mqtt_publisher_t *pub)
{
    if (!pub) return -1;
    pub->connected = 1;
    printf("[stub] mqtt connected: %s (client=%s)\n", pub->cfg.broker_uri, pub->client_id);
    return 0;
}

static int publish(iot_mqtt_publisher_t *pub, const char *topic,
                   const char *payload, int retained)
{
    (void)pub;
    printf("[stub] publish %s retained=%d %s\n", topic, retained, payload);
    return 0;
}

#endif /* IOT_HAVE_PAHO */

int iot_mqtt_is_connected(const iot_mqtt_publisher_t *pub)
{
    return pub ? pub->connected : 0;
}

static const char *quality_str(iot_quality_t quality)
{
    switch (quality) {
    case IOT_QUALITY_GOOD:  return "good";
    case IOT_QUALITY_BAD:   return "bad";
    case IOT_QUALITY_STALE: return "stale";
    default:                return "stale";
    }
}

int iot_mqtt_publish_device_sample(iot_mqtt_publisher_t *pub, const iot_device_sample_t *sample)
{
    char topic[IOT_TOPIC_LEN];
    int rc = -1;

    if (!pub || !sample) return -1;
    snprintf(topic, sizeof(topic), "%s/%s/telemetry", pub->prefix, sample->device_id);

#ifdef IOT_HAVE_CJSON
    {
        cJSON *root = cJSON_CreateObject();
        cJSON *values = cJSON_CreateObject();
        char *payload;

        cJSON_AddStringToObject(root, "device_id", sample->device_id);
        cJSON_AddStringToObject(root, "template_id", sample->template_id);
        cJSON_AddNumberToObject(root, "ts", (double)sample->timestamp_ms);
        cJSON_AddNumberToObject(root, "seq", (double)sample->seq);
        cJSON_AddStringToObject(root, "quality", quality_str(sample->quality));
        for (size_t i = 0; i < sample->value_count; ++i)
            cJSON_AddNumberToObject(values, sample->keys[i], sample->values[i]);
        cJSON_AddItemToObject(root, "values", values);
        payload = cJSON_PrintUnformatted(root);
        if (payload) {
            rc = publish(pub, topic, payload, 0);
            cJSON_free(payload);
        }
        cJSON_Delete(root);
    }
#else
    {
        char payload[2048];
        size_t used = (size_t)snprintf(payload, sizeof(payload),
                                      "{\"device_id\":\"%s\",\"template_id\":\"%s\","
                                      "\"ts\":%lld,\"seq\":%u,\"quality\":\"%s\",\"values\":{",
                                      sample->device_id, sample->template_id,
                                      (long long)sample->timestamp_ms, sample->seq,
                                      quality_str(sample->quality));
        for (size_t i = 0; i < sample->value_count && used < sizeof(payload) - 64; ++i) {
            int n = snprintf(payload + used, sizeof(payload) - used,
                             "%s\"%s\":%.4f", i ? "," : "", sample->keys[i], sample->values[i]);
            if (n < 0) break;
            used += (size_t)n;
        }
        snprintf(payload + used, sizeof(payload) - used, "}}");
        rc = publish(pub, topic, payload, 0);
    }
#endif
    return rc;
}

int iot_mqtt_publish_status(iot_mqtt_publisher_t *pub, const char *device_id, int online)
{
    char topic[IOT_TOPIC_LEN];
    char payload[128];

    if (!pub || !device_id) return -1;
    snprintf(topic, sizeof(topic), "%s/%s/status", pub->prefix, device_id);
    snprintf(payload, sizeof(payload), "{\"online\":%s,\"ts\":%lld,\"reason\":\"%s\"}",
             online ? "true" : "false", (long long)time(NULL) * 1000,
             online ? "normal" : "shutdown");
    return publish(pub, topic, payload, 1);
}

void iot_mqtt_publisher_set_reload_callback(iot_mqtt_publisher_t *pub,
                                            iot_config_reload_cb cb, void *user)
{
    if (!pub) return;
    pub->reload_cb   = cb;
    pub->reload_user = user;
}

int iot_mqtt_publish_config_status(iot_mqtt_publisher_t *pub, int version,
                                   const char *status, const char *reason)
{
    char topic[IOT_TOPIC_LEN];
    char payload[512];

    if (!pub || !status || !reason) return -1;
    snprintf(topic, sizeof(topic), "%s/config/status", pub->prefix);
    snprintf(payload, sizeof(payload),
             "{\"version\":%d,\"status\":\"%s\",\"reason\":\"%s\",\"ts\":%lld}",
             version, status, reason, (long long)time(NULL) * 1000);
    return publish(pub, topic, payload, 0);
}

void iot_mqtt_publisher_destroy(iot_mqtt_publisher_t *pub)
{
    if (!pub) return;
#ifdef IOT_HAVE_PAHO
    MQTTAsync_disconnect(pub->client, NULL);
    MQTTAsync_destroy(&pub->client);
#endif
    free(pub);
}
