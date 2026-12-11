"""ADB 设备管理：设备发现、无线连接与底层 shell 执行。

仅封装 ADB 官方调试协议能力，不包含任何针对第三方平台的行为。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import adbutils

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeviceInfo:
    """单台设备的静态信息快照。"""

    serial: str
    state: str            # device / offline / unauthorized
    model: str = ""
    version: str = ""

    @property
    def ready(self) -> bool:
        """是否处于可执行状态（已授权且在线）。"""
        return self.state == "device"


class AdbManager:
    """对 adb server 的轻量封装（默认 127.0.0.1:5037）。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 5037) -> None:
        self._client = adbutils.AdbClient(host=host, port=port)

    def list_devices(self) -> list[DeviceInfo]:
        """枚举当前连接的所有设备及其基础属性。"""
        devices: list[DeviceInfo] = []
        for dev in self._client.device_list():
            model, version = "", ""
            if dev.state == "device":
                try:
                    model = dev.shell("getprop ro.product.model").strip()
                    version = dev.shell("getprop ro.build.version.release").strip()
                except Exception:
                    logger.warning("读取设备属性失败: %s", dev.serial)
            devices.append(DeviceInfo(serial=dev.serial, state=dev.state,
                                      model=model, version=version))
        return devices

    def connect_wireless(self, address: str) -> str:
        """连接网络调试设备，address 形如 192.168.1.20:5555。"""
        return self._client.connect(address)

    def shell(self, serial: str, cmd: str, timeout: float = 10.0) -> str:
        """在指定设备上执行 shell 命令并返回输出。"""
        return self._client.device(serial).shell(cmd, timeout=timeout)
