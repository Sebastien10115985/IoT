/*
 * Modbus 多连接轮询实现。
 * 依赖 libmodbus（IOT_HAVE_MODBUS）；未启用时提供占位实现，便于先跑通工程框架。
 * 每轮聚合单设备全部测点为一条 iot_device_sample_t，与 docs/message-contract.md 一致。
 */
#include "modbus_poller.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef IOT_HAVE_MODBUS
#  include <modbus.h>
#endif

#if defined(_WIN32)
#  include <windows.h>
#else
#  include <sys/time.h>
#endif

typedef struct {
    const iot_device_config_t *cfg;
#ifdef IOT_HAVE_MODBUS
    modbus_t *ctx;
#endif
    int64_t   next_poll_ms;
    uint32_t  seq;            /* 每设备单调递增序号 */
    uint32_t  fail_count;
    int       connected;
} iot_device_state_t;

struct iot_poller {
    iot_device_state_t      *devices;
    size_t                   count;
    iot_device_sample_cb     cb;
    void                    *user;
};

static int64_t now_ms(void)
{
#if defined(_WIN32)
    return (int64_t)GetTickCount64();
#else
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (int64_t)tv.tv_sec * 1000 + tv.tv_usec / 1000;
#endif
}

iot_poller_t *iot_poller_create(const iot_point_table_t *table,
                                iot_device_sample_cb cb, void *user)
{
    iot_poller_t *p;

    if (!table || !cb) return NULL;
    p = (iot_poller_t *)calloc(1, sizeof(*p));
    if (!p) return NULL;
    p->count = table->device_count;
    p->cb    = cb;
    p->user  = user;
    p->devices = (iot_device_state_t *)calloc(p->count, sizeof(iot_device_state_t));
    if (!p->devices) { free(p); return NULL; }

    for (size_t i = 0; i < p->count; ++i) {
        p->devices[i].cfg = &table->devices[i];
        /* 错开首次轮询，避免同一时刻集中打满网关 */
        p->devices[i].next_poll_ms = now_ms() + (int64_t)(i * 50);
    }
    return p;
}

#ifdef IOT_HAVE_MODBUS

/* 按数据类型与字序把寄存器数组换算成工程量 */
static double decode_value(const iot_point_t *pt, const uint16_t *regs)
{
    uint16_t r[4] = {0, 0, 0, 0};
    uint32_t raw32;
    double raw;

    switch (pt->byte_order) {
    case IOT_ORDER_BADC:
        for (int i = 0; i < pt->count && i < 4; ++i)
            r[i] = (uint16_t)((regs[i] >> 8) | (regs[i] << 8));
        break;
    case IOT_ORDER_CDAB:
        if (pt->count >= 2) { r[0] = regs[1]; r[1] = regs[0]; }
        else r[0] = regs[0];
        break;
    case IOT_ORDER_DCBA:
        if (pt->count >= 2) {
            r[0] = (uint16_t)((regs[1] >> 8) | (regs[1] << 8));
            r[1] = (uint16_t)((regs[0] >> 8) | (regs[0] << 8));
        } else r[0] = regs[0];
        break;
    case IOT_ORDER_ABCD:
    default:
        for (int i = 0; i < pt->count && i < 4; ++i) r[i] = regs[i];
        break;
    }

    switch (pt->type) {
    case IOT_DTYPE_UINT16:  raw = (double)r[0]; break;
    case IOT_DTYPE_INT16:   raw = (double)(int16_t)r[0]; break;
    case IOT_DTYPE_UINT32:  raw = (double)(((uint32_t)r[0] << 16) | r[1]); break;
    case IOT_DTYPE_INT32:
        raw32 = ((uint32_t)r[0] << 16) | r[1];
        raw   = (double)(int32_t)raw32;
        break;
    case IOT_DTYPE_FLOAT32: {
        uint32_t bits = ((uint32_t)r[0] << 16) | r[1];
        float f;
        memcpy(&f, &bits, sizeof(f));
        raw = (double)f;
        break;
    }
    default: raw = (double)r[0]; break;
    }
    return raw * pt->scale + pt->offset;
}

static void emit_sample(iot_poller_t *p, iot_device_state_t *st, iot_quality_t quality)
{
    iot_device_sample_t sample;
    memset(&sample, 0, sizeof(sample));
    snprintf(sample.device_id, sizeof(sample.device_id), "%s", st->cfg->device_id);
    snprintf(sample.template_id, sizeof(sample.template_id), "%s", st->cfg->template_id);
    sample.timestamp_ms = now_ms();
    sample.seq          = ++st->seq;
    sample.quality      = quality;
    p->cb(&sample, p->user);
}

