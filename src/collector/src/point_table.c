/*
 * 点表 JSON 解析与严格校验。字段定义见 configs/points.schema.json 与 configs/points.example.json。
 * 依赖 cJSON（IOT_HAVE_CJSON）；未启用时返回错误并提示。
 * 任何校验失败都会释放已解析内容并返回 -1，保证热重载时旧配置不被破坏。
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

static void set_errf(char *errbuf, size_t len, const char *fmt, int a, int b)
{
    if (errbuf && len) snprintf(errbuf, len, fmt, a, b);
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
    if (size < 0 || size > 4 * 1024 * 1024) {
        fclose(fp); set_err(errbuf, errbuf_len, "invalid file size"); return NULL;
    }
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

static int is_number(const cJSON *obj, const char *name)
{
    return cJSON_IsNumber(cJSON_GetObjectItemCaseSensitive(obj, name));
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
    if (strcmp(s, "ABCD") == 0 || strcmp(s, "AB") == 0) return IOT_ORDER_ABCD;
    if (strcmp(s, "BADC") == 0 || strcmp(s, "BA") == 0) return IOT_ORDER_BADC;
    if (strcmp(s, "CDAB") == 0 || strcmp(s, "CD") == 0) return IOT_ORDER_CDAB;
    if (strcmp(s, "DCBA") == 0) return IOT_ORDER_DCBA;
    return IOT_ORDER_ABCD;
}

static int expected_words(iot_data_type_t type)
{
    return (type == IOT_DTYPE_INT32 || type == IOT_DTYPE_UINT32 ||
            type == IOT_DTYPE_FLOAT32) ? 2 : 1;
}

static int valid_key(const char *s)
{
    size_t i, len;
    if (!s || !*s) return 0;
    len = strlen(s);
    if (!((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z') || s[0] == '_'))
        return 0;
    for (i = 1; i < len; ++i) {
        char c = s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
              (c >= '0' && c <= '9') || c == '_'))
            return 0;
    }
    return 1;
}

static int parse_points(iot_device_config_t *dev, const cJSON *points,
                        char *errbuf, size_t errbuf_len)
{
    int i = 0;
    const cJSON *p = NULL;
    size_t n;

    if (!cJSON_IsArray(points)) {
        set_err(errbuf, errbuf_len, "missing or invalid \"points\" array");
        return -1;
    }
    n = (size_t)cJSON_GetArraySize(points);
    if (n == 0 || n > IOT_MAX_POINTS_PER_DEVICE) {
        set_errf(errbuf, errbuf_len, "point count out of range: %d", (int)n, 0);
        return -1;
    }
    dev->point_count = n;
    dev->points = (iot_point_t *)calloc(n, sizeof(iot_point_t));
    if (!dev->points) { set_err(errbuf, errbuf_len, "oom"); return -1; }

    cJSON_ArrayForEach(p, points) {
        iot_point_t *pt = &dev->points[i++];
        const cJSON *t = cJSON_GetObjectItemCaseSensitive(p, "type");
        const cJSON *o = cJSON_GetObjectItemCaseSensitive(p, "byte_order");
        const char *order = cJSON_IsString(o) ? o->valuestring : "AB";
        size_t j;

        copy_str(pt->key, sizeof(pt->key), p, "key", "");
        if (!valid_key(pt->key)) {
            set_err(errbuf, errbuf_len, "invalid point key");
            return -1;
        }
        for (j = 0; j < i - 1; ++j)
            if (strcmp(dev->points[j].key, pt->key) == 0) {
                set_err(errbuf, errbuf_len, "duplicate point key");
                return -1;
            }

        pt->function_code = (uint8_t)get_num(p, "fc", 3);
        pt->address       = (uint16_t)get_num(p, "addr", 0);
        pt->count         = (uint16_t)get_num(p, "count", 1);
        pt->type          = parse_type(cJSON_IsString(t) ? t->valuestring : NULL);
        pt->byte_order    = parse_order(order);
        pt->scale         = get_num(p, "scale", 1.0);
        pt->offset        = get_num(p, "offset", 0.0);
        copy_str(pt->unit, sizeof(pt->unit), p, "unit", "");
        pt->low      = get_num(p, "low", 0.0);
        pt->high     = get_num(p, "high", 0.0);
        pt->has_low  = cJSON_HasObjectItem(p, "low");
        pt->has_high = cJSON_HasObjectItem(p, "high");

        if (pt->function_code != 3 && pt->function_code != 4) {
            set_err(errbuf, errbuf_len, "fc must be 3 or 4");
            return -1;
        }
        if (!is_number(p, "addr") || !is_number(p, "count")) {
            set_err(errbuf, errbuf_len, "point addr/count must be numbers");
            return -1;
        }
        if (pt->count != (uint16_t)expected_words(pt->type)) {
            set_errf(errbuf, errbuf_len, "count %d does not match type", (int)pt->count, 0);
            return -1;
        }
        if ((uint32_t)pt->address + pt->count > 65536) {
            set_err(errbuf, errbuf_len, "register address overflow");
            return -1;
        }
        if (pt->scale <= 0.0) {
            set_err(errbuf, errbuf_len, "scale must be > 0");
            return -1;
        }
        if (strlen(order) != 2 && strlen(order) != 4) {
            set_err(errbuf, errbuf_len, "invalid byte_order");
            return -1;
        }
        if (pt->has_low && pt->has_high && pt->low > pt->high) {
            set_err(errbuf, errbuf_len, "low must be <= high");
            return -1;
        }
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
        if (!cJSON_IsArray(devices) || cJSON_GetArraySize(devices) == 0) {
            cJSON_Delete(root);
            set_err(errbuf, errbuf_len, "missing or empty \"devices\" array");
            return -1;
        }

        table->device_count = (size_t)cJSON_GetArraySize(devices);
        table->devices = (iot_device_config_t *)calloc(table->device_count,
                                                       sizeof(iot_device_config_t));
        if (!table->devices) { cJSON_Delete(root); set_err(errbuf, errbuf_len, "oom"); return -1; }

        cJSON_ArrayForEach(d, devices) {
            iot_device_config_t *dev = &table->devices[i++];
            size_t j;
            copy_str(dev->device_id, sizeof(dev->device_id), d, "device_id", "");
            copy_str(dev->template_id, sizeof(dev->template_id), d, "template_id", "");
            copy_str(dev->host, sizeof(dev->host), d, "host", "");
            dev->port             = (uint16_t)get_num(d, "port", 502);
            dev->slave_id         = (uint8_t)get_num(d, "slave_id", 1);
            dev->poll_interval_ms = (uint32_t)get_num(d, "poll_interval_ms", 2000);
            dev->timeout_ms       = (uint32_t)get_num(d, "timeout_ms", 1000);
            dev->retry            = (uint32_t)get_num(d, "retry", 3);
            if (!*dev->device_id || !*dev->template_id || !*dev->host) {
                set_err(errbuf, errbuf_len, "device_id/template_id/host required");
                goto fail;
            }
            for (j = 0; j < i - 1; ++j)
                if (strcmp(table->devices[j].device_id, dev->device_id) == 0) {
                    set_err(errbuf, errbuf_len, "duplicate device_id");
                    goto fail;
                }
            if (dev->port < 1 || dev->slave_id < 1 || dev->slave_id > 247 ||
                dev->poll_interval_ms < 100 || dev->timeout_ms < 50 || dev->retry > 10) {
                set_err(errbuf, errbuf_len, "device parameter out of range");
                goto fail;
            }
            if (parse_points(dev, cJSON_GetObjectItemCaseSensitive(d, "points"),
                             errbuf, errbuf_len) != 0)
                goto fail;
        }
        cJSON_Delete(root);
        return 0;
fail:
        cJSON_Delete(root);
        iot_point_table_free(table);
        return -1;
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
