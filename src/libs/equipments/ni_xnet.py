from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Union


class LINError(RuntimeError):
    pass


class LINDependencyError(LINError):
    pass


class LINConnectionError(LINError):
    pass


class LINTimeoutError(LINError):
    pass


class LINNoResponseError(LINError):
    pass


class LINProtocolError(LINError):
    pass


@dataclass(frozen=True)
class LINFrame:
    identifier: int
    payload: bytes
    timestamp: object = None
    echo: bool = False


def _lin_id(value: int) -> int:
    value = int(value)
    if not 0 <= value <= 0x3F:
        raise ValueError(f"LIN ID must be 0x00..0x3F, got {value!r}")
    return value


def _payload(value: Union[Sequence[int], bytes, bytearray],) -> bytes:
    data = bytes(value)
    if len(data) > 8:
        raise ValueError("LIN payload cannot exceed 8 bytes")
    return data


class NIXnetLINDriver:
    """NI USB-8506 NI-XNET transport matching the supplied LabVIEW VIs.

    The driver creates an in-memory NI-XNET LIN database. No external LDF,
    FIBEX, XML alias, or database file is required at deployment time.

    Runtime schedules:
      0: EmptySchedule
      1: RX_SingleFrame, 0x3C then 0x3D at 50 ms each
      2: TX_SingleFrame, 0x3C then 0x3D at 30 ms each
    """

    REQUEST_ID = 0x3C
    RESPONSE_ID = 0x3D
    EMPTY_SCHEDULE = 0
    RX_SINGLE_SCHEDULE = 1
    TX_SINGLE_SCHEDULE = 2

    def __init__(
        self,
        interface: str = "LIN1",
        bitrate: int = 19200,
        *,
        termination: bool = False,
        timeout: float = 1.0,
        queue_size: int = 8192,
        require_bus_power: bool = True,
    ):
        if not interface or not str(interface).strip():
            raise ValueError("interface is required, for example LIN1")
        self.interface = str(interface).strip()
        self.bitrate = int(bitrate)
        if not 2400 <= self.bitrate <= 20000:
            raise ValueError("bitrate must be 2400..20000")
        self.termination = bool(termination)
        self.timeout = float(timeout)
        if self.timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        self.queue_size = int(queue_size)
        self.require_bus_power = bool(require_bus_power)

        self.database_name = ":memory:"
        self.cluster_name = "PY_FLEX_LIN"
        self._nixnet = self._constants = self._types = self._database = None
        self._db = self._rx = self._tx = None
        self._lock = threading.RLock()

    @property
    def is_open(self) -> bool:
        return self._rx is not None and self._tx is not None

    def open(self) -> None:
        with self._lock:
            if self.is_open:
                return
            self._load_api()
            db = rx = tx = None
            try:
                db = self._create_runtime_database()
                rx = self._nixnet.FrameInQueuedSession(
                    self.interface,
                    self.database_name,
                    self.cluster_name,
                    "TEmaster_Read",
                )
                tx = self._nixnet.FrameOutQueuedSession(
                    self.interface,
                    self.database_name,
                    self.cluster_name,
                    "TEmaster_Write",
                )
                self._configure_session(rx, is_input=True)
                self._configure_session(tx, is_input=False)
                rx.start()
                tx.start()
                self._db, self._rx, self._tx = db, rx, tx
                self.change_schedule(self.EMPTY_SCHEDULE)
                self._check_power()
            except Exception as exc:
                self._safe_close(tx)
                self._safe_close(rx)
                self._safe_close_db(db)
                self._db = self._rx = self._tx = None
                raise LINConnectionError(
                    f"Unable to open NI-XNET interface {self.interface!r}: {exc}"
                ) from exc

    def close(self) -> None:
        with self._lock:
            tx, rx, db = self._tx, self._rx, self._db
            self._db = self._rx = self._tx = None
            self._safe_close(tx)
            self._safe_close(rx)
            self._safe_close_db(db)

    def flush_rx(self) -> None:
        with self._lock:
            self.open()
            flush = getattr(self._rx, "flush", None)
            if callable(flush):
                flush()
                return
            while True:
                frames = list(
                    self._rx.frames.read(
                        -1, timeout=0.0, frame_type=self._types.XnetFrame
                    )
                )
                if not frames:
                    return

    def send_frame(
        self,
        identifier: int,
        payload: Union[Sequence[int], bytes, bytearray],
        *,
        timeout: Optional[float] = None,
    ) -> None:
        frame_id = _lin_id(identifier)
        data = _payload(payload)
        if frame_id in (self.REQUEST_ID, self.RESPONSE_ID) and len(data) != 8:
            raise ValueError("Diagnostic LIN payload must contain exactly 8 bytes")
        with self._lock:
            self.open()
            frame = self._types.LinFrame(
                frame_id,
                self._constants.FrameType.LIN_DATA,
                bytearray(data),
            )
            self._tx.frames.write([frame], timeout=self._timeout(timeout))
            self._check_faults()

    def change_schedule(self, index: int) -> None:
        index = int(index)
        if index not in (0, 1, 2):
            raise ValueError("runtime schedule index must be 0, 1, or 2")
        with self._lock:
            self.open()
            self._tx.change_lin_schedule(index)
            self._check_faults()

    def transaction(
        self,
        request_payload: Union[Sequence[int], bytes, bytearray],
        *,
        write_operation: bool,
        precomm_delay: float = 0.05,
        timeout: Optional[float] = None,
    ) -> LINFrame:
        """Send one diagnostic request and receive the matching 0x3D response.

        This reproduces the supplied Diag Read SF_MF.vi / Diag Write SF.vi
        behavior for single-frame communication.
        """
        request = _payload(request_payload)
        if len(request) != 8:
            raise ValueError("request_payload must be exactly 8 bytes")
        deadline = time.monotonic() + self._timeout(timeout)
        with self._lock:
            self.open()
            self.change_schedule(self.EMPTY_SCHEDULE)
            self.flush_rx()
            if precomm_delay > 0:
                time.sleep(min(float(precomm_delay), self._remaining(deadline)))
            self.send_frame(
                self.REQUEST_ID,
                request,
                timeout=self._remaining(deadline),
            )
            self.change_schedule(
                self.TX_SINGLE_SCHEDULE if write_operation else self.RX_SINGLE_SCHEDULE
            )
            try:
                while True:
                    frame = self.recv_frame(timeout=self._remaining(deadline))
                    if frame.echo:
                        continue
                    if frame.identifier == self.RESPONSE_ID:
                        return frame
            finally:
                try:
                    self.change_schedule(self.EMPTY_SCHEDULE)
                except Exception:
                    # Do not hide the original read/write failure during cleanup.
                    pass

    def recv_frame(self, *, timeout: Optional[float] = None) -> LINFrame:
        deadline = time.monotonic() + self._timeout(timeout)
        with self._lock:
            self.open()
            while True:
                try:
                    frames = list(
                        self._rx.frames.read(
                            1,
                            timeout=self._remaining(deadline),
                            frame_type=self._types.XnetFrame,
                        )
                    )
                except Exception as exc:
                    text = str(exc)
                    if "timeout" in text.lower():
                        raise LINTimeoutError(text) from exc
                    raise LINError(f"NI-XNET read failed: {text}") from exc
                if not frames:
                    continue
                raw = frames[0]
                no_response_type = getattr(self._types, "NoResponseFrame", None)
                if no_response_type is not None and isinstance(raw, no_response_type):
                    raise LINNoResponseError("DUT did not respond to LIN header")
                bus_error_type = getattr(self._types, "LinBusErrorFrame", None)
                if bus_error_type is not None and isinstance(raw, bus_error_type):
                    raise LINError(f"LIN bus error: {raw}")
                if not isinstance(raw, self._types.LinFrame):
                    continue
                return LINFrame(
                    identifier=int(raw.identifier),
                    payload=bytes(raw.payload),
                    timestamp=getattr(raw, "timestamp", None),
                    echo=bool(getattr(raw, "echo", False)),
                )

    def _create_runtime_database(self):
        c = self._constants
        db = self._database.Database(self.database_name)
        cluster = db.clusters.add(self.cluster_name)
        cluster.protocol = c.Protocol.LIN
        cluster.baud_rate = self.bitrate
        cluster.lin_tick = 0.01

        master = cluster.ecus.add("TestEquipmentMaster")
        master.lin_master = True
        master.lin_protocol_ver = c.LinProtocolVer.VER_2_0
        slave = cluster.ecus.add("DutSlave")
        slave.lin_master = False
        slave.lin_protocol_ver = c.LinProtocolVer.VER_2_0

        request = cluster.frames.add("TEmaster_Write")
        request.id = self.REQUEST_ID
        request.payload_len = 8
        request.lin_checksum = c.FrmLinChecksum.CLASSIC
        response = cluster.frames.add("TEmaster_Read")
        response.id = self.RESPONSE_ID
        response.payload_len = 8
        response.lin_checksum = c.FrmLinChecksum.CLASSIC
        master.tx_frms = [request]
        slave.tx_frms = [response]

        empty = cluster.lin_schedules.add("EmptySchedule")
        empty.priority = 0
        empty.run_mode = c.LinSchedRunMode.CONTINUOUS
        self._add_schedule(cluster, "RX_SingleFrame", request, response, 0.050)
        self._add_schedule(cluster, "TX_SingleFrame", request, response, 0.030)
        return db

    def _add_schedule(self, cluster, name, request, response, delay_s):
        c = self._constants
        schedule = cluster.lin_schedules.add(name)
        schedule.priority = 0
        schedule.run_mode = c.LinSchedRunMode.ONCE
        for position, frame in enumerate((request, response), start=1):
            entry = schedule.entries.add(f"{name}_{position}")
            entry.delay = float(delay_s)
            entry.type = c.LinSchedEntryType.UNCONDITIONAL
            entry.frames = [frame]

    def _configure_session(self, session, *, is_input: bool) -> None:
        session.auto_start = False
        if hasattr(session, "queue_size"):
            session.queue_size = self.queue_size
        session.intf.baud_rate = self.bitrate
        session.intf.lin_master = True
        session.intf.lin_term = (
            self._constants.LinTerm.ON
            if self.termination
            else self._constants.LinTerm.OFF
        )
        if is_input:
            self._set_optional(session.intf, "bus_err_to_in_strm", True)
            self._set_optional(session.intf, "lin_no_response_to_in_strm", True)

    def _load_api(self) -> None:
        if self._nixnet is not None:
            return
        try:
            import nixnet
            from nixnet import constants, database, types
        except ImportError as exc:
            raise LINDependencyError(
                "NI-XNET backend requires NI-XNET Runtime/Driver and the "
                "official Python package 'nixnet'. Install with: "
                "python -m pip install nixnet~=1.0"
            ) from exc
        self._nixnet = nixnet
        self._constants = constants
        self._types = types
        self._database = database

    def _check_power(self) -> None:
        if not self.require_bus_power:
            return
        comm = getattr(self._rx, "lin_comm", None)
        if comm is not None and not bool(getattr(comm, "tcvr_rdy", True)):
            raise LINConnectionError("LIN bus power is not detected; check LIN/GND/VBAT")

    def _check_faults(self) -> None:
        for session in (self._rx, self._tx):
            check = getattr(session, "check_fault", None)
            if callable(check):
                check()

    def _timeout(self, value: Optional[float]) -> float:
        result = self.timeout if value is None else float(value)
        if result <= 0:
            raise ValueError("timeout must be greater than zero")
        return result

    @staticmethod
    def _remaining(deadline: float) -> float:
        value = deadline - time.monotonic()
        if value <= 0:
            raise LINTimeoutError("LIN transaction timed out")
        return value

    @staticmethod
    def _set_optional(target, name: str, value) -> None:
        if hasattr(target, name):
            setattr(target, name, value)

    @staticmethod
    def _safe_close(obj) -> None:
        if obj is not None:
            try:
                obj.close()
            except Exception:
                pass

    @staticmethod
    def _safe_close_db(db) -> None:
        if db is not None:
            try:
                db.close(close_all_refs=False)
            except Exception:
                pass
