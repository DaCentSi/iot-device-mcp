"""BLE 扫描。bleak 是可选依赖，没装或没蓝牙硬件时返回明确提示，不抛栈。"""

from __future__ import annotations

import asyncio


async def _scan(timeout: float) -> list[dict]:
    from bleak import BleakScanner

    # return_adv=True 才能拿到信号强度和广播数据，调试时这两个最有用
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    devices = []
    for device, adv in found.values():
        devices.append({
            "name": device.name or adv.local_name or "",
            "address": device.address,
            "rssi": adv.rssi,
            "service_uuids": list(adv.service_uuids or []),
            "manufacturer_data": {
                str(k): v.hex() for k, v in (adv.manufacturer_data or {}).items()
            },
        })
    # 信号强的排前面，找自己设备时一眼能看到
    return sorted(devices, key=lambda d: d["rssi"], reverse=True)


def scan_ble(timeout: float = 5.0) -> dict:
    try:
        import bleak  # noqa: F401
    except ImportError:
        return {"ok": False, "error": "未安装 bleak，请执行: uv sync --extra ble（或 pip install bleak）"}
    try:
        devices = asyncio.run(_scan(timeout))
    except Exception as exc:  # 无蓝牙硬件、权限不足都走这里
        return {"ok": False, "error": f"BLE 扫描失败: {exc}"}
    return {"ok": True, "count": len(devices), "devices": devices}
