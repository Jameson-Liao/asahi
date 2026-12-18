from __future__ import annotations


class RTL8722FDutInterface:
    """
    RTL8722F DUT control interface.

    Current design:
        connections is dict.
        connections["dut"] is a pure communication connection.

    Example:
        connections = {
            "dut": UARTConnection(...)
        }

    This class converts high-level RF/WiFi/BLE actions to DUT commands.
    The connection object only needs send_receive() or send()/recv().
    """

    def __init__(
        self,
        connections,
        logger,
        dut_key: str = "dut",
        default_timeout: float = 0.8,
        command_suffix: str = "",
    ):
        self.connections = connections
        self.logger = logger
        self.dut_key = dut_key
        self.default_timeout = default_timeout
        self.command_suffix = command_suffix

        self.dut = self._resolve_dut(connections)
        self.dut.connect()
        self._send_command = self._build_sender(self.dut)

    # ------------------------------------------------------------------
    # Connection resolve
    # ------------------------------------------------------------------
    def _resolve_dut(self, connections):
        if not isinstance(connections, dict):
            raise TypeError(f"connections must be dict, got {type(connections).__name__}")

        dut = connections.get(self.dut_key)

        if dut is None:
            raise KeyError(f"connections has no key '{self.dut_key}'. " f"Available keys: {list(connections.keys())}")
        return dut

    # ------------------------------------------------------------------
    # Sender binding
    # ------------------------------------------------------------------
    def _build_sender(self, dut):
        """
        Bind sender once during initialization.
        Avoid checking hasattr() every command.
        """

        if hasattr(dut, "send_receive"):
            return self._send_by_send_receive

        if hasattr(dut, "send"):
            return self._send_by_send_recv

        raise AttributeError("DUT connection must provide send_receive() or send() interface")

    def _ensure_connected(self):
        if not hasattr(self.dut, "ensure_connected"):
            return

        ok = self.dut.ensure_connected()

        if ok is False:
            raise ConnectionError("DUT ensure_connected failed")

    def _format_command(self, command: str) -> str:
        if not self.command_suffix:
            return command

        if command.endswith(self.command_suffix):
            return command

        return command + self.command_suffix

    def _normalize_response(self, response):
        if response is None:
            return ""

        if isinstance(response, bytes):
            return response.decode("utf-8", errors="ignore")

        if isinstance(response, bytearray):
            return bytes(response).decode("utf-8", errors="ignore")

        return response

    def _send_by_send_receive(self, command: str, timeout: float):
        try:
            response = self.dut.send_receive(command, timeout=timeout)
        except TypeError:
            response = self.dut.send_receive(command)

        return self._normalize_response(response)

    def _send_by_send_recv(self, command: str, timeout: float):
        self.dut.send(command)

        if not hasattr(self.dut, "recv"):
            return ""

        try:
            response = self.dut.recv(timeout=timeout)
        except TypeError:
            response = self.dut.recv()

        return self._normalize_response(response)

    # ------------------------------------------------------------------
    # Core command API
    # ------------------------------------------------------------------
    def _cmd(self, command: str, timeout: float | None = None):
        timeout = self.default_timeout if timeout is None else timeout
        command_to_send = self._format_command(command)

        self.logger.info("DUT cmd: %s", command)
        # self._ensure_connected()
        return self._send_command(command_to_send + "\r\n", timeout)

    def command(self, command: str, timeout: float | None = None):
        """
        Generic command API for debug or special commands.
        """
        return self._cmd(command, timeout=timeout)

    # ------------------------------------------------------------------
    # WiFi MP
    # ------------------------------------------------------------------
    def wifi_mp_start(self):
        self._cmd("iwpriv mp_start")
        response = self.dut.recv(timeout=1)
        self.logger.info(response)
        return True

    def wifi_mp_stop(self):
        return self._cmd("iwpriv mp_stop")

    def wifi_set_channel(self, ch: int):
        return self._cmd(f"iwpriv mp_channel {ch}")

    def wifi_set_rate(self, rate: str):
        return self._cmd(f"iwpriv mp_rate {rate}")

    def wifi_set_bandwidth(self, bandwidth: str):
        return self._cmd(f"iwpriv mp_ctx background {bandwidth}")

    def wifi_set_txpower(self, patha: int = 64, pathb: int = 0):
        return self._cmd(f"iwpriv mp_txpower patha={patha},pathb={pathb}")

    def wifi_start_hwtx(self, period: int, length: int, count: int = 0):
        return self._cmd(f"iwpriv mp_hwtx period={period},len={length},count={count}")

    def wifi_stop_hwtx(self):
        return self._cmd("iwpriv mp_ctx stop")

    def wifi_read_thermal(self):
        return self._cmd("iwpriv mp_ther")

    def wifi_set_xcap(self, xcap: int):
        return self._cmd(f"iwpriv mp_phypara xcap={xcap}")

    def wifi_start_arx(self):
        return self._cmd("iwpriv mp_arx start")

    def wifi_stop_arx(self):
        return self._cmd("iwpriv mp_arx stop")

    def wifi_reset_stats(self):
        return self._cmd("iwpriv mp_reset_stats")

    def wifi_get_arx_report(self):
        return self._cmd("iwpriv mp_arx phy")

    # ------------------------------------------------------------------
    # WiFi <-> BLE Switch
    # ------------------------------------------------------------------
    def bt_power_on(self):
        return self._cmd("ATM2=bt_power_on")

    def bt_grant_bt(self):
        return self._cmd("ATM2=gnt_bt,bt")

    def bt_grant_wifi(self):
        return self._cmd("ATM2=gnt_bt,wifi")

    def bt_bridge_open(self):
        return self._cmd("ATM2=bridge")

    def bt_bridge_close(self):
        return self._cmd("ATM2=bridge_close")

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------
    def close(self):
        if hasattr(self.dut, "close"):
            return self.dut.close()

    def info(self):
        if hasattr(self.dut, "info"):
            return self.dut.info()

        return {
            "dut_key": self.dut_key,
            "dut_type": type(self.dut).__name__,
        }
