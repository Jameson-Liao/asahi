import re
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Pattern, Sequence, Union


_WORD_TOKENS = {"OK", "ERROR"}
Terminator = Union[str, Pattern[str], Callable[[str], bool]]


class BTError(RuntimeError):
    pass


class BTTimeout(TimeoutError):
    pass


@dataclass
class BTResponse:
    ok: bool
    lines: List[str]
    status_line: str
    raw: List[str]


@dataclass
class ScanEvent:
    addr: str
    addr_type: Optional[str]
    adv_type: Optional[str]
    rssi_dbm: int
    raw_block: List[str]


def _now() -> float:
    return time.monotonic()


def _norm(s: str) -> str:
    s = str(s)
    s = s.replace("\r", "").replace("\n", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


class BTATClient:
    """
    BLE AT client based on external async-capable connection.

    Required connection methods:
      - send(data)
      - recv(timeout=...) or recv()

    Important:
      - This class does NOT start its own RX thread.
      - This class does NOT own the physical connection lifecycle.
      - The underlying connection should handle async buffering itself.
    """

    def __init__(self, connection, recv_poll_interval: float = 0.05):
        self.conn = connection
        self.recv_poll_interval = recv_poll_interval

    def close(self):
        """
        Compatibility method only.

        BTATClient does not close the external connection.
        """
        pass

    def _to_text(self, data) -> str:
        if data is None:
            return ""

        if isinstance(data, bytes):
            return data.decode("utf-8", errors="replace")

        return str(data)

    def _send_text(self, text: str):
        try:
            self.conn.send(text)
        except TypeError:
            self.conn.send(text.encode("utf-8"))

    def _recv_once(self, timeout: float):
        """
        Receive one chunk from connection.

        Compatible with:
          - recv(timeout=...)
          - recv()
        """
        try:
            return self.conn.recv(timeout=timeout)
        except TypeError:
            try:
                return self.conn.recv()
            except Exception:
                return None
        except Exception:
            return None

    def flush_input(self, drain_time: float = 0.2):
        """
        Drain pending input from underlying connection.

        Since BTATClient has no internal RX thread,
        this only pulls and discards data for a short period.
        """
        end = _now() + drain_time

        while _now() < end:
            remaining = max(0.01, end - _now())
            chunk = self._recv_once(timeout=min(0.05, remaining))

            if not chunk:
                time.sleep(self.recv_poll_interval)

    def send_cmd(self, cmd: str):
        self._send_text(cmd + "\r\n")

    @staticmethod
    def _normalize_terms(terms) -> List[Terminator]:
        """
        Normalize terminator input.

        Supported:
          - None
          - "OK"
          - re.compile(...)
          - callable
          - ("OK", "# ")
          - [re.compile(...), "READ VALUE:"]
        """
        if terms is None:
            return []

        if isinstance(terms, str):
            return [terms]

        if isinstance(terms, re.Pattern):
            return [terms]

        if callable(terms):
            return [terms]

        if isinstance(terms, (list, tuple)):
            result = []

            for item in terms:
                result.extend(BTATClient._normalize_terms(item))

            return result

        return [str(terms)]

    @staticmethod
    def _match_terminator(line: str, t: Terminator) -> bool:
        """
        Match one line or raw buffer against terminator.

        Supported terminator:
          - string
          - regex Pattern
          - callable
          - tuple/list defensive fallback
        """
        if isinstance(t, (list, tuple)):
            for item in t:
                if BTATClient._match_terminator(line, item):
                    return True
            return False

        if isinstance(t, re.Pattern):
            return bool(t.search(line))

        if callable(t) and not isinstance(t, str):
            return bool(t(line))

        s = _norm(t)
        if not s:
            return False

        l = _norm(line)

        su = s.upper()
        lu = l.upper()

        if su in _WORD_TOKENS:
            if re.search(rf"(^|\W){re.escape(su)}(\W|$)", lu):
                return True

        if lu == su:
            return True

        if lu.startswith(su):
            return True

        return su in lu

    @staticmethod
    def _split_lines(text: str) -> List[str]:
        """
        Normalize mixed line endings:
          \\n\\r\\r
          \\r\\n
          \\n
          \\r
        """
        text = text.replace("\r", "\n")

        lines = []
        for line in text.split("\n"):
            line = line.strip()
            if line:
                lines.append(line)

        return lines

    def exec2(
        self,
        cmd: str,
        *,
        timeout: float = 2.0,
        terminators=None,
        ok_terminators=("OK", "# "),
        err_terminators=("ERROR",),
        success_terms=None,
        include_terminator_in_lines: bool = True,
        echo_cmd: bool = False,
    ) -> BTResponse:
        """
        Execute AT command and wait for response.

        No internal RX thread.

        Supported:
          - terminators: custom success terminators
          - ok_terminators: normal success terminators
          - success_terms: compatibility alias, higher priority than ok_terminators
          - err_terminators: failure terminators
        """

        self._send_text(cmd + "\r\n")

        deadline = _now() + timeout
        raw_text = ""

        primary_terms = self._normalize_terms(terminators)

        if success_terms is not None:
            ok_terms = self._normalize_terms(success_terms)
        else:
            ok_terms = self._normalize_terms(ok_terminators)

        err_terms = self._normalize_terms(err_terminators)

        def filter_payload(lines: List[str]) -> List[str]:
            payload = []

            for line in lines:
                if (not echo_cmd) and line.strip() == cmd.strip():
                    continue

                if not include_terminator_in_lines:
                    is_term = False

                    for t in primary_terms + ok_terms + err_terms:
                        if self._match_terminator(line, t):
                            is_term = True
                            break

                    if is_term:
                        continue

                payload.append(line)

            return payload

        def find_matched_line(lines: List[str], terms: Sequence[Terminator]) -> Optional[str]:
            for line in lines:
                for t in terms:
                    if self._match_terminator(line, t):
                        return line
            return None

        while _now() < deadline:
            remaining = max(0.01, deadline - _now())
            chunk = self._recv_once(timeout=min(0.2, remaining))

            if not chunk:
                time.sleep(self.recv_poll_interval)
                continue

            text = self._to_text(chunk)
            raw_text += text

            lines = self._split_lines(raw_text)

            matched_err = find_matched_line(lines, err_terms)
            if matched_err:
                return BTResponse(
                    ok=False,
                    lines=filter_payload(lines),
                    status_line=matched_err,
                    raw=lines,
                )

            matched_primary = find_matched_line(lines, primary_terms)
            if matched_primary:
                return BTResponse(
                    ok=True,
                    lines=filter_payload(lines),
                    status_line=matched_primary,
                    raw=lines,
                )

            matched_ok = find_matched_line(lines, ok_terms)
            if matched_ok:
                return BTResponse(
                    ok=True,
                    lines=filter_payload(lines),
                    status_line=matched_ok,
                    raw=lines,
                )

            # Buffer-level check.
            # This is useful for prompts such as "# " that may not end with newline.
            for t in err_terms:
                if self._match_terminator(raw_text, t):
                    return BTResponse(
                        ok=False,
                        lines=filter_payload(lines),
                        status_line=str(t),
                        raw=lines,
                    )

            for t in primary_terms + ok_terms:
                if self._match_terminator(raw_text, t):
                    return BTResponse(
                        ok=True,
                        lines=filter_payload(lines),
                        status_line=str(t),
                        raw=lines,
                    )

        lines = self._split_lines(raw_text)

        raise BTTimeout(
            f"Timeout waiting for response to: {cmd!r}. " f"Raw so far: {lines}. " f"Raw text: {raw_text!r}"
        )

    def exec(
        self,
        cmd: str,
        expect="OK",
        timeout: float = 2.0,
        success_terms=None,
        err_terms=("ERROR",),
        include_terminator_in_lines: bool = True,
        echo_cmd: bool = False,
    ) -> BTResponse:
        """
        Backward-compatible wrapper.

        Supported:
          exec("AT", expect="OK")
          exec("AT", expect=("OK", "# "))
          exec("AT", expect=re.compile(...))
          exec("AT", success_terms=("addr:", "BT ADDRESS:"))
        """

        ok_terms = success_terms if success_terms is not None else expect

        return self.exec2(
            cmd,
            timeout=timeout,
            ok_terminators=ok_terms,
            err_terminators=err_terms,
            include_terminator_in_lines=include_terminator_in_lines,
            echo_cmd=echo_cmd,
        )

    def collect_lines(self, duration: float) -> List[str]:
        """
        Collect async lines from underlying connection for a duration.

        No internal RX thread.
        """
        end = _now() + duration
        raw_text = ""

        while _now() < end:
            remaining = max(0.01, end - _now())
            chunk = self._recv_once(timeout=min(0.2, remaining))

            if not chunk:
                time.sleep(self.recv_poll_interval)
                continue

            raw_text += self._to_text(chunk)

        return self._split_lines(raw_text)


class BTCommonOps:
    """
    Common helpers shared by Central / Peripheral / General ops.

    Required members on self:
      - self.central_at: BTATClient
      - self.peripheral_at: BTATClient
    """

    RE_CONN_ID = re.compile(r"\bconn_id\s+(\d+)\b", re.IGNORECASE)
    RE_BT_ADDR = re.compile(r"\b([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})\b")
    RE_HEX12 = re.compile(r"\b([0-9a-fA-F]{12})\b")
    RE_RSSI = re.compile(r"\brssi\b\s*(-?\d+)\b", re.IGNORECASE)
    RE_ADDRTYPE = re.compile(r"\bAddrType\b\s*(public|random)\b", re.IGNORECASE)
    RE_ADVTYPE = re.compile(
        r"^\s*(NON_CONNECTABLE|CONNECTABLE|SCAN_RSP|ADV_[A-Z0-9_]+)\b",
        re.IGNORECASE,
    )

    @staticmethod
    def _client_of(channel: str, central_at: BTATClient, peripheral_at: BTATClient) -> BTATClient:
        ch = channel.strip().lower()

        if ch in ("sta", "central"):
            return central_at

        if ch in ("ap", "peripheral"):
            return peripheral_at

        raise ValueError(f"Unsupported channel: {channel!r}, expected 'sta'/'central' or 'ap'/'peripheral'")

    @staticmethod
    def _mac12(mac: str) -> str:
        hexs = "".join(c for c in mac.strip() if c.lower() in "0123456789abcdef")

        if len(hexs) != 12:
            raise ValueError(f"Invalid MAC: {mac!r}")

        return hexs.lower()

    @staticmethod
    def _mac_colon(mac: str) -> str:
        hexs = "".join(c for c in mac.strip() if c.lower() in "0123456789abcdef")

        if len(hexs) != 12:
            raise ValueError(f"Invalid MAC: {mac!r}")

        return ":".join(hexs[i : i + 2] for i in range(0, 12, 2)).lower()

    @classmethod
    def _extract_bd_addr(cls, lines: List[str]) -> Optional[str]:
        """
        Parse address from lines like:
          BT ADDRESS: 2c:05:47:88:f2:ca
          local bd addr: 0x2c:05:47:88:f2:ca

        Return normalized:
          aa:bb:cc:dd:ee:ff
        """
        for line in lines:
            s = line.replace("0x", "")
            m = cls.RE_BT_ADDR.search(s)

            if m:
                return m.group(1).lower()

        return None

    @classmethod
    def _parse_conn_id(cls, lines: List[str]) -> int:
        for line in lines:
            m = cls.RE_CONN_ID.search(line)

            if m:
                return int(m.group(1))

        raise BTError(f"conn_id not found in response: {lines}")

    @staticmethod
    def _parse_read_value(lines: List[str]) -> bytes:
        for line in lines:
            if "READ VALUE:" in line:
                vals = re.findall(r"0x([0-9A-Fa-f]{2})", line)
                return bytes(int(x, 16) for x in vals)

        raise BTError(f"READ VALUE not found in response: {lines}")


class BTGeneralOps(BTCommonOps):
    """
    Common commands that can be sent on either channel.
    """

    def get_sw_version(self, channel: str = "sta") -> str:
        client = self._client_of(channel, self.central_at, self.peripheral_at)

        r = client.exec(
            "ATS?",
            timeout=2.0,
            expect="available heap",
        )

        if not r.ok:
            raise BTError(f"ATS? failed on {channel}: {r.raw}")

        return "\n".join(r.lines)

    def factory_reset(self, channel: str = "sta") -> None:
        client = self._client_of(channel, self.central_at, self.peripheral_at)

        r = client.exec(
            "ATSY",
            timeout=10.0,
            expect="available heap",
        )

        if not r.ok:
            raise BTError(f"Factory reset failed on {channel}: {r.raw}")

    def get_ble_stack_version(self, channel: str = "sta") -> str:
        client = self._client_of(channel, self.central_at, self.peripheral_at)

        r = client.exec(
            "ATBV",
            timeout=2.0,
            expect="btgap_buildnum",
        )

        if not r.ok:
            raise BTError(f"ATBV failed on {channel}: {r.raw}")

        return "\n".join(r.lines)


class BTCentralOps(BTCommonOps):
    """
    Central role operations.

    All commands in this mixin go through self.central_at.
    """

    def __init__(self):
        self.latest_scan: Dict[str, ScanEvent] = {}
        self.central_local_bd_addr: Optional[str] = None
        self.default_peer_addr: Optional[str] = None
        self.last_connected_peer: Optional[str] = None

    def set_default_peer_addr(self, mac: str) -> None:
        self.default_peer_addr = self._mac_colon(mac)

    def get_default_peer_addr(self) -> Optional[str]:
        return self.default_peer_addr

    def get_central_local_bd_addr(self) -> Optional[str]:
        return self.central_local_bd_addr

    def central_start(self) -> Optional[str]:
        """
        Start BLE central role and parse local bd addr if present.
        """
        r = self.central_at.exec(
            "ATBc=1",
            timeout=20.0,
            expect=(
                "local bd addr:",
                "BT ADDRESS:",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBc=1 failed: {r.raw}")

        addr = self._extract_bd_addr(r.raw)

        if addr:
            self.central_local_bd_addr = addr

        return self.central_local_bd_addr

    def central_stop(self) -> None:
        r = self.central_at.exec(
            "ATBc=0",
            timeout=5.0,
            expect=(
                "_AT_BLE_CENTRAL_[OFF]",
                "OFF",
                "# ",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBc=0 failed: {r.raw}")

    def connect(self, peripheral_mac: Optional[str] = None) -> int:
        """
        Connect to a peripheral via central connection.

        Priority:
          1. explicit peripheral_mac
          2. self.default_peer_addr
        """
        print(self.default_peer_addr)
        target = peripheral_mac or self.default_peer_addr

        if not target:
            raise ValueError("peripheral_mac is not provided and no default_peer_addr is set")

        target_colon = self._mac_colon(target)
        target_mac12 = self._mac12(target_colon)

        r = self.central_at.exec(
            f"ATBC=P,{target_mac12}",
            timeout=10.0,
            expect=(
                "Connected success conn_id",
                re.compile(r"conn_id\s+\d+", re.I),
            ),
        )

        if not r.ok:
            raise BTError(f"ATBC connect failed: {r.raw}")

        self.last_connected_peer = target_colon
        self.conn_id = self._parse_conn_id(r.raw)
        return self._parse_conn_id(r.raw)

    def disconnect(self, conn_id: int) -> None:
        r = self.central_at.exec(
            f"ATBD={conn_id}",
            timeout=5.0,
            expect=(
                "Disconnect conn_id",
                "Disconnected",
                "# ",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBD failed: {r.raw}")

    def get_connection_info(self) -> str:
        r = self.central_at.exec("ATBI", timeout=3.0, expect=("active link num", "num 1"))

        if not r.ok:
            raise BTError(f"ATBI failed: {r.raw}")

        return "\n".join(r.lines)

    def discover_services(self, conn_id: int) -> List[str]:
        r = self.central_at.exec(
            f"ATBG=ALL,{conn_id}",
            timeout=5.0,
            expect=(
                re.compile(r"ALL SRV UUID16", re.I),
                re.compile(r"uuid16\s+0x[0-9a-f]+", re.I),
                "# ",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBG failed: {r.raw}")

        return r.lines

    def _compare_bytes(self, expected: bytes, actual: bytes) -> dict:
        """
        Compare expected TX bytes and actual RX bytes.

        Success rate:
          matched_count / expected_len * 100

        Diff type:
          - mismatch: same index but value different
          - missing: expected has data but actual is shorter
          - extra: actual has extra data
        """
        expected = expected or b""
        actual = actual or b""

        expected_len = len(expected)
        actual_len = len(actual)

        min_len = min(expected_len, actual_len)

        matched_count = 0
        mismatch_count = 0
        missing_count = 0
        extra_count = 0

        diffs = []

        for i in range(min_len):
            exp_b = expected[i]
            act_b = actual[i]

            if exp_b == act_b:
                matched_count += 1
            else:
                mismatch_count += 1
                diffs.append(
                    {
                        "index": i,
                        "type": "mismatch",
                        "expected": f"0x{exp_b:02X}",
                        "actual": f"0x{act_b:02X}",
                    }
                )

        if actual_len < expected_len:
            missing_count = expected_len - actual_len

            for i in range(actual_len, expected_len):
                diffs.append(
                    {
                        "index": i,
                        "type": "missing",
                        "expected": f"0x{expected[i]:02X}",
                        "actual": None,
                    }
                )

        if actual_len > expected_len:
            extra_count = actual_len - expected_len

            for i in range(expected_len, actual_len):
                diffs.append(
                    {
                        "index": i,
                        "type": "extra",
                        "expected": None,
                        "actual": f"0x{actual[i]:02X}",
                    }
                )

        if expected_len > 0:
            success_rate = matched_count / expected_len * 100.0
        else:
            success_rate = 100.0 if actual_len == 0 else 0.0

        passed = expected_len == actual_len and mismatch_count == 0 and missing_count == 0 and extra_count == 0

        return {
            "passed": passed,
            "success_rate": round(success_rate, 2),
            "expected_len": expected_len,
            "actual_len": actual_len,
            "matched_count": matched_count,
            "mismatch_count": mismatch_count,
            "missing_count": missing_count,
            "extra_count": extra_count,
            "expected_hex": expected.hex(" ").upper(),
            "actual_hex": actual.hex(" ").upper(),
            "diffs": diffs,
        }

    def bt_traffic(self) -> dict:
        """
        BLE traffic test:
          1. write fixed payload
          2. read back payload
          3. compare TX/RX
          4. return success rate and diff details
        """
        data = bytes(
            [
                0x11,
                0x12,
                0x13,
                0x14,
                0x15,
                0x16,
                0x17,
                0x18,
                0x19,
                0xA0,
            ]
        )

        self.logger.debug("BT traffic TX: %s", data.hex(" ").upper())

        self.write_char(
            conn_id=self.conn_id,
            handle=1,
            data=data,
        )

        read_back = self.read_char(
            conn_id=self.conn_id,
            handle=1,
        )

        self.logger.debug("BT traffic RX: %s", read_back.hex(" ").upper())

        result = self._compare_bytes(
            expected=data,
            actual=read_back,
        )

        self.logger.info(
            "BT traffic result: passed=%s, success_rate=%.2f%%, "
            "tx_len=%s, rx_len=%s, matched=%s, mismatch=%s, missing=%s, extra=%s",
            result["passed"],
            result["success_rate"],
            result["expected_len"],
            result["actual_len"],
            result["matched_count"],
            result["mismatch_count"],
            result["missing_count"],
            result["extra_count"],
        )

        if result["diffs"]:
            self.logger.warning("BT traffic diffs: %s", result["diffs"])

        return result

    def write_char(self, conn_id: int, handle: int, data: bytes, write_type: int = 1) -> None:
        """
        Example:
          ATBW=0,1,0x11,0x4,0xAA,0xBB,0xCC,0xDD

        Format:
          ATBW=conn_id,write_type,handle,len,byte_array
        """
        if not data:
            raise ValueError("data is empty")

        byte_items = ",".join(f"0x{b:02X}" for b in data)
        cmd = f"ATBW={conn_id},{write_type},0x{handle:X},0x{len(data):X},{byte_items}"

        r = self.central_at.exec(
            cmd,
            timeout=5.0,
            expect=(
                "# WRITE RESULT: cause 0x0",
                "WRITE RESULT: cause 0x0",
                "# ",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBW failed: {r.raw}")

    def read_char(self, conn_id: int, handle: int) -> bytes:
        r = self.central_at.exec(
            f"ATBR={conn_id},0x{handle:X}",
            timeout=5.0,
            expect=("READ VALUE:",),
        )
        if not r.ok:
            raise BTError(f"ATBR failed: {r.raw}")

        return self._parse_read_value(r.raw)

    def parse_scan_events_from_lines(self, lines: List[str]) -> List[ScanEvent]:
        events: List[ScanEvent] = []

        block: List[str] = []
        addr: Optional[str] = None
        rssi: Optional[int] = None
        addr_type: Optional[str] = None
        adv_type: Optional[str] = None

        def flush_if_ready():
            nonlocal block, addr, rssi, addr_type, adv_type

            if addr and rssi is not None:
                ev = ScanEvent(
                    addr=addr.lower(),
                    addr_type=addr_type.lower() if addr_type else None,
                    adv_type=adv_type.upper() if adv_type else None,
                    rssi_dbm=int(rssi),
                    raw_block=block[:],
                )

                self.latest_scan[ev.addr] = ev
                events.append(ev)

                block = []
                addr = None
                rssi = None
                addr_type = None
                adv_type = None

        for line in lines:
            if line.startswith("#"):
                continue

            block.append(line)

            m = self.RE_ADVTYPE.search(line)
            if m and adv_type is None:
                adv_type = m.group(1)

            m = self.RE_ADDRTYPE.search(line)
            if m:
                addr_type = m.group(1)

            m = self.RE_BT_ADDR.search(line)
            if m:
                addr = m.group(1)

            m = self.RE_RSSI.search(line)
            if m:
                rssi = int(m.group(1))

            flush_if_ready()

        return events

    def collect_scan_events(self, duration: float = 5.0) -> List[ScanEvent]:
        lines = self.central_at.collect_lines(duration)
        return self.parse_scan_events_from_lines(lines)

    def get_latest_rssi(self, addr: str) -> Optional[int]:
        ev = self.latest_scan.get(self._mac_colon(addr))
        return ev.rssi_dbm if ev else None


class BTPeripheralOps(BTCommonOps):
    """
    Peripheral role operations.

    All commands in this mixin go through self.peripheral_at.
    """

    def __init__(self):
        self.peripheral_local_bd_addr: Optional[str] = None

    def get_peripheral_local_bd_addr(self) -> Optional[str]:
        return self.peripheral_local_bd_addr

    def peripheral_start(self) -> str:
        """
        Start BLE peripheral advertising and parse local bd addr from logs.

        Returns:
            local bd addr, like '2c:05:47:88:f2:ca'
        """
        r = self.peripheral_at.exec(
            "ATBp=1",
            timeout=20.0,
            expect=(
                "addr:",
                "local bd addr:",
                "BT ADDRESS:",
                "GAP adv start",
                "[BLE peripheral] GAP stack ready",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBp=1 failed: {r.raw}")

        addr = self._extract_bd_addr(r.raw)
        self.logger.debug(f"addr:{addr}")
        if addr:
            self.peripheral_local_bd_addr = addr
            self.set_default_peer_addr(addr)

        if not self.peripheral_local_bd_addr:
            raise BTError(f"Peripheral started, but local bd addr not found in response: {r.raw}")

        return self.peripheral_local_bd_addr

    def peripheral_stop(self) -> None:
        r = self.peripheral_at.exec(
            "ATBp=0",
            timeout=5.0,
            expect=(
                "[BLE Peripheral]BT Stack deinitalized",
                "_AT_BLE_PERIPHERAL_[OFF]",
                "OFF",
                "#",
            ),
        )

        if not r.ok:
            raise BTError(f"ATBp=0 failed: {r.raw}")


class RTL8720BT(BTGeneralOps, BTCentralOps, BTPeripheralOps):
    """
    Unified BLE facade with separated connections.

    Current mapping is kept compatible with your existing code:

      - central_at    -> ap_connection
      - peripheral_at -> sta_connection

    If your actual wiring is:
      - sta_connection -> Central
      - ap_connection  -> Peripheral

    then swap these two assignments in __init__().
    """

    def __init__(self, sta_connection, ap_connection, logger, recv_poll_interval: float = 0.01):
        # Kept same as your current implementation to avoid behavior change.
        self.logger = logger
        self.central_at = BTATClient(ap_connection, recv_poll_interval=recv_poll_interval)
        self.peripheral_at = BTATClient(sta_connection, recv_poll_interval=recv_poll_interval)

        BTCentralOps.__init__(self)
        BTPeripheralOps.__init__(self)

    def close(self):
        """
        Compatibility close.

        BTATClient does not own physical connections.
        """
        err: Optional[Exception] = None

        try:
            self.central_at.close()
        except Exception as e:
            err = e

        try:
            self.peripheral_at.close()
        except Exception as e:
            if err is None:
                err = e

        if err is not None:
            raise err

    @property
    def at(self) -> BTATClient:
        """
        'at' alias -> central channel
        """
        return self.central_at

    @property
    def ap(self) -> BTATClient:
        """
        'ap' alias -> peripheral channel
        """
        return self.peripheral_at
