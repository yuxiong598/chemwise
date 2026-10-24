"""一个后端进程持有一台天平；一次连接复用，读数不反复开关 COM 口。"""
import os
import threading
import time
from collections import deque
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException

from app.services.balance_protocol import parse_weight


def list_ports():
    try:
        from serial.tools import list_ports as serial_ports
        return [{"port": port.device, "description": port.description} for port in serial_ports.comports()]
    except ImportError:
        raise HTTPException(503, "请先安装后端依赖 pyserial==3.5") from None


def open_port(config):
    import serial
    serial_class = serial.Serial
    if os.name == "nt" and config.windows_compat:
        from app.services.serial_windows import CompatibleSerial
        serial_class = CompatibleSerial
    port = serial_class(port=None, baudrate=config.baudrate, bytesize=8, parity="N", stopbits=1,
                        timeout=0.1, write_timeout=0.5, xonxoff=False, rtscts=False, dsrdtr=False)
    # 设置后才打开，避免每次读取触发重新配置及 DTR/RTS 切换。
    port.dtr = False
    port.rts = False
    port.port = config.port
    try:
        port.open()
        port.reset_input_buffer()
        return port
    except Exception:
        port.close()
        raise


class BalanceService:
    def __init__(self, opener=open_port, ports=list_ports, clock=time.monotonic):
        self.opener, self.ports, self.clock = opener, ports, clock
        self.control = threading.Lock()
        self.lock = threading.Lock()
        self.state = None

    def connect(self, config, owner_id):
        with self.control:
            with self.lock:
                previous = self.state
                if previous and previous["connected"] and previous["owner"] != owner_id and self.clock() - previous["heartbeat"] < 15:
                    raise HTTPException(409, "天平正被其他操作占用，请稍后再连接")
            if previous:
                self._close(previous)
            if config.port not in [port["port"] for port in self.ports()]:
                raise HTTPException(400, "未找到所选串口，请刷新列表并检查 USB 连接")
            try:
                port = self.opener(config)
            except Exception as exc:
                text = str(exc)
                if "Cannot configure port" in text or "兼容修复" in text:
                    detail = "串口配置失败。请启用 Windows 兼容修复，并核对参数；仍失败时重新插拔设备。"
                else:
                    detail = "无法打开串口，请检查设备连接，并关闭占用串口的旧脚本或串口助手。"
                raise HTTPException(400, detail) from None
            state = {"id": str(uuid4()), "owner": owner_id, "config": config, "port": port,
                     "stop": threading.Event(), "connected": True, "heartbeat": self.clock(),
                     "sequence": 0, "received": None, "weight_g": None, "stable": False, "kind": "unknown",
                     "raw_line": "", "error": "等待天平返回数据", "samples": deque(maxlen=3),
                     "compatibility_used": bool(getattr(port, "compatibility_used", False))}
            with self.lock:
                self.state = state
            state["thread"] = threading.Thread(target=self._read_loop, args=(state,), daemon=True, name="balance-reader")
            state["thread"].start()
            return self.read(state["id"], owner_id)

    def _close(self, state):
        state["stop"].set()
        with self.lock:
            state["connected"] = False
        try:
            if hasattr(state["port"], "cancel_read"):
                state["port"].cancel_read()
        except Exception:
            pass
        thread = state.get("thread")
        if thread and thread is not threading.current_thread():
            thread.join(timeout=0.8)
        try:
            state["port"].close()
        except Exception:
            pass

    def disconnect(self, connection_id, owner_id):
        with self.control:
            with self.lock:
                state = self.state
                if not state or state["id"] != str(connection_id):
                    return  # 旧页面迟到的释放请求不得关闭新的连接。
                if state["owner"] != owner_id:
                    raise HTTPException(403, "不能断开其他操作的天平连接")
            self._close(state)

    def stop(self):
        with self.control:
            if self.state:
                self._close(self.state)

    def read(self, connection_id, owner_id):
        with self.lock:
            state = self.state
            if not state or state["id"] != str(connection_id) or state["owner"] != owner_id:
                raise HTTPException(409, "天平会话已失效，请重新连接")
            state["heartbeat"] = self.clock()
            age = self.clock() - state["received"] if state["received"] is not None else None
            fresh = age is not None and age <= 2
            usable = state["connected"] and fresh and state["stable"] and not state["error"] and state["weight_g"] is not None and state["weight_g"] >= 0
            return {"connection_id": state["id"], "connected": state["connected"], "sequence": state["sequence"],
                    "weight_g": float(state["weight_g"]) if state["weight_g"] is not None else None,
                    "stable": state["stable"], "fresh": fresh, "usable": usable, "kind": state["kind"],
                    "raw_line": state["raw_line"], "error": state["error"], "age_seconds": age,
                    "compatibility_used": state["compatibility_used"]}

    def _frame(self, state, data):
        text = data.decode("ascii", errors="replace").strip()
        if not text:
            return
        try:
            packet = parse_weight(text, state["config"].protocol, state["config"].default_unit)
            if packet is None:
                return
            with self.lock:
                state["samples"].append(packet.weight_g)
                stable = packet.stable if packet.stable is not None else len(state["samples"]) == 3 and max(state["samples"]) - min(state["samples"]) <= Decimal("0.02")
                if packet.stable is False:
                    state["samples"].clear()
                error = ""
                if packet.weight_g < 0:
                    error = "天平读数为负，请检查归零与秤台"
                elif packet.kind == "net" and not state["config"].allow_net_as_gross:
                    error = "天平输出净重 NT，请切换毛重，或明确确认天平未去皮"
                state.update(weight_g=packet.weight_g, stable=stable, kind=packet.kind, error=error,
                             raw_line=text[:200], received=self.clock(), sequence=state["sequence"] + 1)
        except ValueError as exc:
            with self.lock:
                state.update(error=str(exc), stable=False, raw_line=text[:200], weight_g=None)
                state["samples"].clear()

    def _read_loop(self, state):
        buffer, last_byte, next_command = bytearray(), self.clock(), self.clock()
        port, config = state["port"], state["config"]
        try:
            # 首次打开只等待一次；后续 R 命令和读数均复用该句柄。
            state["stop"].wait(0.3)
            while not state["stop"].is_set():
                if self.clock() - state["heartbeat"] > 15:
                    raise ValueError("称重页面已离开或连接超时，请重新连接")
                if config.mode == "command" and self.clock() >= next_command:
                    port.write(b"R" + {"crlf": b"\r\n", "cr": b"\r", "none": b""}[config.command_ending])
                    next_command = self.clock() + 0.7
                data = port.read(min(max(getattr(port, "in_waiting", 0), 1), 1024))
                if data:
                    buffer.extend(data); last_byte = self.clock()
                    if len(buffer) > 4096:
                        buffer.clear()
                        with self.lock:
                            state.update(error="报文过长或没有分隔符，请使用带回车的协议", stable=False, weight_g=None)
                    while b"\r" in buffer or b"\n" in buffer:
                        indexes = [i for i in (buffer.find(b"\r"), buffer.find(b"\n")) if i >= 0]
                        index = min(indexes)
                        frame = bytes(buffer[:index]); del buffer[:index + 1]
                        self._frame(state, frame)
                    if config.protocol == "a7_reverse":
                        while buffer.count(b"=") >= 2:
                            index = buffer.find(b"=", 1)
                            self._frame(state, bytes(buffer[:index])); del buffer[:index]
                elif buffer and self.clock() - last_byte >= 0.15:
                    self._frame(state, bytes(buffer)); buffer.clear()
        except Exception as exc:
            with self.lock:
                state.update(error=str(exc) if type(exc) is ValueError else "天平已断开或串口读取失败，请重新连接", stable=False)
        finally:
            with self.lock:
                state["connected"] = False
            try:
                port.close()
            except Exception:
                pass


balance_service = BalanceService()
