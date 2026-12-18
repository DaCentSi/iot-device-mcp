"""Modbus 编解码与 TCP 客户端，手写实现，不依赖第三方库。

只做三件事：拼帧、拆帧、算 CRC。协议本身不复杂，手写的好处是
出问题时能逐字节对照抓包，而不是去翻库的源码。

支持功能码：01/02 读线圈/离散输入，03/04 读寄存器，
05 写单线圈，06 写单寄存器，0F 写多线圈，10 写多寄存器。
"""

from __future__ import annotations

import socket
import struct

# 异常码对照表，设备返回异常时功能码最高位置 1，后跟一个异常码
EXCEPTIONS = {
    1: "非法功能码",
    2: "非法数据地址",
    3: "非法数据值",
    4: "从站设备故障",
    5: "确认（处理中）",
    6: "从站忙",
    8: "存储奇偶校验错误",
    10: "网关路径不可用",
    11: "网关目标无响应",
}

FUNCTION_NAMES = {
    1: "读线圈",
    2: "读离散输入",
    3: "读保持寄存器",
    4: "读输入寄存器",
    5: "写单线圈",
    6: "写单寄存器",
    15: "写多线圈",
    16: "写多寄存器",
}


class ModbusError(Exception):
    """设备返回的 Modbus 异常，或帧格式错误。"""


