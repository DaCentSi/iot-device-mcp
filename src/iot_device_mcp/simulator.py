"""Modbus TCP 模拟器：没有真设备时用来演示和跑测试。

预置了一组像温湿度变送器的数据：保持寄存器 0=温度*10，1=湿度*10，
2=设备状态，线圈 0=继电器。写进去的值能再读出来。
"""

from __future__ import annotations

import socket
import struct
import threading

SIZE = 1000  # 每类数据 1000 个点，够调试用


class DataStore:
    def __init__(self):
        self.coils = [False] * SIZE
        self.discrete = [False] * SIZE
        self.holding = [0] * SIZE
        self.input = [0] * SIZE
        # 预置演示数据
        self.holding[0] = 253   # 25.3 度
        self.holding[1] = 612   # 61.2 %RH
        self.holding[2] = 1     # 运行状态
        self.input[0] = 220     # 220V 供电
        self.coils[0] = True    # 继电器吸合
        self.discrete[0] = True  # 门磁闭合


def _exception(function: int, code: int) -> bytes:
    return bytes([function | 0x80, code])


def handle_pdu(store: DataStore, pdu: bytes) -> bytes:
    """处理一个请求 PDU，返回响应 PDU。纯函数，方便单测。"""
    function = pdu[0]
    if function in (1, 2, 3, 4):
        address, quantity = struct.unpack(">HH", pdu[1:5])
        if address + quantity > SIZE or quantity == 0:
            return _exception(function, 2)
        if function in (1, 2):
            source = store.coils if function == 1 else store.discrete
            packed = bytearray((quantity + 7) // 8)
            for i in range(quantity):
                if source[address + i]:
                    packed[i // 8] |= 1 << (i % 8)
            return bytes([function, len(packed)]) + bytes(packed)
        source = store.holding if function == 3 else store.input
        body = b"".join(struct.pack(">H", v) for v in source[address:address + quantity])
        return bytes([function, len(body)]) + body
    if function == 5:
        address, value = struct.unpack(">HH", pdu[1:5])
        if address >= SIZE:
            return _exception(function, 2)
        store.coils[address] = value == 0xFF00
        return pdu[:5]
    if function == 6:
        address, value = struct.unpack(">HH", pdu[1:5])
        if address >= SIZE:
            return _exception(function, 2)
        store.holding[address] = value
        return pdu[:5]
    if function == 15:
        address, quantity = struct.unpack(">HH", pdu[1:5])
        if address + quantity > SIZE:
            return _exception(function, 2)
        data = pdu[6:]
        for i in range(quantity):
            store.coils[address + i] = bool(data[i // 8] >> (i % 8) & 1)
        return pdu[:5]
    if function == 16:
        address, quantity = struct.unpack(">HH", pdu[1:5])
        if address + quantity > SIZE:
            return _exception(function, 2)
        for i in range(quantity):
            store.holding[address + i] = struct.unpack(">H", pdu[6 + i * 2:8 + i * 2])[0]
        return pdu[:5]
    return _exception(function, 1)


class Simulator:
    """线程版 TCP 服务器。start 后在后台跑，stop 关闭。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 1502):
        self.host, self.port = host, port
        self.store = DataStore()
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> "Simulator":
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((self.host, self.port))
        self.port = self._server.getsockname()[1]  # 传 0 时拿到系统分配的端口
        self._server.listen(5)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._server:
            self._server.close()
            self._server = None

    def _serve(self):
        while self._server:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return  # stop 时 accept 抛错，正常退出
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket):
        with conn:
            while True:
                header = self._recv(conn, 7)
                if not header:
                    return
                tid, _, length, unit_id = struct.unpack(">HHHB", header)
                pdu = self._recv(conn, length - 1)
                if not pdu:
                    return
                response = handle_pdu(self.store, pdu)
                conn.sendall(struct.pack(">HHHB", tid, 0, len(response) + 1, unit_id) + response)

    @staticmethod
    def _recv(conn: socket.socket, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                return b""
            data += chunk
        return data


def run_simulator(host: str = "127.0.0.1", port: int = 1502):
    sim = Simulator(host, port).start()
    print(f"Modbus TCP 模拟器已启动: {host}:{sim.port}（Ctrl+C 停止）")
    print("保持寄存器 0=253(温度25.3) 1=612(湿度61.2) 2=1(运行)，线圈 0=ON")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        sim.stop()
