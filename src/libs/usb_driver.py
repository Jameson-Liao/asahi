import threading
import time

import pywinusb.hid as hid


class HIDCommandModule:

    def __init__(
        self,
        vendor_id,
        product_id,
        path=None,
        timeout=1.0,
        idle_time=0.1
    ):
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.target_path = path
        self.timeout = timeout
        self.idle_time = idle_time
        self.report_size = 64
        self.device = None
        self.running = False
        self.last_error = None

        self._response = None
        self._event = threading.Event()
        self._reconnect_fail_count = 0
        self._degraded = False

    # ---------------------------------------------------------
    # device select/open
    # ---------------------------------------------------------

    def _select_device(self, devices):

        if not devices:
            return None
        if self.target_path:
            matches = [
                d
                for d in devices
                if self.target_path in getattr(d, "device_path", "")
            ]
            if len(matches) == 1:
                return matches[0]
            if len(matches) == 0:
                raise IOError(
                    f"No HID device matched path fragment "
                    f"'{self.target_path}' "
                    f"(VID={hex(self.vendor_id)}, PID={hex(self.product_id)})"
                )
            detail = "\n".join(
                getattr(d, "device_path", "")
                for d in matches
            )

            raise IOError(
                f"Ambiguous path fragment '{self.target_path}', "
                f"matched {len(matches)} devices:\n{detail}"
            )

        return devices[0]

    def _open_selected_device(self):

        devices = hid.HidDeviceFilter(
            vendor_id=self.vendor_id,
            product_id=self.product_id
        ).get_devices()

        if not devices:
            raise IOError(
                f"No HID device found with "
                f"VID={hex(self.vendor_id)}, "
                f"PID={hex(self.product_id)}"
            )
        dev = self._select_device(devices)
        if dev is None:
            raise IOError("No HID device selected.")

        if self.device is not None:

            try:
                self.device.close()
                time.sleep(0.1)
            except Exception:
                pass
            self.device = None
        dev.open()
        dev.set_raw_data_handler(self._read_handler)
        self.device = dev
        out_reports = self.device.find_output_reports()

        if out_reports:
            self.report_size = len(
                out_reports[0].get_raw_data()
            )

    # ---------------------------------------------------------
    # public api
    # ---------------------------------------------------------

    def connect(self):
        try:
            self._open_selected_device()
            self.running = True
            self.last_error = None
            self._reconnect_fail_count = 0
            self._degraded = False
            print("Device connected.")
            return True
        except Exception as e:

            self.running = False
            self.last_error = str(e)
            print(f"Connection failed: {e}")
            return False

    def reconnect(
        self,
        base_interval=0.2,
        max_interval=2.0,
        degrade_after=4.0,
        max_retry=4
    ):
        retry = 0
        while retry < max_retry:

            try:
                self._open_selected_device()

                self.running = True
                self.last_error = None

                self._reconnect_fail_count = 0
                self._degraded = False

                print("Device reconnected.")

                return True

            except Exception as e:

                self.last_error = str(e)

                retry += 1
                self._reconnect_fail_count += 1

                if self._reconnect_fail_count >= degrade_after:
                    self._degraded = True

                if retry >= max_retry:

                    self.running = False

                    return False

                wait_s = min(
                    max_interval,
                    base_interval *
                    (2 ** min(self._reconnect_fail_count, 6))
                )
                time.sleep(wait_s)

        self.running = False

        return False

    def disconnect(self):
        self.running = False
        if self.device:
            try:
                self.device.close()
                print("Device disconnected.")
            except Exception as e:
                print(f"Error on disconnect: {e}")
            self.device = None

    def is_connected(self):
        try:
            return (
                self.running
                and self.device is not None
                and self.device.is_plugged()
            )
        except Exception:
            return False

    def send_and_receive(self, data, idle_factor=1):

        if not self.running or self.device is None:
            return None

        self._event.clear()
        self._response = None

        try:
            out_reports = self.device.find_output_reports()
            if not out_reports:
                return None
            out_report = out_reports[0]
            for item in out_reports:
                if item.report_id == 0x3F:
                    out_report = item
                    break
            report_size = len(
                out_report.get_raw_data()
            )
            buffer = list(data)
            if len(buffer) < report_size:
                buffer.extend(
                    [0x00] * (report_size - len(buffer))
                )
            elif len(buffer) > report_size:
                buffer = buffer[:report_size]
            out_report.set_raw_data(buffer)
            out_report.send()
            if self.idle_time > 0:
                time.sleep(self.idle_time * idle_factor)
            if self._event.wait(self.timeout):
                return self._response
            return None
        except Exception as e:
            self.last_error = str(e)
            return None

    # ---------------------------------------------------------
    # callback
    # ---------------------------------------------------------
    def _read_handler(self, data):
        self._response = data
        self._event.set()

    # ---------------------------------------------------------
    # helper
    # ---------------------------------------------------------

    def get_last_error(self):
        return self.last_error

    def is_degraded(self):
        return self._degraded

    def get_reconnect_fail_count(self):
        return self._reconnect_fail_count
