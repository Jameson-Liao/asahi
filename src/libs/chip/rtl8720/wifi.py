import re
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Pattern, Sequence, Union

Terminator = Union[str, Pattern[str], Callable[[str], bool]]
_WORD_TOKENS = {"OK", "ERROR"}  # 只保留最常见，避免过度推断


class ATError(RuntimeError):
    pass


class ATTimeout(TimeoutError):
    pass


@dataclass
class ATResponse:
    ok: bool
    lines: List[str]  # payload lines (excluding OK/ERROR)
    status_line: str  # "OK" or "ERROR" (or last line)
    raw: List[str]  # all lines including OK/ERROR


def _now() -> float:
    return time.monotonic()


def _norm(s: str) -> str:
    s = s.replace("\r", "").replace("\n", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


class ATClient:
    """
    Minimal line-oriented AT client based on a user-provided connection.

    connection must provide:
      - send(data)
      - recv(...)
      - optionally send_receive(...)
      - optionally close()
    """

    def __init__(self, connection, timeout: float = 0.1):
        self.conn = connection
        self.conn.connect()
        self.timeout = timeout
        self._rx_buf = ""

    # def close(self):
    #     try:
    #         close_fn = getattr(self.conn, "close", None)
    #         if callable(close_fn):
    #             close_fn()
    #     except Exception:
    #         pass
    def close(self):
        # shared DUT connection, do not close externally owned connection here
        pass

    def flush_input(self):
        """
        Try to drain any pending input from connection.
        Assumes recv() will return empty/None or raise on timeout/no data.
        """
        end = _now() + 0.2
        while _now() < end:
            try:
                chunk = self.conn.recv()
            except Exception:
                break
            if not chunk:
                break

    def _to_text(self, data) -> str:
        if data is None:
            return ""
        if isinstance(data, bytes):
            return data.decode("utf-8", errors="replace")
        return str(data)

    def _readline(self) -> Optional[str]:
        deadline = _now() + self.timeout

        while _now() < deadline:
            if "\n" in self._rx_buf:
                line, self._rx_buf = self._rx_buf.split("\n", 1)
                return line.strip("\r\n")

            try:
                chunk = self.conn.recv()
            except Exception:
                chunk = None

            if not chunk:
                continue

            self._rx_buf += self._to_text(chunk)

        return None

    @staticmethod
    def _match_terminator(line: str, t: Terminator) -> bool:
        # Pattern 才是“正则方式”
        if isinstance(t, re.Pattern):
            return bool(t.search(line))

        # callable
        if callable(t) and not isinstance(t, str):
            return bool(t(line))

        # 字符串：字面量 + 自动自适应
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

    def exec2(
        self,
        cmd: str,
        *,
        timeout: float = 2.0,
        terminators: Optional[Sequence[Terminator]] = None,
        ok_terminators: Sequence[Terminator] = ("OK", "# "),
        err_terminators: Sequence[Terminator] = None,
        include_terminator_in_lines: bool = True,
        echo_cmd: bool = False,
    ) -> ATResponse:
        """
        Read chunks until any terminator appears in accumulated buffer, or timeout.

        This version is better for UART.receive() which may return a whole burst:
          b'ATWR\\n\\r\\r...[MEM] After do cmd, available heap...\\n\\r\\r# '
        """

        self._rx_buf = ""

        data = cmd + "\r\n"

        self.conn.send(data)

        deadline = _now() + timeout

        raw_text = ""
        raw_chunks = []

        primary_terms = list(terminators) if terminators else []
        ok_terms = list(ok_terminators) if ok_terminators else []
        err_terms = list(err_terminators) if err_terminators else []

        def split_lines(text: str) -> List[str]:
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

            try:
                # 关键：传入短 timeout，不要让 connection 默认 timeout 控制 ATClient 节奏
                chunk = self.conn.recv(timeout=min(0.2, remaining))
            except Exception:
                chunk = None

            if not chunk:
                time.sleep(0.01)
                continue

            text = self._to_text(chunk)
            raw_chunks.append(text)
            raw_text += text

            lines = split_lines(raw_text)

            # 1. error terminators first
            matched_err = find_matched_line(lines, err_terms)
            if matched_err:
                return ATResponse(
                    ok=False,
                    lines=filter_payload(lines),
                    status_line=matched_err,
                    raw=lines,
                )

            # 2. custom terminators
            matched_primary = find_matched_line(lines, primary_terms)
            if matched_primary:
                return ATResponse(
                    ok=True,
                    lines=filter_payload(lines),
                    status_line=matched_primary,
                    raw=lines,
                )

            # 3. ok terminators
            matched_ok = find_matched_line(lines, ok_terms)
            if matched_ok:
                return ATResponse(
                    ok=True,
                    lines=filter_payload(lines),
                    status_line=matched_ok,
                    raw=lines,
                )

            # 4. buffer-level match
            for t in ok_terms:
                if self._match_terminator(raw_text, t):
                    return ATResponse(
                        ok=True,
                        lines=filter_payload(lines),
                        status_line=str(t),
                        raw=lines,
                    )

            for t in err_terms:
                if self._match_terminator(raw_text, t):
                    return ATResponse(
                        ok=False,
                        lines=filter_payload(lines),
                        status_line=str(t),
                        raw=lines,
                    )

        lines = split_lines(raw_text)

        raise ATTimeout(
            f"Timeout waiting for response to: {cmd!r}. " f"Raw so far: {lines}. " f"Raw text: {raw_text!r}"
        )

    def exec(self, cmd: str, expect: str = "OK", timeout: float = 2.0) -> ATResponse:
        return self.exec2(cmd, timeout=timeout, ok_terminators=(expect,))


def _parse_mac12(s: str) -> Optional[bytes]:
    """
    Find 12-hex MAC (aabbccddeeff) in a string. Return 6 bytes.
    """
    m = re.search(r"([0-9a-fA-F]{12})", s)
    if not m:
        return None
    h = m.group(1)
    return bytes.fromhex(h)


def _format_mac12(mac: bytes) -> str:
    if len(mac) != 6:
        raise ValueError("MAC must be 6 bytes")
    return mac.hex()  # aabbccddeeff


def to_mac(s: str) -> str:
    # keep only hex chars (so it also works if input contains separators/spaces)
    hexs = "".join(c for c in s.strip() if c.lower() in "0123456789abcdef")
    if len(hexs) != 12:
        raise ValueError(f"Expected 12 hex digits, got {len(hexs)}: {hexs!r}")
    return ":".join(hexs[i : i + 2] for i in range(0, 12, 2))


def _parse_rssi_dbm(lines: List[str]) -> int:
    """
    Try to find an RSSI integer (typically negative) from response lines.
    Accepts patterns like:
      RSSI=-55
      +RSSI:-55
      -55
    """
    for line in lines:
        m = re.search(r"(-?\d+)", line)
        if m:
            val = int(m.group(1))
            if -127 <= val <= 0:
                return val
    raise ATError(f"Failed to parse RSSI from lines: {lines}")


class RTL8720MP_STA:
    def __init__(self, connection, logger):
        self.logger = logger
        self.sta_conn = connection
        self.at = ATClient(self.sta_conn)

    def send_enter_sta(self):
        r = self.at.exec("\r\r", timeout=1.0)

    def sta_scan(self) -> List[str]:
        r = self.at.exec("ATWS", timeout=8.0)
        if not r.ok:
            raise ATError(f"Scan failed: {r.raw}")
        return r.lines

    def sta_set_ssid(self, ssid: str):
        self.at.exec(f"ATW0={ssid}", timeout=1.0, expect="After do cmd, available heap")

    def sta_set_bssid(self, bssid: str) -> None:
        if not re.fullmatch(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", bssid):
            raise ValueError("bssid must be like '88:11:22:33:44:55'")
        r = self.at.exec(f"ATW6={bssid}", timeout=2.0)
        if not r.ok:
            raise ATError(f"Set BSSID failed: {r.raw}")

    def sta_set_passphrase(self, psk: str) -> None:
        r = self.at.exec(f"ATW1={psk}", timeout=2.0, expect="After do cmd, available heap")
        if not r.ok:
            raise ATError(f"Set passphrase failed: {r.raw}")

    def sta_join(self):
        r = self.at.exec("ATWC", timeout=25, expect="association success")
        self.logger.debug(f"connect to AP response:{r.lines}")
        if not r.ok:
            raise ATError(r.raw)

    def _parse_ping_packet_loss(self, lines) -> Optional[float]:
        """
        Parse packet loss value from ping response lines.

        Supported examples:
          - "5 packets transmitted, 5 received, 0% packet loss"
          - "5 packets transmitted, 4 received, 20% packet loss"
          - "received, 0% packet loss"
          - "0.0% packet loss"

        Returns:
          float packet loss percentage, e.g. 0.0, 20.0
          None if not found.
        """
        if not lines:
            return None

        for line in lines:
            if not line:
                continue

            text = str(line).strip()

            m = re.search(
                r"(?P<loss>\d+(?:\.\d+)?)\s*%\s*packet\s*loss",
                text,
                re.IGNORECASE,
            )

            if m:
                return float(m.group("loss"))

        return None

    def sta_ping(
        self,
        ip: str = "192.168.1.1",
        count: int = 5,
        length: int = 5,
        timeout: float = 25.0,
        max_packet_loss: float = 10.0,
    ) -> float:
        """
        STA ping test.

        Returns:
            packet_loss percentage, e.g. 0.0, 20.0

        Raises:
            ATError if ping command fails or packet loss exceeds limit.
        """
        cmd = f"ATWI={ip},-n,{count},-l,{length}"

        r = self.at.exec(
            cmd,
            timeout=timeout,
            expect="packet loss",
        )

        self.logger.debug("STA ping response raw: %s", r.raw)
        self.logger.debug("STA ping response lines: %s", r.lines)

        packet_loss = self._parse_ping_packet_loss(r.raw)

        if packet_loss is None:
            raise ATError(f"Ping packet loss not found. cmd={cmd}, raw={r.raw}")

        self.logger.info(
            "STA ping result: ip=%s, count=%s, length=%s, packet_loss=%.2f%%",
            ip,
            count,
            length,
            packet_loss,
        )

        if not r.ok:
            raise ATError(f"Ping command failed. cmd={cmd}, packet_loss={packet_loss:.2f}%, raw={r.raw}")

        if packet_loss > max_packet_loss:
            raise ATError(
                f"Ping packet loss too high. " f"loss={packet_loss:.2f}%, limit={max_packet_loss:.2f}%, raw={r.raw}"
            )

        return packet_loss

    # def sta_ping(self):
    #     r = self.at.exec("ATWI=192.168.1.1,-n,5,-l,5", timeout=25, expect="received, 0% packet loss")
    #     self.logger.debug(f"connect to AP response:{r.lines}")
    #     if not r.ok:
    #         raise ATError(r.raw)

    def sta_get_mac(self) -> bytes:
        r = self.at.exec("ATWZ=read_mac", timeout=2.0, expect="ATWZ")
        if not r.ok:
            raise ATError(f"Read MAC failed: {r.raw}")
        for line in r.lines + r.raw:
            mac = _parse_mac12(line)
            if mac:
                return mac
        raise ATError(f"Could not find MAC in response: {r.raw}")

    def sta_set_ap_mac(self, mac: str) -> None:
        mac = to_mac(mac)
        r = self.at.exec(f"ATWZ=write_mac,{mac}", timeout=2.0)
        if not r.ok:
            raise ATError(f"Set AP MAC failed: {r.raw}")

    def sta_disconnect(self):
        self.at.exec("ATWD", timeout=5, expect="#")

    def sta_get_rssi(self) -> int:
        r = self.at.exec("ATWR", timeout=10.0, expect="available heap")
        return _parse_rssi_dbm(r.lines or r.raw)

    def sta_connect(self, ssid: str, key: str, bssid: Optional[str] = None) -> None:
        self.sta_set_ssid(ssid)
        self.sta_set_passphrase(key)
        if bssid:
            self.sta_set_bssid(bssid)
        self.sta_join()


# ===========================
# AP 控制
# ===========================


class RTL8720MP_AP:
    def __init__(self, connection, logger):
        self.loger = logger
        self.ap_conn = connection
        self.ap = ATClient(self.ap_conn)

    def send_enter_ap(self):
        self.ap.exec("\r\n", expect="#", timeout=1)

    def ap_get_rssi(self) -> int:
        r = self.ap.exec("ATWR", timeout=2.0, expect="#")
        self.loger.debug(f"read rssi:{r.lines}")
        time.sleep(0.5)
        return _parse_rssi_dbm(r.lines or r.raw)

    def ap_set_ssid(self, ssid: str) -> None:
        if not ssid:
            raise ValueError("ssid is empty")
        r = self.ap.exec(f"ATW3={ssid}", timeout=2.0, expect="After do cmd, available heap")
        if not r.ok:
            raise ATError(f"AP set SSID failed: {r.raw}")

    def ap_set_key(self, key: str) -> None:
        r = self.ap.exec(f"ATW4={key}", timeout=2.0, expect="After do cmd, available heap")
        if not r.ok:
            raise ATError(f"AP set key failed: {r.raw}")

    def ap_start(self) -> None:
        r = self.ap.exec("ATWA", timeout=8.0, expect="Starting AP")
        if not r.ok:
            raise ATError(f"AP start failed: {r.raw}")

    def ap_stop(self) -> None:
        r = self.ap.exec("ATWD", timeout=8.0, expect="# ")
        self.loger.debug(f"AT stop response:{r.lines}")
        if not r.ok:
            raise ATError(f"AP stop failed: {r.raw}")

    def ap_config_and_start(self, ssid: str, key: str) -> None:
        self.ap_set_ssid(ssid)
        self.ap_set_key(key)
        self.ap_start()
        time.sleep(2)


class RTL8720MP(RTL8720MP_AP, RTL8720MP_STA):
    def __init__(self, sta_connection, ap_connection, logger):
        # self.sta = ATClient(sta_connection)
        # self.ap = ATClient(ap_connection)
        self.logger = logger
        RTL8720MP_AP.__init__(self, ap_connection, self.logger)
        RTL8720MP_STA.__init__(self, sta_connection, self.logger)

    def close(self):
        self.ap.close()

    # ---- General ----
    def factory_reset(self) -> None:
        r = self.ap.exec("ATSY", timeout=8.0, expect="Available heap")
        r_a = self.at.exec("ATSY", timeout=8.0, expect="Available heap")
        if not r.ok and not r_a.ok:
            raise ATError(f"Factory reset failed: {r.raw}")

    def get_version(self) -> str:
        r = self.ap.exec("ATS?", timeout=2.0, expect="SW VERSION: v.7.1.20260408")
        if not r.ok:
            raise ATError(f"Get version failed: {r.raw}")
        return "\n".join(r.lines) if r.lines else ""
