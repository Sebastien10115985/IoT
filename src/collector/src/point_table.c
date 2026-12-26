/*
 * 点表 JSON 解析。字段定义见 configs/points.example.json。
 * 依赖 cJSON（IOT_HAVE_CJSON）；未启用时返回错误并提示。
 */
#include "point_table.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef IOT_HAVE_CJSON
#  include "cJSON.h"
#endif

static void set_err(char *errbuf, size_t len, const char *msg)
{
    if (errbuf && len) snprintf(errbuf, len, "%s", msg);
}

#ifdef IOT_HAVE_CJSON

static char *read_file(const char *path, char *errbuf, size_t errbuf_len)
{
    FILE *fp = fopen(path, "rb");
    long size;
    char *buf;

    if (!fp) { set_err(errbuf, errbuf_len, "cannot open file"); return NULL; }
    fseek(fp, 0, SEEK_END);
    size = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    buf = (char *)malloc((size_t)size + 1);
    if (!buf) { fclose(fp); set_err(errbuf, errbuf_len, "out of memory"); return NULL; }
    if (fread(buf, 1, (size_t)size, fp) != (size_t)size) {
        free(buf); fclose(fp);
        set_err(errbuf, errbuf_len, "read failed");
        return NULL;
    }
    buf[size] = '\0';
    fclose(fp);
    return buf;
}

static void copy_str(char *dst, size_t dst_len, const cJSON *obj, const char *name,
                     const char *fallback)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(obj, name);
    const char *src = cJSON_IsString(item) ? item->valuestring : fallback;
    snprintf(dst, dst_len, "%s", src ? src : "");
}

static double get_num(const cJSON *obj, const char *name, double fallback)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(obj, name);
    return cJSON_IsNumber(item) ? item->valuedouble : fallback;
}

static iot_data_type_t parse_type(const char *s)
{
    if (!s) return IOT_DTYPE_INT16;
    if (strcmp(s, "uint16") == 0)  return IOT_DTYPE_UINT16;
    if (strcmp(s, "int32") == 0)   return IOT_DTYPE_INT32;
    if (strcmp(s, "uint32") == 0)  return IOT_DTYPE_UINT32;
    if (strcmp(s, "float32") == 0) return IOT_DTYPE_FLOAT32;
    return IOT_DTYPE_INT16;
}

static iot_byte_order_t parse_order(const char *s)
{
    if (!s) return IOT_ORDER_ABCD;
    if (strcmp(s, "BADC") == 0 || strcmp(s, "BA") == 0) return IOT_ORDER_BADC;
    if (strcmp(s, "CDAB") == 0 || strcmp(s, "CD") == 0) return IOT_ORDER_CDAB;
    if (strcmp(s, "DCBA") == 0 || strcmp(s, "DC") == 0) return IOT_ORDER_DCBA;
    return IOT_ORDER_ABCD;
}

static int parse_points(iot_device_config_t *dev, const cJSON *points)
{
    int i = 0;
    const cJSON *p = NULL;

    dev->point_count = (size_t)cJSON_GetArraySize(points);
    dev->points = (iot_point_t *)calloc(dev->point_count, sizeof(iot_point_t));
    if (!dev->points) return -1;

    cJSON_ArrayForEach(p, points) {
        iot_point_t *pt = &dev->points[i++];
        copy_str(pt->key, sizeof(pt->key), p, "key", "");
        pt->function_code = (uint8_t)get_num(p, "fc", 3);
        pt->address       = (uint16_t)get_num(p, "addr", 0);
        pt->count         = (uint16_t)get_num(p, "count", 1);
        {
            const cJSON *t = cJSON_GetObjectItemCaseSensitive(p, "type");
            const cJSON *o = cJSON_GetObjectItemCaseSensitive(p, "byte_order");
            pt->type       = parse_type(cJSON_IsString(t) ? t->valuestring : NULL);
            pt->byte_order = parse_order(cJSON_IsString(o) ? o->valuestring : NULL);
        }
        pt->scale  = get_num(p, "scale", 1.0);
        pt->offset = get_num(p, "offset", 0.0);
        copy_str(pt->unit, sizeof(pt->unit), p, "unit", "");
        pt->low      = get_num(p, "low", 0.0);
        pt->high     = get_num(p, "high", 0.0);
        pt->has_low  = cJSON_HasObjectItem(p, "low");
        pt->has_high = cJSON_HasObjectItem(p, "high");
    }
    return 0;
}
#endif /* IOT_HAVE_CJSON */

int iot_point_table_load(iot_point_table_t *table, const char *path,
                         char *errbuf, size_t errbuf_len)
{
    if (!table || !path) return -1;
    memset(table, 0, sizeof(*table));

#ifndef IOT_HAVE_CJSON
    (void)path;
    set_err(errbuf, errbuf_len, "built without cJSON; enable IOT_DEPS_MODE=LOCAL with cJSON present");
    return -1;
#else
    {
        char *text = read_file(path, errbuf, errbuf_len);
        cJSON *root, *devices, *d;
        size_t i = 0;

        if (!text) return -1;
        root = cJSON_Parse(text);
        free(text);
        if (!root) { set_err(errbuf, errbuf_len, "invalid JSON"); return -1; }

        devices = cJSON_GetObjectItemCaseSensitive(root, "devices");
        if (!cJSON_IsArray(devices)) {
            cJSON_Delete(root);
            set_err(errbuf, errbuf_len, "missing \"devices\" array");
            return -1;
        }

        table->device_count = (size_t)cJSON_GetArraySize(devices);
        table->devices = (iot_device_config_t *)calloc(table->device_count,
                                                       sizeof(iot_device_config_t));
        if (!table->devices) { cJSON_Delete(root); set_err(errbuf, errbuf_len, "oom"); return -1; }

        cJSON_ArrayForEach(d, devices) {
            iot_device_config_t *dev = &table->devices[i++];
            copy_str(dev->device_id, sizeof(dev->device_id), d, "device_id", "");
            copy_str(dev->template_id, sizeof(dev->template_id), d, "template_id", "");
            copy_str(dev->host, sizeof(dev->host), d, "host", "127.0.0.1");
            dev->port             = (uint16_t)get_num(d, "port", 502);
            dev->slave_id         = (uint8_t)get_num(d, "slave_id", 1);
            dev->poll_interval_ms = (uint32_t)get_num(d, "poll_interval_ms", 2000);
            dev->timeout_ms       = (uint32_t)get_num(d, "timeout_ms", 1000);
            dev->retry            = (uint32_t)get_num(d, "retry", 3);
            if (parse_points(dev, cJSON_GetObjectItemCaseSensitive(d, "points")) != 0) {
                cJSON_Delete(root);
                set_err(errbuf, errbuf_len, "oom while parsing points");
                return -1;
            }
        }
        cJSON_Delete(root);
        return 0;
    }
#endif
}

void iot_point_table_free(iot_point_table_t *table)
{
    if (!table || !table->devices) return;
    for (size_t i = 0; i < table->device_count; ++i)
        free(table->devices[i].points);
    free(table->devices);
    memset(table, 0, sizeof(*table));
}

const iot_device_config_t *iot_point_table_find(const iot_point_table_t *table,
                                                const char *device_id)
{
    if (!table || !device_id) return NULL;
    for (size_t i = 0; i < table->device_count; ++i)
        if (strcmp(table->devices[i].device_id, device_id) == 0)
            return &table->devices[i];
    return NULL;
}
