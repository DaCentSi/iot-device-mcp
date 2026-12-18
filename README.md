# iot-device-mcp

一个 MCP 服务器，让 Claude Code、Cursor 这类 AI 工具能直接调试工业设备：读 Modbus 寄存器、写线圈、解析协议帧、扫描蓝牙设备。

以前调设备是人盯着串口助手改十六进制，现在可以把设备手册和 IP 给 Agent，让它自己读寄存器、对照手册判断状态。这个项目就是中间那层工具。

## 功能

| 工具 | 说明 |
|---|---|
| `modbus_read_registers` | 读保持/输入寄存器，支持 uint16/int16/uint32/int32/float32 解码 |
| `modbus_write_registers` | 写寄存器，写完自动回读校验 |
| `modbus_read_coils` | 读线圈/离散输入 |
| `modbus_write_coils` | 写线圈，写完回读校验 |
| `modbus_parse_frame` | 解析一帧 RTU/TCP 原始字节，含 CRC 校验和异常码翻译 |
| `modbus_build_frame` | 按功能码拼请求帧，拿去串口助手发或对照手册 |
| `ble_scan` | 扫描 BLE 设备，返回名称、地址、信号强度、广播数据 |
| `simulator_start` / `simulator_stop` | 内置 Modbus TCP 模拟器，没硬件也能试 |

Modbus 编解码和 CRC 是手写的，没有依赖 pymodbus。TCP 客户端只用标准库 socket。唯一的硬依赖是 MCP 官方 SDK；BLE 扫描需要 bleak，是可选依赖。

## 快速开始

需要 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)。

```bash
git clone https://github.com/DaCentSi/iot-device-mcp.git
cd iot-device-mcp
uv sync
```

在 MCP 客户端里加上这个服务器。Claude Code：

```bash
claude mcp add iot-device -- uv run --directory /path/to/iot-device-mcp iot-device-mcp serve
```

Cursor 或其他支持 MCP 的工具，配置 JSON：

```json
{
  "mcpServers": {
    "iot-device": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/iot-device-mcp", "iot-device-mcp", "serve"]
    }
  }
}
```

配好后在对话里直接说：

> 启动模拟器，然后读 127.0.0.1:1502 的保持寄存器 0 到 2，告诉我温度和湿度。

模拟器预置了温湿度变送器的数据：寄存器 0 = 253（25.3 度），1 = 612（61.2 %RH），2 = 1（运行），线圈 0 = ON。写进去的值可以再读出来。

有真设备时把 host 换成设备 IP、端口换成 502 即可。

## 单独用模拟器和 BLE 扫描

```bash
uv run iot-device-mcp simulate --port 1502   # Modbus TCP 模拟器
uv sync --extra ble                          # BLE 扫描需要先装 bleak
uv run iot-device-mcp scan                   # 扫 5 秒
```

## 说明和限制

- Modbus 只做了 TCP 客户端。RTU 串口直连还没做，目前 RTU 是帧的拼装和解析，给抓包分析用。需要串口的话欢迎提 issue 或 PR。
- 写操作没有做权限控制。Agent 能写寄存器就意味着它能改设备参数，生产设备上用之前想清楚，最好先在模拟器或测试设备上验证。
- 模拟器每类数据 1000 个点，地址超了返回异常码 2，和真设备行为一致。
- BLE 目前只有扫描。连接、读写特征值还没做。

## 开发

```bash
uv sync
uv run pytest -q
```

代码结构：

```
src/iot_device_mcp/
  modbus.py     编解码、CRC、帧解析、TCP 客户端
  simulator.py  Modbus TCP 模拟器
  ble.py        BLE 扫描（bleak 可选）
  server.py     MCP 工具定义
  cli.py        命令行入口
```

## License

MIT
