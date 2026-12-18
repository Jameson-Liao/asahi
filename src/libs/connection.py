import time
import threading
from datetime import datetime


from .uart_driver import UART, UARTCommunicationError, UARTTimeoutError
from .usb_driver import HIDCommandModule
from .telnet_driver import TelnetDriver

from typing import Iterable, Optional, Sequence, Union
from src.libs.equipments.ni_xnet import (
    LINError,
    LINFrame,
    LINProtocolError,
    LINTimeoutError,
    NIXnetLINDriver,
)
from src.libs.lin_driver import PythonCanLINDriver


class ConnectionRegistry:
    """
    全局连接注册表，方便 GUI 或其他模块随时获取和管理所有连接实例。
    """

    _lock = threading.Lock()
    _instances = {}

    @classmethod
    def register(cls, name, conn):
        with cls._lock:
            cls._instances[name] = conn

    @classmethod
    def get(cls, name):
        with cls._lock:
            return cls._instances.get(name)

    @classmethod
    def all(cls):
        with cls._lock:
            return dict(cls._instances)

    @classmethod
    def remove(cls, name):
        with cls._lock:
            if name in cls._instances:
                del cls._instances[name]


class BaseConnection:
    """
    connection for import
    """

    def send(self, data):
        raise NotImplementedError

    def recv(self, *args, **kwargs):
        raise NotImplementedError

    def send_receive(self, data, *args, **kwargs):
        raise NotImplementedError

    def close(self):
        raise NotImplementedError

    def get_output_log(self):
        raise NotImplementedError

    def info(self):
        raise NotImplementedError


class UARTConnection(BaseConnection):
    def __init__(self, name, port, cfg=None, baudrate=38400, parity="N", timeout=2.0):
        self.name = name
        self.cfg = cfg
        self.port = port
        self.baudrate = baudrate
        self.parity = parity
        self.timeout = timeout
        self.uart = UART(port, baudrate, parity, timeout)
        self._output_log = []
        ConnectionRegistry.register(name, self)

    def _log(self, msg):
        self._output_log.append(f"[{datetime.now()}] {msg}")

    def is_connected(self):
        """ """
        try:
            return self.uart.probe()
        except Exception:
            return False

    def ensure_connected(self, reconnect_delay=1.5, retries=3):
        """ """
        try:
            ok = self.uart.ensure_connected(
                reconnect=True,
                delay=reconnect_delay,
                retries=retries,
            )
            if ok:
                self._log(f"ensure_connected success: port={self.port}")
            else:
                self._log(f"ensure_connected failed: port={self.port}")
            return ok
        except Exception as e:
            self._log(f"ensure_connected exception: {e}")
            return False

    def connect(self):
        try:
            self.uart.connect()
            self._log(f"connected: port={self.port}")
            return True
        except Exception as e:
            self._log(f"connect failed: {e}")
            return False

    def send(self, data):
        self._log(f"->TX: {data}")
        try:
            return self.uart.send(data)
        except Exception as e:
            self._log(f"send failed: {e}")
            raise

    def recv(self, size=1024, timeout=None):
        try:
            res = self.uart.receive(timeout)
            self._log(f"<-RX: {res}")
            return res
        except Exception as e:
            self._log(f"recv: {e}")
            raise

    def send_receive(self, data, timeout=0.5):
        self._log(f"->TX: {data}")
        res = None
        for _ in range(3):
            try:
                res = self.uart.send_receive(data, timeout=timeout)
                self._log(f"<-RX: {res}")
                if res:
                    break
                time.sleep(0.15)
            except Exception as e:
                self._log(f"send_receive failed: {e}")
                time.sleep(0.15)
        return res

    def close(self):
        try:
            self.uart.close()
        finally:
            ConnectionRegistry.remove(self.name)

    def get_output_log(self):
        return "\n".join(self._output_log)

    def info(self):
        return {
            "name": self.name,
            "type": "UART",
            "port": self.port,
            "baudrate": self.baudrate,
            "timeout": self.timeout,
            "send": "send(data: bytes|list|str)",
            "recv": "recv(timeout=None) -> bytes",
            "cfg": self.cfg
        }