def crc16(data: bytes) -> int:
    """Modbus RTU 的 CRC-16，初值 0xFFFF，多项式 0xA001（0x8005 的反射形式）。"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            # 最低位为 1 时右移后异或多项式，否则只右移
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def build_read_pdu(function: int, address: int, quantity: int) -> bytes:
    """读请求 PDU：功能码 + 起始地址 + 数量，都是大端。"""
    return struct.pack(">BHH", function, address, quantity)


def build_write_single_register_pdu(address: int, value: int) -> bytes:
    return struct.pack(">BHH", 6, address, value & 0xFFFF)


def build_write_single_coil_pdu(address: int, on: bool) -> bytes:
    # 线圈开用 0xFF00，关用 0x0000，这是协议规定的固定值
    return struct.pack(">BHH", 5, address, 0xFF00 if on else 0x0000)


def build_write_multiple_registers_pdu(address: int, values: list[int]) -> bytes:
    body = b"".join(struct.pack(">H", v & 0xFFFF) for v in values)
    return struct.pack(">BHHB", 16, address, len(values), len(body)) + body


def build_write_multiple_coils_pdu(address: int, values: list[bool]) -> bytes:
    # 线圈按位打包，第一个线圈在第一个字节的最低位
    packed = bytearray((len(values) + 7) // 8)
    for i, on in enumerate(values):
        if on:
            packed[i // 8] |= 1 << (i % 8)
    return struct.pack(">BHHB", 15, address, len(values), len(packed)) + bytes(packed)


def parse_response_pdu(pdu: bytes) -> dict:
    """解析响应 PDU，返回结构化结果。异常响应直接抛 ModbusError。"""
    if not pdu:
        raise ModbusError("空帧")
    function = pdu[0]
    if function & 0x80:
        code = pdu[1] if len(pdu) > 1 else 0
        raise ModbusError(f"设备异常 {code}: {EXCEPTIONS.get(code, '未知')}")
    if function in (1, 2):
        # 字节数 + 按位打包的线圈状态
        count = pdu[1]
        bits = []
        for byte in pdu[2:2 + count]:
            bits.extend(bool(byte >> i & 1) for i in range(8))
        return {"function": function, "values": bits}
    if function in (3, 4):
        count = pdu[1]
        values = [struct.unpack(">H", pdu[i:i + 2])[0] for i in range(2, 2 + count, 2)]
        return {"function": function, "values": values}
    if function in (5, 6, 15, 16):
        # 写响应回显地址和值/数量
        address, value = struct.unpack(">HH", pdu[1:5])
        return {"function": function, "address": address, "value": value}
    raise ModbusError(f"不支持的功能码: {function}")


def wrap_rtu(unit_id: int, pdu: bytes) -> bytes:
    """RTU 帧：从站地址 + PDU + CRC（低字节在前）。"""
    frame = bytes([unit_id]) + pdu
    return frame + struct.pack("<H", crc16(frame))


def unwrap_rtu(frame: bytes) -> tuple[int, bytes]:
    """拆 RTU 帧并校验 CRC，返回 (从站地址, PDU)。"""
    if len(frame) < 4:
        raise ModbusError("RTU 帧太短")
    body, crc_bytes = frame[:-2], frame[-2:]
    expected = struct.unpack("<H", crc_bytes)[0]
    actual = crc16(body)
    if expected != actual:
        raise ModbusError(f"CRC 校验失败: 帧内 {expected:#06x}，计算 {actual:#06x}")
    return body[0], body[1:]


def wrap_tcp(transaction_id: int, unit_id: int, pdu: bytes) -> bytes:
    """TCP 帧：MBAP 头（事务号/协议号/长度/单元号）+ PDU，无 CRC。"""
    return struct.pack(">HHHB", transaction_id, 0, len(pdu) + 1, unit_id) + pdu


def parse_frame(frame: bytes, transport: str = "auto") -> dict:
    """把一帧原始字节拆给人看，调试抓包时用。transport: rtu / tcp / auto。"""
    if transport == "auto":
        # TCP 帧第 3-4 字节是协议号，恒为 0；RTU 帧 CRC 校验能过。
        # 先试 CRC，过了就是 RTU，否则按 TCP 拆。
        try:
            unwrap_rtu(frame)
            transport = "rtu"
        except ModbusError:
            transport = "tcp"
    if transport == "rtu":
        unit_id, pdu = unwrap_rtu(frame)
        result = {"transport": "rtu", "unit_id": unit_id, "crc_ok": True}
    else:
        if len(frame) < 8:
            raise ModbusError("TCP 帧太短")
        tid, protocol, length, unit_id = struct.unpack(">HHHB", frame[:7])
        pdu = frame[7:]
        result = {
            "transport": "tcp", "transaction_id": tid, "protocol_id": protocol,
            "length": length, "unit_id": unit_id,
        }
    function = pdu[0] & 0x7F if pdu else 0
    result["function"] = function
    result["function_name"] = FUNCTION_NAMES.get(function, "未知")
    result["pdu_hex"] = pdu.hex(" ")
    if pdu and pdu[0] & 0x80:
        code = pdu[1] if len(pdu) > 1 else 0
        result["exception"] = {"code": code, "meaning": EXCEPTIONS.get(code, "未知")}
    else:
        # 尽量按响应解析，失败就只给原始 PDU（请求帧长得不一样）
        try:
            result["decoded"] = parse_response_pdu(pdu)
        except (ModbusError, struct.error, IndexError):
            pass
    return result


def decode_registers(values: list[int], data_type: str = "uint16") -> list:
    """把原始寄存器值按数据类型解码。32 位类型占两个寄存器，大端字序。"""
    if data_type == "uint16":
        return list(values)
    if data_type == "int16":
        return [v - 0x10000 if v >= 0x8000 else v for v in values]
    if data_type in ("uint32", "int32", "float32"):
        out = []
        fmt = {"uint32": ">I", "int32": ">i", "float32": ">f"}[data_type]
        for i in range(0, len(values) - 1, 2):
            out.append(struct.unpack(fmt, struct.pack(">HH", values[i], values[i + 1]))[0])
        return out
    raise ModbusError(f"不支持的数据类型: {data_type}（可选 uint16/int16/uint32/int32/float32）")


class ModbusTcpClient:
    """最小 Modbus TCP 客户端，一次连接发一个请求就关。

    调试场景请求频率低，短连接最简单，也不用处理断线重连状态。
    """

    def __init__(self, host: str, port: int = 502, unit_id: int = 1, timeout: float = 3.0):
        self.host, self.port, self.unit_id, self.timeout = host, port, unit_id, timeout
        self._tid = 0

    def execute(self, pdu: bytes) -> dict:
        self._tid = (self._tid + 1) & 0xFFFF
        frame = wrap_tcp(self._tid, self.unit_id, pdu)
        with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
            sock.sendall(frame)
            header = self._recv_exact(sock, 7)
            length = struct.unpack(">H", header[4:6])[0]
            body = self._recv_exact(sock, length - 1)  # 长度含单元号，已读掉
        return parse_response_pdu(body)

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        # TCP 是字节流，一次 recv 不保证读满，必须循环
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                raise ModbusError("连接被设备关闭")
            data += chunk
        return data

    def read_registers(self, address: int, quantity: int, function: int = 3) -> list[int]:
        return self.execute(build_read_pdu(function, address, quantity))["values"]

    def read_coils(self, address: int, quantity: int, function: int = 1) -> list[bool]:
        return self.execute(build_read_pdu(function, address, quantity))["values"][:quantity]

    def write_register(self, address: int, value: int) -> dict:
        return self.execute(build_write_single_register_pdu(address, value))

    def write_registers(self, address: int, values: list[int]) -> dict:
        return self.execute(build_write_multiple_registers_pdu(address, values))

    def write_coil(self, address: int, on: bool) -> dict:
        return self.execute(build_write_single_coil_pdu(address, on))

    def write_coils(self, address: int, values: list[bool]) -> dict:
        return self.execute(build_write_multiple_coils_pdu(address, values))