static int poll_device(iot_poller_t *p, iot_device_state_t *st)
{
    const iot_device_config_t *cfg = st->cfg;
    iot_device_sample_t sample;
    int bad = 0;

    if (!st->connected) {
        st->ctx = modbus_new_tcp(cfg->host, (int)cfg->port);
        if (!st->ctx) { emit_sample(p, st, IOT_QUALITY_BAD); return 1; }
        modbus_set_slave(st->ctx, cfg->slave_id);
        modbus_set_response_timeout(st->ctx, cfg->timeout_ms / 1000,
                                   (cfg->timeout_ms % 1000) * 1000);
        if (modbus_connect(st->ctx) != 0) {
            modbus_free(st->ctx);
            st->ctx = NULL;
            emit_sample(p, st, IOT_QUALITY_BAD);
            return 1;
        }
        st->connected = 1;
        printf("[info] modbus connected: %s (%s:%u)\n", cfg->device_id, cfg->host, cfg->port);
    }

    memset(&sample, 0, sizeof(sample));
    snprintf(sample.device_id, sizeof(sample.device_id), "%s", cfg->device_id);
    snprintf(sample.template_id, sizeof(sample.template_id), "%s", cfg->template_id);
    sample.timestamp_ms = now_ms();
    sample.seq          = ++st->seq;
    sample.quality      = IOT_QUALITY_GOOD;

    for (size_t i = 0; i < cfg->point_count; ++i) {
        const iot_point_t *pt = &cfg->points[i];
        uint16_t regs[4] = {0, 0, 0, 0};
        int rc = -1;

        /* TODO: 相邻且同功能码的测点合并为一次批量读取，减少往返 */
        switch (pt->function_code) {
        case IOT_FC_READ_HOLDING:
            rc = modbus_read_registers(st->ctx, pt->address, pt->count, regs);
            break;
        case IOT_FC_READ_INPUT:
            rc = modbus_read_input_registers(st->ctx, pt->address, pt->count, regs);
            break;
        default:
            /* TODO: 01/02 位量读取（modbus_read_bits / modbus_read_input_bits） */
            break;
        }

        if (rc >= 0) {
            if (sample.value_count < IOT_MAX_SAMPLE_VALUES) {
                snprintf(sample.keys[sample.value_count], sizeof(sample.keys[0]), "%s", pt->key);
                sample.values[sample.value_count] = decode_value(pt, regs);
                ++sample.value_count;
            }
            st->fail_count = 0;
        } else {
            bad = 1;
            if (++st->fail_count > cfg->retry) {
                /* 连续失败：断开连接，下个周期重建，并上报坏质量 */
                modbus_close(st->ctx);
                modbus_free(st->ctx);
                st->ctx = NULL;
                st->connected = 0;
                st->fail_count = 0;
                break;
            }
        }
    }

    sample.quality = bad ? IOT_QUALITY_BAD : IOT_QUALITY_GOOD;
    p->cb(&sample, p->user);
    return 1;
}
#endif /* IOT_HAVE_MODBUS */

int iot_poller_run_once(iot_poller_t *poller)
{
    int64_t now;
    int produced = 0;

    if (!poller) return 0;
    now = now_ms();
    for (size_t i = 0; i < poller->count; ++i) {
        iot_device_state_t *st = &poller->devices[i];
        if (now < st->next_poll_ms) continue;
        st->next_poll_ms = now + st->cfg->poll_interval_ms;
#ifdef IOT_HAVE_MODBUS
        produced += poll_device(poller, st);
#else
        /* 占位实现：仅打印调度信息，验证点表加载与调度节奏 */
        printf("[stub] poll %s (%zu points)\n", st->cfg->device_id, st->cfg->point_count);
#endif
    }
    return produced;
}

int iot_poller_next_delay_ms(iot_poller_t *poller)
{
    int64_t now, best;
    if (!poller || poller->count == 0) return 500;
    now = now_ms();
    best = poller->devices[0].next_poll_ms;
    for (size_t i = 1; i < poller->count; ++i)
        if (poller->devices[i].next_poll_ms < best) best = poller->devices[i].next_poll_ms;
    best -= now;
    if (best < 0) best = 0;
    if (best > 60000) best = 60000;
    return (int)best;
}

void iot_poller_transfer_seq(iot_poller_t *from, iot_poller_t *to)
{
    if (!from || !to) return;
    for (size_t i = 0; i < to->count; ++i) {
        for (size_t j = 0; j < from->count; ++j) {
            if (strcmp(to->devices[i].cfg->device_id, from->devices[j].cfg->device_id) == 0) {
                to->devices[i].seq = from->devices[j].seq;
                break;
            }
        }
    }
}

void iot_poller_destroy(iot_poller_t *poller)
{
    if (!poller) return;
#ifdef IOT_HAVE_MODBUS
    for (size_t i = 0; i < poller->count; ++i) {
        if (poller->devices[i].ctx) {
            modbus_close(poller->devices[i].ctx);
            modbus_free(poller->devices[i].ctx);
        }
    }
#endif
    free(poller->devices);
    free(poller);
}
