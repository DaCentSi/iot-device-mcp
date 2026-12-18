"""命令行入口：serve 跑 MCP 服务器，simulate 跑模拟器，scan 扫 BLE。"""

from __future__ import annotations

import argparse
import json


def main():
    parser = argparse.ArgumentParser(prog="iot-device-mcp", description="IoT 设备调试 MCP 服务器")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="启动 MCP 服务器（stdio，默认）")
    sim = sub.add_parser("simulate", help="启动 Modbus TCP 模拟器")
    sim.add_argument("--host", default="127.0.0.1")
    sim.add_argument("--port", type=int, default=1502)
    scan = sub.add_parser("scan", help="扫描 BLE 设备")
    scan.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()

    if args.command == "simulate":
        from .simulator import run_simulator
        run_simulator(args.host, args.port)
    elif args.command == "scan":
        from .ble import scan_ble
        print(json.dumps(scan_ble(args.timeout), ensure_ascii=False, indent=2))
    else:
        from .server import main as serve
        serve()


if __name__ == "__main__":
    main()
