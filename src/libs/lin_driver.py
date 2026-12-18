from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Union


LIN_MAX_PAYLOAD_SIZE = 8
LIN_MIN_IDENTIFIER = 0x00
LIN_MAX_IDENTIFIER = 0x3F

PayloadLike = Union[bytes, bytearray, list[int], tuple[int, ...]]


class LINDriverError(RuntimeError):
    """LIN 底层 driver 异常基类。"""


class LINDependencyError(LINDriverError):
    """LIN backend 所需 Python 包、Runtime 或硬件驱动不可用。"""


class LINConnectionError(LINDriverError):
    """LIN 物理接口打开、初始化或关闭失败。"""


class LINTimeoutError(LINDriverError):
    """LIN 发送或接收等待超时。"""


class LINNoResponseError(LINTimeoutError):
    """LIN Master 已发送 Header，但目标 Slave 无响应。"""


class LINBusError(LINDriverError):
    """LIN 总线、checksum、收发器或硬件错误。"""


class LINFrameValidationError(LINDriverError):
    """LIN ID、payload 或参数不合法。"""


@dataclass(frozen=True)
class LINFrame:
    """
    原始 LIN 数据帧。

    identifier:
        LIN Unprotected ID，范围 0x00~0x3F。

    payload:
        LIN 数据区，范围 0~8 bytes。

    timestamp:
        底层 backend 返回的时间戳；不同 backend 单位可能不同。

    echo:
        True 表示本机发送的回显帧，不应默认视为 DUT 响应。
    """

    identifier: int
    payload: bytes
    timestamp: Optional[float] = None
    echo: bool = False
    event_slot: bool = False
    event_id: Optional[int] = None


def normalize_identifier(identifier: int) -> int:
    """校验 LIN Unprotected ID。"""
    if isinstance(identifier, bool) or not isinstance(identifier, int):
        raise LINFrameValidationError(
            f"LIN identifier must be int in 0x00..0x3F, got {identifier!r}."
        )

    if not LIN_MIN_IDENTIFIER <= identifier <= LIN_MAX_IDENTIFIER:
        raise LINFrameValidationError(
            f"LIN identifier must be in 0x00..0x3F, got 0x{identifier:X}."
        )

    return identifier


def to_bytes(data: PayloadLike) -> bytes:
    """
    转换通用数据为 bytes。

    此函数不限制长度，供产品协议层处理长数据并自行分包。
    单帧发送必须使用 normalize_payload()。
    """
    if isinstance(data, bytes):
        return data

    if isinstance(data, bytearray):
        return bytes(data)

    if isinstance(data, (list, tuple)):
        if not all(
            isinstance(value, int)
            and not isinstance(value, bool)
            and 0 <= value <= 0xFF
            for value in data
        ):
            raise LINFrameValidationError(
                "LIN payload list/tuple must contain integers in 0x00..0xFF."
            )

        return bytes(data)

    raise LINFrameValidationError(
        "LIN payload must be bytes, bytearray, list[int], or tuple[int, ...]."
    )


def normalize_payload(data: PayloadLike) -> bytes:
    """
    转换并校验单个 LIN 帧的 payload。

    LIN 单帧数据区最多为 8 bytes。
    """
    payload = to_bytes(data)

    if len(payload) > LIN_MAX_PAYLOAD_SIZE:
        raise LINFrameValidationError(
            f"A LIN frame supports at most {LIN_MAX_PAYLOAD_SIZE} bytes; "
            f"got {len(payload)} bytes. "
            "Long data must be segmented in the product protocol layer."
        )

    return payload


class LINDriver(ABC):
    """
    LIN 底层物理通信抽象。

    只负责：
    - 打开和关闭物理接口；
    - 单帧发送；
    - 单帧接收；
    - 清理接收缓存；
    - 底层通信异常。

    不负责：
    - ConnectionRegistry；
    - connection 名称；
    - 平台日志；
    - 配置文件解析；
    - 产品命令；
    - 多帧组包；
    - LIN 诊断协议；
    - 产品数据解析。
    """

    backend_name = "base"
    supports_schedule = False
    supports_comm_state = False

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """底层接口是否已经打开。"""

    @abstractmethod
    def open(self) -> None:
        """打开底层接口。"""

    @abstractmethod
    def close(self) -> None:
        """关闭底层接口。"""

    @abstractmethod
    def send_frame(
        self,
        identifier: int,
        payload: PayloadLike,
        *,
        timeout: Optional[float] = None,
    ) -> None:
        """发送一条 LIN 单帧。"""

    @abstractmethod
    def recv_frame(
        self,
        *,
        timeout: Optional[float] = None,
    ) -> LINFrame:
        """
        接收下一条原始 LIN 帧。

        不在 driver 层按 ID 过滤；
        由 LINConnection 层统一处理 ID 过滤。
        """

    @abstractmethod
    def flush_rx(self) -> None:
        """清空底层接收缓存。"""