class TelnetConnection(BaseConnection):
    def __init__(self, name, host, port=23, cfg=None, timeout=5.0, newline="\r\n"):
        self.name = name
        self.cfg = cfg
        self._output_log = []
        self.tn = TelnetDriver(host, port, timeout, newline.encode("utf-8"))
        ConnectionRegistry.register(name, self)

    def ensure_connected(self):
        if not self.tn.is_connected():
            try:
                self.tn.connect()
            except Exception as e:
                self._output_log.append(f"Connect failed: {e}")
                return False
        return True

    def send(self, data):
        self._output_log.append(f"[{datetime.now()}]->TX: {data}")
        return self.tn.send(data)

    def recv(self, size=1024, timeout=None):
        return self.tn.receive(timeout=timeout or 0.2)

    def send_receive(self, data, timeout=0.8):
        self._output_log.append(f"[{datetime.now()}]->TX: {data}")
        res = self.tn.send_receive(data, timeout=timeout)
        self._output_log.append(f"[{datetime.now()}]<-RX: {res!r}")
        return res

    def close(self):
        self.tn.close()
        ConnectionRegistry.remove(self.name)

    def get_output_log(self):
        return "\n".join(self._output_log)

    def info(self):
        return {
            "name": self.name,
            "type": "TELNET",
            "host": self.tn.host,
            "port": self.tn.port,
            "timeout": self.tn.timeout,
            "send": "send(data: bytes|str)",
            "recv": "recv(timeout=None) -> bytes",
            "cfg": self.cfg
        }


class USBHIDConnection(BaseConnection):
    def __init__(self, name, vid, pid, path, cfg=None, timeout=1.0, idle_time=0.1):
        self.name = name
        self.cfg = cfg
        self._output_log = []
        self.hid = HIDCommandModule(vid, pid, path, timeout, idle_time)
        ConnectionRegistry.register(name, self)

    def _log(self, msg):
        self._output_log.append(f"[{datetime.now()}] {msg}")

    def ensure_connected(self):
        # if not self.hid.is_connected():
        try:
            self.hid.reconnect()
        except Exception as e:
            self._output_log.append(f"Connect failed: {e}")
            return False
        return True

    def send(self, data):
        self._output_log.append(f"[{datetime.now()}]->TX: {data}")
        return self.hid.send_and_receive(data)

    def recv(self, *args, **kwargs):
        return None

    def connect(self):
        try:
            self.hid.connect()
            self._log(f"connected:")
            return True
        except Exception as e:
            self._log(f"connect failed: {e}")
            return False

    def send_receive(self, data, timeout=0.5, idle_factor=1):
        self._output_log.append(f"[{datetime.now()}]->TX: {data}")
        res = None
        for _ in range(3):
            res = self.hid.send_and_receive(data, idle_factor)
            if res:
                break
            time.sleep(0.15)

        if isinstance(res, Sequence) and not isinstance(res, (bytes, bytearray, list)):
            res = list(res)

        self._output_log.append(f"[{datetime.now()}]<-RX: {res}")
        return res

    def close(self):
        self.hid.disconnect()
        ConnectionRegistry.remove(self.name)

    def get_output_log(self):
        return "\n".join(self._output_log)

    def info(self):
        return {
            "name": self.name,
            "type": "USBHID",
            "vid": self.hid.vendor_id,
            "pid": self.hid.product_id,
            "timeout": self.hid.timeout,
            "send": "send(data: list[int]) -> response",
            "recv": "None",
            "cfg": self.cfg
        }


