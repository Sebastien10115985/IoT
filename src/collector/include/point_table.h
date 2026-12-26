/*
 * 点表（设备与测点）模型 —— 与《物联网demo方案.docx》第四章对应。
 *
 * 三层模型：设备实例（连接参数 + 轮询策略） / 参数模板（template_id） / 测点（寄存器与换算）。
 */
#ifndef IOT_POINT_TABLE_H
#define IOT_POINT_TABLE_H

#include <stddef.h>
#include <stdint.h>

#define IOT_MAX_POINTS_PER_DEVICE 32
#define IOT_MAX_ID_LEN   48
#define IOT_MAX_KEY_LEN  32
#define IOT_MAX_HOST_LEN 64
#define IOT_MAX_UNIT_LEN 16

#ifdef __cplusplus
extern "C" {
#endif

/* Modbus 数据区：03 保持寄存器 / 04 输入寄存器 / 01 线圈 / 02 离散输入 */
typedef enum {
    IOT_FC_READ_COILS        = 1,
    IOT_FC_READ_DISCRETE     = 2,
    IOT_FC_READ_HOLDING      = 3,
    IOT_FC_READ_INPUT        = 4
} iot_function_code_t;

typedef enum {
    IOT_DTYPE_INT16 = 0,
    IOT_DTYPE_UINT16,
    IOT_DTYPE_INT32,
    IOT_DTYPE_UINT32,
    IOT_DTYPE_FLOAT32
} iot_data_type_t;

/* 多字节数据的字序：ABCD 大端 / BADC 字节交换 / CDAB 字交换 / DCBA 小端 */
typedef enum {
    IOT_ORDER_ABCD = 0,
    IOT_ORDER_BADC,
    IOT_ORDER_CDAB,
    IOT_ORDER_DCBA
} iot_byte_order_t;

typedef struct {
    char             key[IOT_MAX_KEY_LEN];   /* 测点名，如 temperature */
    uint8_t          function_code;          /* 见 iot_function_code_t */
    uint16_t         address;                /* 协议地址（0 基，非 40001 记法） */
    uint16_t         count;                  /* 寄存器/位数量 */
    iot_data_type_t  type;
    iot_byte_order_t byte_order;
    double           scale;                  /* 工程量 = 原始值 * scale + offset */
    double           offset;
    char             unit[IOT_MAX_UNIT_LEN];
    double           low;                    /* 告警下限，has_low=0 表示不启用 */
    double           high;                   /* 告警上限，has_high=0 表示不启用 */
    int              has_low;
    int              has_high;
} iot_point_t;

typedef struct {
    char         device_id[IOT_MAX_ID_LEN];    /* 全局唯一，如 MM01-TH-01 */
    char         template_id[IOT_MAX_ID_LEN];  /* 参数模板 ID，如 ID1 */
    char         host[IOT_MAX_HOST_LEN];       /* Modbus 网关/从站地址 */
    uint16_t     port;                         /* 默认 502 */
    uint8_t      slave_id;                     /* 从站地址，RTU over TCP 时有效 */
    uint32_t     poll_interval_ms;             /* 采集周期 */
    uint32_t     timeout_ms;                   /* 单次请求超时 */
    uint32_t     retry;                        /* 失败重试次数 */
    iot_point_t *points;
    size_t       point_count;
} iot_device_config_t;

typedef struct {
    iot_device_config_t *devices;
    size_t               device_count;
} iot_point_table_t;

/* 从 JSON 文件加载点表；成功返回 0，失败返回负值并写 errbuf。 */
int  iot_point_table_load(iot_point_table_t *table, const char *path,
                          char *errbuf, size_t errbuf_len);
void iot_point_table_free(iot_point_table_t *table);

const iot_device_config_t *iot_point_table_find(const iot_point_table_t *table,
                                                const char *device_id);

#ifdef __cplusplus
}
#endif
#endif /* IOT_POINT_TABLE_H */
