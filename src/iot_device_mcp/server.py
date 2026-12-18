"""MCP 服务器：把 Modbus 调试能力暴露成 AI Agent 能调用的工具。

工具设计原则：参数用设备工程师的语言（地址、寄存器、功能码），
返回值带原始值和解码值，Agent 不需要自己算。
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import modbus
from .ble import scan_ble
from .simulator import Simulator

mcp = FastMCP("iot-device-mcp")

_simulator: Simulator | None = None


def _client(host: str, port: int, unit_id: int) -> modbus.ModbusTcpClient:
    return modbus.ModbusTcpClient(host, port, unit_id)


@mcp.tool()
def modbus_read_registers(
    host: str, address: int, quantity: int = 1, port: int = 502,
    unit_id: int = 1, function: int = 3, data_type: str = "uint16",
) -> dict:
    """读 Modbus 寄存器。function=3 保持寄存器，4 输入寄存器。
    data_type 可选 uint16/int16/uint32/int32/float32，32 位类型每两个寄存器解一个值。"""
    try:
        raw = _client(host, port, unit_id).read_registers(address, quantity, function)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True, "address": address, "raw": raw,
        "values": modbus.decode_registers(raw, data_type),
        "raw_hex": [f"{v:#06x}" for v in raw],
    }


@mcp.tool()
def modbus_write_registers(
    host: str, address: int, values: list[int], port: int = 502, unit_id: int = 1,
) -> dict:
    """写保持寄存器（一个或多个）。写完自动回读校验，避免写了个寂寞。"""
    client = _client(host, port, unit_id)
    try:
        if len(values) == 1:
            client.write_register(address, values[0])
        else:
            client.write_registers(address, values)
        readback = client.read_registers(address, len(values))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "written": values, "readback": readback, "match": readback == values}


@mcp.tool()
def modbus_read_coils(
    host: str, address: int, quantity: int = 1, port: int = 502,
    unit_id: int = 1, function: int = 1,
) -> dict:
    """读线圈/离散输入。function=1 线圈，2 离散输入。"""
    try:
        values = _client(host, port, unit_id).read_coils(address, quantity, function)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "address": address, "values": values}


@mcp.tool()
def modbus_write_coils(
    host: str, address: int, values: list[bool], port: int = 502, unit_id: int = 1,
) -> dict:
    """写线圈（一个或多个），写完回读校验。"""
    client = _client(host, port, unit_id)
    try:
        if len(values) == 1:
            client.write_coil(address, values[0])
        else:
            client.write_coils(address, values)
        readback = client.read_coils(address, len(values))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "written": values, "readback": readback, "match": readback == values}


@mcp.tool()
def modbus_parse_frame(frame_hex: str, transport: str = "auto") -> dict:
    """解析一帧 Modbus 原始字节（十六进制，可带空格）。transport: rtu/tcp/auto。
    抓包分析、对照设备手册时用。"""
    try:
        frame = bytes.fromhex(frame_hex.replace(" ", "").replace("0x", ""))
        return {"ok": True, **modbus.parse_frame(frame, transport)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def modbus_build_frame(
    function: int, address: int, quantity_or_value: int = 1,
    unit_id: int = 1, transport: str = "rtu",
) -> dict:
    """拼一帧读/写单寄存器请求，给串口助手或对照手册用。transport: rtu/tcp。"""
    if function in (1, 2, 3, 4):
        pdu = modbus.build_read_pdu(function, address, quantity_or_value)
    elif function == 6:
        pdu = modbus.build_write_single_register_pdu(address, quantity_or_value)
    elif function == 5:
        pdu = modbus.build_write_single_coil_pdu(address, bool(quantity_or_value))
    else:
        return {"ok": False, "error": f"不支持拼帧的功能码: {function}（支持 1/2/3/4/5/6）"}
    frame = modbus.wrap_rtu(unit_id, pdu) if transport == "rtu" else modbus.wrap_tcp(1, unit_id, pdu)
    return {"ok": True, "frame_hex": frame.hex(" "), "pdu_hex": pdu.hex(" ")}


@mcp.tool()
def ble_scan(timeout: float = 5.0) -> dict:
    """扫描周围 BLE 设备，返回名称、地址、信号强度、广播数据。需要 bleak 和蓝牙硬件。"""
    return scan_ble(timeout)


@mcp.tool()
def simulator_start(port: int = 1502) -> dict:
    """启动内置 Modbus TCP 模拟器（127.0.0.1），没有真设备时用它演示读写。
    预置数据：保持寄存器 0=253（温度25.3），1=612（湿度61.2），线圈 0=ON。"""
    global _simulator
    if _simulator:
        return {"ok": True, "already_running": True, "port": _simulator.port}
    try:
        _simulator = Simulator(port=port).start()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "host": "127.0.0.1", "port": _simulator.port}


@mcp.tool()
def simulator_stop() -> dict:
    """停止内置模拟器。"""
    global _simulator
    if _simulator:
        _simulator.stop()
        _simulator = None
    return {"ok": True}


def main():
    mcp.run()  # 默认 stdio 传输，MCP 客户端拉起本进程通信