class LINConnection(BaseConnection):
    """Parameter-oriented connection translated from the supplied LabVIEW VIs."""

    READ_SID = 0x22
    WRITE_SID = 0x2E
    READ_RSID = 0x62
    WRITE_RSID = 0x6E
    NEGATIVE_RSID = 0x7F

    def __init__(
        self,
        name: str,
        driver: NIXnetLINDriver,
        *,
        nad: int = 0x01,
        padding: int = 0xFF,
        precomm_delay: float = 0.05,
        max_retries: int = 5,
        cfg=None,
    ):
        self.name = str(name)
        self.cfg = cfg
        self.driver = driver
        self.nad = self._u8("nad", nad)
        self.padding = self._u8("padding", padding)
        self.precomm_delay = float(precomm_delay)
        self.max_retries = int(max_retries)
        if self.max_retries < 1:
            raise ValueError("max_retries must be at least 1")
        self._log_lines = []
        self._lock = threading.RLock()
        ConnectionRegistry.register(self.name, self)

    @property
    def is_connected(self) -> bool:
        return self.driver.is_open

    def connect(self) -> bool:
        try:
            self.driver.open()
            self._log("connected")
            return True
        except Exception as exc:
            self._log(f"connect failed: {exc}")
            return False

    def ensure_connected(self) -> bool:
        if self.driver.is_open:
            return True
        return self.connect()

    def info(self):
        return {
            "name": self.name,
            "type": "LIN",
            "driver": "ni_xnet",
            "interface": self.driver.interface,
            "bitrate": self.driver.bitrate,
            "nad": self.nad,
            "request_id": 0x3C,
            "response_id": 0x3D,
            "request_pid": 0x7C,
            "response_pid": 0x7D,
            "cfg": self.cfg,
        }

    def send(self, data, parameter_id=None, timeout=None):
        if parameter_id is None:
            raise ValueError("LIN send requires parameter_id")
        return self.write_parameter(parameter_id, data, timeout=timeout)

    def recv(self, parameter_id=None, timeout=None, data_length=2):
        if parameter_id is None:
            raise ValueError("LIN recv requires parameter_id")
        return self.read_parameter(
            parameter_id, data_length=data_length, timeout=timeout
        )

    def send_receive(self, data, parameter_id=None, timeout=None):
        if parameter_id is None:
            raise ValueError("LIN send_receive requires parameter_id")
        self.write_parameter(parameter_id, data, timeout=timeout)
        return True

    def close(self) -> None:
        try:
            self.driver.close()
            self._log("closed")
        finally:
            ConnectionRegistry.remove(self.name)

    def read_parameter(
        self,
        parameter_id: int,
        *,
        data_length: int = 2,
        timeout: Optional[float] = None,
    ) -> bytes:
        """Equivalent to Diag Read SF_MF.vi for a single-frame response."""
        parameter_id = self._u16("parameter_id", parameter_id)
        if not 1 <= int(data_length) <= 3:
            raise ValueError("single-frame read data_length must be 1..3")
        request = self.create_read_payload(self.nad, parameter_id)
        response = self._transact_with_retry(
            request, write_operation=False, timeout=timeout
        )
        value = self._parse_read_response(
            response.payload,
            parameter_id=parameter_id,
            data_length=int(data_length),
        )
        self._log(
            f"read parameter={parameter_id} data={value.hex(' ')}"
        )
        return value

    def read_uint16(self, parameter_id: int, *, timeout=None) -> int:
        return int.from_bytes(
            self.read_parameter(parameter_id, data_length=2, timeout=timeout),
            byteorder="big",
            signed=False,
        )

    def write_parameter(
        self,
        parameter_id: int,
        value: Union[Sequence[int], bytes, bytearray],
        *,
        timeout: Optional[float] = None,
    ) -> bool:
        """Equivalent to Diag Write SF.vi. Value length is limited to 3 bytes."""
        parameter_id = self._u16("parameter_id", parameter_id)
        request = self.create_single_frame_write_payload(
            self.nad, parameter_id, value, padding=self.padding
        )
        response = self._transact_with_retry(
            request, write_operation=True, timeout=timeout
        )
        self._validate_write_response(response.payload, parameter_id)
        self._log(f"write parameter={parameter_id} data={bytes(value).hex(' ')}")
        return True

    def write_uint16(self, parameter_id: int, value: int, *, timeout=None) -> bool:
        value = self._u16("value", value)
        return self.write_parameter(
            parameter_id,
            value.to_bytes(2, byteorder="big", signed=False),
            timeout=timeout,
        )

    def read_many_uint16(self, parameters: Iterable[int], *, timeout=None):
        return {
            int(parameter): self.read_uint16(parameter, timeout=timeout)
            for parameter in parameters
        }

    def read_uint32(self, low_parameter: int, high_parameter: int, *, timeout=None):
        low = self.read_uint16(low_parameter, timeout=timeout)
        high = self.read_uint16(high_parameter, timeout=timeout)
        return ((high & 0xFFFF) << 16) | (low & 0xFFFF)

    def start_test(self, test_number: int, *, timeout=None) -> bool:
        return self.write_uint16(3000, test_number, timeout=timeout)

    def wait_test_complete(
        self,
        *,
        timeout: float = 10.0,
        poll_interval: float = 0.1,
    ) -> int:
        deadline = time.monotonic() + float(timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LINTimeoutError("Timed out waiting for TEST_STATE 3001")
            state = self.read_uint16(
                3001,
                timeout=min(remaining, self.driver.timeout),
            )
            if (state & 0x0001) == 0:
                return state
            time.sleep(min(float(poll_interval), remaining))

    def run_test(self, test_number: int, result_parameters, *, timeout=10.0):
        self.start_test(test_number, timeout=min(timeout, self.driver.timeout))
        self.wait_test_complete(timeout=timeout)
        return self.read_many_uint16(result_parameters, timeout=self.driver.timeout)

    def _transact_with_retry(self, request, *, write_operation, timeout):
        last_error = None
        for attempt in range(1, self.max_retries + 1):
            try:
                self._log(
                    f"TX attempt={attempt} id=0x3C data={bytes(request).hex(' ')}"
                )
                frame = self.driver.transaction(
                    request,
                    write_operation=write_operation,
                    precomm_delay=self.precomm_delay,
                    timeout=timeout,
                )
                self._log(
                    f"RX id=0x{frame.identifier:02X} data={frame.payload.hex(' ')}"
                )
                return frame
            except (LINError, TimeoutError) as exc:
                last_error = exc
                self._log(f"attempt={attempt} failed: {exc}")
        raise LINError(
            f"LIN transaction failed after {self.max_retries} attempts: {last_error}"
        ) from last_error

    @classmethod
    def create_read_payload(cls, nad: int, parameter_id: int) -> bytes:
        """VI layout: NAD, 0x03, 0x22, parameter MSB, parameter LSB, FF..."""
        nad = cls._u8("nad", nad)
        parameter_id = cls._u16("parameter_id", parameter_id)
        return bytes([
            nad,
            0x03,
            cls.READ_SID,
            (parameter_id >> 8) & 0xFF,
            parameter_id & 0xFF,
            0xFF,
            0xFF,
            0xFF,
        ])

    @classmethod
    def create_single_frame_write_payload(
        cls,
        nad: int,
        parameter_id: int,
        value: Union[Sequence[int], bytes, bytearray],
        *,
        padding: int = 0xFF,
    ) -> bytes:
        """VI layout: NAD, len(value)+3, 0x2E, DID MSB/LSB, value, padding."""
        nad = cls._u8("nad", nad)
        parameter_id = cls._u16("parameter_id", parameter_id)
        padding = cls._u8("padding", padding)
        value = bytes(value)
        if not 1 <= len(value) <= 3:
            raise ValueError("Diag Write SF.vi supports 1..3 value bytes")
        raw = bytes([
            nad,
            len(value) + 3,
            cls.WRITE_SID,
            (parameter_id >> 8) & 0xFF,
            parameter_id & 0xFF,
        ]) + value
        return raw + bytes([padding]) * (8 - len(raw))

    def _parse_read_response(self, payload, *, parameter_id, data_length):
        payload = bytes(payload)
        self._validate_common_response(payload)
        expected_pci = data_length + 3
        if payload[1] != expected_pci:
            raise LINProtocolError(
                f"Unexpected PCI length {payload[1]}, expected {expected_pci}"
            )
        if payload[2] != self.READ_RSID:
            self._raise_negative_or_unexpected(payload, self.READ_RSID)
        actual_id = int.from_bytes(payload[3:5], "big")
        if actual_id != parameter_id:
            raise LINProtocolError(
                f"Parameter mismatch: requested {parameter_id}, received {actual_id}"
            )
        return payload[5:5 + data_length]

    def _validate_write_response(self, payload, parameter_id):
        payload = bytes(payload)
        self._validate_common_response(payload)
        if payload[2] != self.WRITE_RSID:
            self._raise_negative_or_unexpected(payload, self.WRITE_RSID)
        if payload[1] != 3:
            raise LINProtocolError(
                f"Unexpected write-response PCI length {payload[1]}, expected 3"
            )
        if payload[1] >= 3:
            actual_id = int.from_bytes(payload[3:5], "big")
            if actual_id != parameter_id:
                raise LINProtocolError(
                    f"Write response parameter mismatch: {actual_id} != {parameter_id}"
                )

    def _validate_common_response(self, payload):
        if len(payload) != 8:
            raise LINProtocolError(f"Expected 8 response bytes, got {len(payload)}")
        if payload[0] != self.nad:
            raise LINProtocolError(
                f"Unexpected NAD 0x{payload[0]:02X}, expected 0x{self.nad:02X}"
            )
        if payload[1] & 0xF0:
            raise LINProtocolError(
                f"Expected single frame, PCI=0x{payload[1]:02X}"
            )

    def _raise_negative_or_unexpected(self, payload, expected_rsid):
        if payload[2] == self.NEGATIVE_RSID:
            raise LINProtocolError(
                f"UDS negative response: SID=0x{payload[3]:02X}, NRC=0x{payload[4]:02X}"
            )
        raise LINProtocolError(
            f"Unexpected RSID 0x{payload[2]:02X}, expected 0x{expected_rsid:02X}"
        )

    def _log(self, message):
        self._log_lines.append(f"[{datetime.now().isoformat(timespec='milliseconds')}] {message}")

    def get_output_log(self):
        return "\n".join(self._log_lines)

    @staticmethod
    def _u8(name, value):
        value = int(value)
        if not 0 <= value <= 0xFF:
            raise ValueError(f"{name} must be 0..255")
        return value

    @staticmethod
    def _u16(name, value):
        value = int(value)
        if not 0 <= value <= 0xFFFF:
            raise ValueError(f"{name} must be 0..65535")
        return value


def parse_hex_or_int(val):
    """
    支持十进制整数和 0x 开头的十六进制字符串。

    原 UART/HID 的 VID/PID 使用方式保持兼容。
    """
    if isinstance(val, bool):
        raise ValueError(f"Boolean is not a valid numeric value: {val!r}")

    if isinstance(val, int):
        return val

    if isinstance(val, str):
        text = val.strip()

        if not text:
            raise ValueError("Numeric value cannot be empty.")

        if text.lower().startswith("0x"):
            return int(text, 16)

        return int(text, 10)

    raise ValueError(f"Unknown numeric format: {val!r}")


def create_connection(cfg, name=None):
    typ = str(cfg.get("type", "")).strip().lower()

    if name is None:
        if typ in ("serial", "uart"):
            name = cfg.get("port")

        elif typ in ("usb", "hid"):
            name = f"usb_{cfg.get('vid')}_{cfg.get('pid')}"

        elif typ in ("telnet",):
            name = f"telnet_{cfg.get('host') or cfg.get('ip')}_{cfg.get('port', 23)}"

        elif typ in ("lin", "linbus", "lincom"):
            backend = str(cfg.get("driver", "ni_xnet")).strip().lower()

            if backend in ("ni_xnet", "ni-xnet", "nixnet"):
                interface = cfg.get("interface")
                if not interface:
                    raise ValueError(
                        "NI-XNET LIN requires 'interface', for example 'LIN1'."
                    )
                name = f"lin_{interface}"

            elif backend in ("python_can", "python-can"):
                channel = cfg.get("channel")
                if channel is None or not str(channel).strip():
                    raise ValueError(
                        "python-can LIN requires non-empty 'channel'."
                    )
                name = f"lin_{channel}"

            else:
                raise ValueError(
                    f"Unsupported LIN driver {backend!r}. "
                    "Supported drivers: ni_xnet, python_can."
                )

        else:
            raise ValueError("Unknown connection type and no name provided")

    existing = ConnectionRegistry.get(name)
    if existing:
        return existing

    if typ in ("serial", "uart"):
        return UARTConnection(
            name=name,
            port=cfg.get("port"),
            cfg=cfg,
            baudrate=cfg.get("baudrate", 38400),
            parity=cfg.get("parity", "N"),
            timeout=cfg.get("timeout", 2.0),
        )

    elif typ in ("usb", "hid"):
        vid = parse_hex_or_int(cfg["vid"])
        pid = parse_hex_or_int(cfg["pid"])
        path = cfg.get("path")

        return USBHIDConnection(
            name=name,
            vid=vid,
            pid=pid,
            path=path,
            cfg=cfg,
            timeout=cfg.get("timeout", 1.0),
            idle_time=cfg.get("idle_time", 0.1),
        )

    elif typ in ("telnet",):
        host = cfg.get("host") or cfg.get("ip")

        return TelnetConnection(
            name=name,
            host=host,
            port=cfg.get("port", 23),
            cfg=cfg,
            timeout=cfg.get("timeout", 5.0),
            newline=cfg.get("newline", "\r\n"),
        )

    elif typ in ("lin", "linbus", "lincom"):
        backend = str(cfg.get("driver", "ni_xnet")).strip().lower()
        default_tx_id = cfg.get("tx_id", cfg.get("default_tx_id"))
        default_rx_id = cfg.get("rx_id", cfg.get("default_rx_id"))
        # NI USB-8506 runtime-created database and one-shot schedules.
        if backend in ("ni_xnet", "ni-xnet", "nixnet"):
            protocol = dict(cfg.get("protocol", {}))
            driver = NIXnetLINDriver(
                interface=cfg.get("interface", "LIN1"),
                bitrate=cfg.get("bitrate", 19200),
                termination=cfg.get("termination", False),
                timeout=cfg.get("timeout", 1.0),
                queue_size=cfg.get("queue_size", 8192),
                require_bus_power=cfg.get("require_bus_power", True),
            )
            return LINConnection(
                name=name,
                driver=driver,
                nad=protocol.get("nad", 0x01),
                padding=protocol.get("padding", 0xFF),
                precomm_delay=cfg.get("precomm_delay", 0.05),
                max_retries=cfg.get("max_retries", 5),
                cfg=cfg,
            )
        else:
            raise ValueError(
                f"Unsupported LIN driver {backend!r}. "
                "Supported drivers: ni_xnet, python_can."
            )
    else:
        raise ValueError(f"Unknown connection type: {typ}")


def get_connection(name):
    return ConnectionRegistry.get(name)


def all_connections():
    return ConnectionRegistry.all()