class PythonCanLINDriver(LINDriver):
    """
    可选的 python-can LIN backend。

    仅当第三方 LIN 适配器明确提供 python-can 兼容 backend 时使用。
    NI USB-8506 不使用本类，应使用 NIXnetLINDriver。

    python-can 在 open() 时延迟导入，避免无 LIN 的工站导入模块时失败。
    """

    backend_name = "python_can"
    supports_schedule = False
    supports_comm_state = False

    def __init__(
        self,
        *,
        channel,
        interface: str,
        bitrate: int = 19200,
        timeout: float = 1.0,
        receive_own_messages: bool = False,
        **backend_options,
    ):
        if channel is None or not str(channel).strip():
            raise LINFrameValidationError(
                "python-can LIN channel cannot be empty."
            )

        if not interface or not str(interface).strip():
            raise LINFrameValidationError(
                "python-can LIN interface cannot be empty."
            )

        try:
            timeout = float(timeout)
        except (TypeError, ValueError) as exc:
            raise LINFrameValidationError(
                f"LIN timeout must be numeric, got {timeout!r}."
            ) from exc

        if timeout <= 0:
            raise LINFrameValidationError(
                f"LIN timeout must be > 0, got {timeout!r}."
            )

        self.channel = channel
        self.interface = str(interface)
        self.bitrate = int(bitrate)
        self.timeout = timeout
        self.receive_own_messages = bool(receive_own_messages)
        self.backend_options = dict(backend_options)

        self._can = None
        self._bus = None
        self._lock = threading.RLock()

    @property
    def is_open(self) -> bool:
        return self._bus is not None

    def open(self) -> None:
        """延迟导入 python-can 并打开 Bus。"""
        with self._lock:
            if self._bus is not None:
                return

            try:
                import can
            except ImportError as exc:
                raise LINDependencyError(
                    "LIN backend 'python_can' requires python-can. "
                    "Install it with: python -m pip install python-can"
                ) from exc

            try:
                self._bus = can.Bus(
                    interface=self.interface,
                    channel=self.channel,
                    bitrate=self.bitrate,
                    receive_own_messages=self.receive_own_messages,
                    **self.backend_options,
                )
                self._can = can

            except Exception as exc:
                self._bus = None
                self._can = None

                raise LINConnectionError(
                    f"Unable to open python-can LIN interface={self.interface!r}, "
                    f"channel={self.channel!r}: {exc}"
                ) from exc

    def send_frame(
        self,
        identifier: int,
        payload: PayloadLike,
        *,
        timeout: Optional[float] = None,
    ) -> None:
        frame_id = normalize_identifier(identifier)
        data = normalize_payload(payload)
        operation_timeout = self._resolve_timeout(timeout)

        with self._lock:
            self.open()

            try:
                message = self._can.Message(
                    arbitration_id=frame_id,
                    data=data,
                    is_extended_id=False,
                    check=True,
                )
                self._bus.send(message, timeout=operation_timeout)

            except Exception as exc:
                raise LINDriverError(
                    f"python-can LIN TX failed: id=0x{frame_id:02X}, "
                    f"payload={data.hex(' ')}; {exc}"
                ) from exc

    def recv_frame(
        self,
        *,
        timeout: Optional[float] = None,
    ) -> LINFrame:
        operation_timeout = self._resolve_timeout(timeout)

        with self._lock:
            self.open()

            try:
                message = self._bus.recv(timeout=operation_timeout)
            except Exception as exc:
                raise LINDriverError(
                    f"python-can LIN RX failed on {self.channel!r}: {exc}"
                ) from exc

        if message is None:
            raise LINTimeoutError(
                f"Timed out waiting for LIN frame on channel {self.channel!r}."
            )

        return LINFrame(
            identifier=int(message.arbitration_id),
            payload=bytes(message.data),
            timestamp=getattr(message, "timestamp", None),
            echo=not bool(getattr(message, "is_rx", True)),
        )

    def flush_rx(self) -> None:
        """清空 python-can 接收队列。"""
        with self._lock:
            self.open()

            try:
                while self._bus.recv(timeout=0.0) is not None:
                    pass
            except Exception as exc:
                raise LINDriverError(
                    f"Failed to flush python-can LIN RX queue: {exc}"
                ) from exc

    def close(self) -> None:
        with self._lock:
            bus = self._bus
            self._bus = None
            self._can = None

            if bus is None:
                return

            try:
                bus.shutdown()
            except Exception as exc:
                raise LINConnectionError(
                    f"Failed to close python-can LIN channel {self.channel!r}: {exc}"
                ) from exc

    def _resolve_timeout(self, timeout: Optional[float]) -> float:
        value = self.timeout if timeout is None else timeout

        if isinstance(value, bool):
            raise LINFrameValidationError(
                f"LIN timeout must be numeric, got {value!r}."
            )

        try:
            value = float(value)
        except (TypeError, ValueError) as exc:
            raise LINFrameValidationError(
                f"LIN timeout must be numeric, got {value!r}."
            ) from exc

        if value <= 0:
            raise LINFrameValidationError(
                f"LIN timeout must be > 0, got {value!r}."
            )

        return value
