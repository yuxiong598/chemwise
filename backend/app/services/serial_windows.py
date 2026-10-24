"""项目内 Windows 兼容补丁，不修改 site-packages 或系统驱动。

参考用户提供的文章：https://blog.csdn.net/qq_49785839/article/details/137454845
原方案跳过 SetCommState 失败异常；这里仅在 GetCommState 确认参数已生效时跳过。
"""
import ctypes
from serial import SerialException, win32
from serial.serialwin32 import Serial


class CompatibleSerial(Serial):
    compatibility_used = False

    def _reconfigure_port(self):
        try:
            return super()._reconfigure_port()
        except SerialException as exc:
            if "Cannot configure port" not in str(exc):
                raise
            state = win32.DCB()
            state.DCBlength = ctypes.sizeof(state)
            if not win32.GetCommState(self._port_handle, ctypes.byref(state)):
                raise SerialException("Windows 兼容修复未能读取串口参数，请重新插拔设备") from exc
            parity = {"N": win32.NOPARITY, "E": win32.EVENPARITY, "O": win32.ODDPARITY}
            stopbits = {1: win32.ONESTOPBIT, 2: win32.TWOSTOPBITS}
            actual = (state.BaudRate, state.ByteSize, state.Parity, state.StopBits)
            expected = (self.baudrate, self.bytesize, parity[self.parity], stopbits[self.stopbits])
            if actual != expected:
                raise SerialException("Windows 驱动未正确应用串口参数，兼容修复已停止，请重新插拔后重试") from exc
            self.compatibility_used = True
