import pytest

from iot_device_mcp.modbus import ModbusError, ModbusTcpClient
from iot_device_mcp.simulator import Simulator


@pytest.fixture()
def client():
    sim = Simulator(port=0).start()  # 端口 0 让系统分配，避免冲突
    yield ModbusTcpClient("127.0.0.1", sim.port)
    sim.stop()


def test_read_preset_registers(client):
    assert client.read_registers(0, 3) == [253, 612, 1]


def test_write_then_read(client):
    client.write_register(10, 1234)
    assert client.read_registers(10, 1) == [1234]
    client.write_registers(20, [1, 2, 3])
    assert client.read_registers(20, 3) == [1, 2, 3]


def test_coils(client):
    assert client.read_coils(0, 1) == [True]
    client.write_coil(1, True)
    client.write_coils(2, [True, False, True])
    assert client.read_coils(0, 5) == [True, True, True, False, True]


def test_out_of_range_exception(client):
    with pytest.raises(ModbusError, match="非法数据地址"):
        client.read_registers(999, 5)
