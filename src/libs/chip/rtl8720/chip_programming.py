import subprocess
import threading
import re
import os
from typing import Optional, Callable, List


class DownloadStatus:
    def __init__(self):
        self.percent: int = 0
        self.status: str = "idle"
        # idle / adding_device / downloading / checking / done / failed

        self.success: Optional[bool] = None
        self.returncode: Optional[int] = None

        self.last_line: str = ""
        self.error_message: str = ""

        self.add_device_returncode: Optional[int] = None
        self.download_returncode: Optional[int] = None

        self.add_device_output: List[str] = []
        self.download_output: List[str] = []

    def is_done(self) -> bool:
        return self.status in ["done", "failed"]


class AmebaPGTool:
    def __init__(self, exe_path: str):
        self.exe_path = exe_path
        self.working_dir = os.path.dirname(exe_path)

    # -----------------------------
    # Command Builder
    # -----------------------------
    def _build_add_device_cmd(self, com_port: str):
        return [self.exe_path, "-add", "device", com_port]

    def _build_download_cmd(self, com_port: str, image: str, hash_verify: int = 1, chip_erase: int = 1):
        cmd = [
            self.exe_path,
            "-download",
            com_port,
            "-set",
            "image",
            image,
            "-set",
            "baudrate",
            "1000000"
        ]

        if hash_verify is not None:
            cmd += ["-set", "hash_verify", str(hash_verify)]

        if chip_erase is not None:
            cmd += ["-set", "chip_erase", str(chip_erase)]

        return cmd

    # -----------------------------
    # Public Blocking API
    # -----------------------------
    def run_download(
        self,
        com_port: str = "COM17",
        image: str = "flash-mp.bin",
        hash_verify: int = 1,
        chip_erase: int = 1,
        auto_add_device: bool = True,
        progress_callback: Optional[Callable[[DownloadStatus], None]] = None,
    ) -> DownloadStatus:
        """
        外部主调用入口：
        1. 自动 add device
        2. 再执行 download
        3. 阻塞直到完成
        """

        status = DownloadStatus()

        try:
            # Step 1: add device
            if auto_add_device:
                status.status = "adding_device"

                add_cmd = self._build_add_device_cmd(com_port)

                add_returncode = self._run_process(
                    cmd=add_cmd,
                    status=status,
                    output_store=status.add_device_output,
                    parser=self._parse_add_device_line,
                    progress_callback=progress_callback,
                )

                status.add_device_returncode = add_returncode

                if add_returncode != 0:
                    status.status = "failed"
                    status.success = False
                    status.error_message = f"Add device failed, returncode={add_returncode}"
                    return status

            # Step 2: download
            status.status = "downloading"
            status.percent = 0

            download_cmd = self._build_download_cmd(
                com_port=com_port, image=image, hash_verify=hash_verify, chip_erase=chip_erase
            )
            print(f"run downlaod command:{download_cmd}")
            download_returncode = self._run_process(
                cmd=download_cmd,
                status=status,
                output_store=status.download_output,
                parser=self._parse_download_line,
                progress_callback=progress_callback,
            )

            status.download_returncode = download_returncode
            status.returncode = download_returncode

            # Final judgment
            if status.success is None:
                status.success = download_returncode == 0

            if status.success:
                status.status = "done"
                if status.percent < 100:
                    status.percent = 100
            else:
                status.status = "failed"
                if not status.error_message:
                    status.error_message = f"Download failed, returncode={download_returncode}"

            return status

        except Exception as ex:
            status.status = "failed"
            status.success = False
            status.error_message = str(ex)
            return status

    # -----------------------------
    # Public Async API
    # -----------------------------
    def run_download_async(
        self,
        com_port: str = "COM17",
        image: str = "flash-mp.bin",
        hash_verify: int = 1,
        chip_erase: int = 1,
        auto_add_device: bool = True,
        progress_callback: Optional[Callable[[DownloadStatus], None]] = None,
    ) -> DownloadStatus:
        """
        异步执行。
        外部立即拿到 status 对象。
        可以轮询 status，也可以用 callback。
        """

        status = DownloadStatus()
        status.status = "idle"

        def _worker():
            result = self.run_download(
                com_port=com_port,
                image=image,
                hash_verify=hash_verify,
                chip_erase=chip_erase,
                auto_add_device=auto_add_device,
                progress_callback=progress_callback,
            )

            # 把 result 内容复制到外部持有的 status 对象
            status.percent = result.percent
            status.status = result.status
            status.success = result.success
            status.returncode = result.returncode
            status.last_line = result.last_line
            status.error_message = result.error_message
            status.add_device_returncode = result.add_device_returncode
            status.download_returncode = result.download_returncode
            status.add_device_output = result.add_device_output
            status.download_output = result.download_output

        status.status = "running"

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        return status

    # -----------------------------
    # Process Runner
    # -----------------------------
    def _run_process(
        self,
        cmd: list,
        status: DownloadStatus,
        output_store: List[str],
        parser: Callable[[str, DownloadStatus], None],
        progress_callback: Optional[Callable[[DownloadStatus], None]] = None,
    ) -> int:
        """
        统一执行外部 exe，并实时解析输出。
        """

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            cwd=self.working_dir if self.working_dir else None,
            bufsize=1,
            universal_newlines=True,
            encoding="utf-8",
            errors="ignore",
        )

        if process.stdout is not None:
            for line in iter(process.stdout.readline, ""):
                if not line:
                    break

                line = line.strip()
                if not line:
                    continue

                status.last_line = line
                output_store.append(line)

                parser(line, status)

                if progress_callback:
                    progress_callback(status)

        process.wait()

        return process.returncode

    # -----------------------------
    # Parser: Add Device
    # -----------------------------
    def _parse_add_device_line(self, line: str, status: DownloadStatus):
        """
        解析 add device 输出。
        """

        if "Device added" in line:
            status.last_line = line

        elif "created" in line:
            status.last_line = line

        elif "already existing" in line:
            status.last_line = line

        elif "Fail" in line or "ERROR" in line or "Error" in line:
            status.success = False
            status.status = "failed"
            status.error_message = line

    # -----------------------------
    # Parser: Download
    # -----------------------------
    def _parse_download_line(self, line: str, status: DownloadStatus):
        """
        解析 download 输出。
        """

        # Example:
        # Downloading --- %12
        m = re.search(r"Downloading\s+---\s+%(\d+)", line)
        if m:
            status.percent = int(m.group(1))
            status.status = "downloading"
            return

        if "Start Download" in line:
            status.status = "downloading"
            return

        if "Hash checking" in line:
            status.status = "checking"
            return

        if "Hash verification: Pass" in line:
            status.success = True
            return

        if "WORKER complete" in line:
            status.status = "done"
            status.success = True
            status.percent = 100
            return

        if "End Download" in line:
            if status.success is None:
                # 有些版本不会打印 WORKER complete
                # 先不强制成功，最后根据 returncode 判断
                pass
            return

        # 明确失败信息
        fail_keywords = ["Fail", "ERROR", "Error", "timed out", "timeout", "PING: fail", "Err:", "failed"]

        for keyword in fail_keywords:
            if keyword in line:
                status.success = False
                status.status = "failed"
                status.error_message = line
                return
