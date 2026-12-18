# -----------------------------------------------------------------------------
# Author: Jameson-Liao
# Platform: <j-utp>
# Date:    2025-06-24
# Description: fputp<jplatform>Jameson所有，未经许可请勿转载或用于商业用途。
# -----------------------------------------------------------------------------

__version__ = "2026.03.17.A0"
__Author__ = "Jameson.Liao"

import ctypes
import sys
import os
import traceback
import socket
import argparse
import win32event
import win32api
import winerror

if False:
    import csv

import yaml
from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox

# from src.lic import license_check
from src.libs.common import resource_path
from src.ui.login import LoginForm
from src.ui.main_window import MainWindow
from src.ui.ask_question import initialize_ask_question


mutex = win32event.CreateMutex(
    None,
    False,
    "Global\\Main"
)


if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
    print('system is runnig, exit')
    sys.exit()


def global_exception_handler(exc_type, exc_value, exc_traceback):
    error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    QMessageBox.critical(None, "Critical", f"Script Error:\n{error_msg}")
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


sys.excepthook = global_exception_handler


def show_license_error_and_exit():
    app = QApplication(sys.argv)
    QMessageBox.critical(None, "授权失败", "This PC is not authorized")
    sys.exit()


def load_yaml_config(product):
    print(product)
    relative_path = r"src/station_config/{0}/cell_layout.yaml".format(product)
    path = resource_path(relative_path)
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data


def parse_args(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--agent", action="store_true", help="Start GUI without login dialog (for automation)")
    p.add_argument("--product", help="Product name, e.g. abc (case-insensitive)")
    p.add_argument("--station", help="Station name, e.g. ST01")
    p.add_argument("--operator", help="Operator/user id")
    p.add_argument("--minimized", action="store_true", help="Show window minimized")
    p.add_argument("--no-hide-console", action="store_true", help="Do not hide console window (Windows)")
    return p.parse_args(argv)


def validate_host_or_exit(station_config, station: str):
    hostname = socket.gethostname()
    allow_host = station_config.get("allow_host", [])
    if allow_host and hostname not in allow_host:
        error_msg = f"Current machine name cannot allow to test station {station}"
        QMessageBox.critical(None, "Critical", f"Script Error:\n{error_msg}")
        sys.exit(0)


def hide_console_window_if_any():
    whnd = ctypes.windll.kernel32.GetConsoleWindow()
    if whnd != 0:
        ctypes.windll.user32.ShowWindow(whnd, 0)
        ctypes.windll.kernel32.CloseHandle(whnd)


class ConfirmCloseMainWindow(MainWindow):
    """Main window with explicit exit confirmation."""

    def closeEvent(self, event):
        reply = QMessageBox.question(
            self,
            "确认关闭软件",
            "确定要关闭测试软件吗？\n\n"
            "关闭软件可能会中断正在进行的测试。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if reply == QMessageBox.Yes:
            event.accept()
        else:
            event.ignore()


def main(argv):
    args = parse_args(argv)

    if os.name == "nt" and (not args.no_hide_console) and (not args.agent):
        hide_console_window_if_any()

    app = QApplication(sys.argv)
    initialize_ask_question()

    if args.agent:
        for k in ("product", "station", "operator"):
            if not getattr(args, k):
                raise SystemExit(f"--agent requires --{k}")

        product = args.product.strip().lower()
        station = args.station.strip()
        operator = args.operator.strip()
    else:
        login = LoginForm()
        if login.exec_() != QDialog.Accepted:
            return 0
        operator = login.username
        product = login.product.lower()
        station = login.station
    try:
        layout_config = load_yaml_config(product)
    except FileNotFoundError:
        QMessageBox.critical(
            None,
            "Critical",
            f"Script Error:\nConfig not found for product '{product}'.",
        )
        return 2

    if station not in layout_config:
        QMessageBox.critical(
            None,
            "Critical",
            f"Script Error:\nStation '{station}' not found in product '{product}' config.",
        )
        return 2

    station_config = layout_config[station]
    validate_host_or_exit(station_config, station)

    # window = MainWindow(station_config, operator=operator)
    window = ConfirmCloseMainWindow(station_config, operator=operator)
    window.setMinimumWidth(1080)

    cells = station_config.get("layout")[0] * station_config.get("layout")[0]
    if args.minimized:
        window.showMinimized()
    else:
        window.showMaximized() if cells > 20 else window.show()

    if args.agent:
        print(f"[READY] product={product} station={station} operator={operator}")
        sys.stdout.flush()

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
