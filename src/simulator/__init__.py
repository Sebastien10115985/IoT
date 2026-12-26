"""独立 Modbus TCP 模拟器（纯 Python 标准库实现，无新增第三方依赖）。

与真实设备一样对外提供 FC03/FC04 服务，供现有 C 采集器通过 libmodbus 走真实协议采集。
"""

from .modbus_server import ModbusSimulator, load_config

__all__ = ["ModbusSimulator", "load_config"]
