import struct

import pytest

from iot_device_mcp import modbus
from iot_device_mcp.modbus import ModbusError


def test_crc_known_vector():
    # 经典校验向量：01 03 00 00 00 0A 的 CRC 是 0xCDC5，帧内低字节在前 C5 CD
    frame = modbus.wrap_rtu(1, modbus.build_read_pdu(3, 0, 10))
    assert frame.hex() == "01030000000ac5cd"


def test_rtu_roundtrip():
    frame = modbus.wrap_rtu(7, modbus.build_write_single_register_pdu(0x10, 0x1234))
    unit_id, pdu = modbus.unwrap_rtu(frame)
    assert unit_id == 7
    assert pdu == bytes.fromhex("0600101234")


def test_rtu_bad_crc():
    frame = bytearray(modbus.wrap_rtu(1, modbus.build_read_pdu(3, 0, 1)))
    frame[-1] ^= 0xFF
    with pytest.raises(ModbusError, match="CRC"):
        modbus.unwrap_rtu(bytes(frame))


def test_parse_register_response():
    pdu = bytes([3, 4]) + struct.pack(">HH", 253, 612)
    assert modbus.parse_response_pdu(pdu)["values"] == [253, 612]


def test_parse_coil_response():
    pdu = bytes([1, 1, 0b101])
    assert modbus.parse_response_pdu(pdu)["values"][:3] == [True, False, True]


def test_parse_exception():
    with pytest.raises(ModbusError, match="非法数据地址"):
        modbus.parse_response_pdu(bytes([0x83, 2]))


def test_write_multiple_coils_packing():
    pdu = modbus.build_write_multiple_coils_pdu(0, [True, False, True] + [False] * 6)
    assert pdu[6:] == bytes([0b101, 0])


def test_decode_types():
    assert modbus.decode_registers([0xFFFF], "int16") == [-1]
    assert modbus.decode_registers([0x0001, 0x0000], "uint32") == [65536]
    # 25.5 的 float32 是 0x41CC0000
    assert modbus.decode_registers([0x41CC, 0x0000], "float32") == [25.5]


def test_parse_frame_rtu_auto():
    frame = modbus.wrap_rtu(1, bytes([3, 2]) + struct.pack(">H", 253))
    result = modbus.parse_frame(frame)
    assert result["transport"] == "rtu"
    assert result["function_name"] == "读保持寄存器"
    assert result["decoded"]["values"] == [253]


def test_parse_frame_tcp():
    frame = modbus.wrap_tcp(9, 1, modbus.build_read_pdu(3, 0, 2))
    result = modbus.parse_frame(frame, "tcp")
    assert result["transaction_id"] == 9
    assert result["function"] == 3
