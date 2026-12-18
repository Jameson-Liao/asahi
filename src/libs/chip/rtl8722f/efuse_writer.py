from __future__ import annotations

import re
import time
import logging
from typing import Dict, List, Tuple

_logger = logging.getLogger(__name__)


def _set_logger(logger):
    global _logger

    if logger is not None:
        _logger = logger


def _resolve_dut(connections):
    dut_key = "dut"
    if not isinstance(connections, dict):
        raise TypeError(f"connections must be dict, got {type(connections).__name__}")

    dut = connections.get(dut_key)

    if dut is None:
        raise KeyError(f"connections has no key '{dut_key}'. " f"Available keys: {list(connections.keys())}")
    return dut


def execute_write_commands(connections, logger, commands: List[str]) -> List[str]:
    dut = _resolve_dut(connections)
    outputs = []
    resp = dut.send_receive("iwpriv config_get rmap,11A,6 \r\n", timeout=1)
    logger.info(f"get wifi pre:{resp}")
    for cmd in commands:
        logger.info("EFUSE write cmd: %s", cmd)
        if hasattr(dut, "send_receive"):
            out = dut.send_receive(cmd)
            logger.info("write output: %s", out)
            time.sleep(0.5)
        else:
            raise AttributeError("dut object has no send_receive interface")
        outputs.append("" if out is None else str(out))

    return outputs


def dump_realmap(connections, logger) -> str:
    _set_logger(logger)
    dut = _resolve_dut(connections)
    cmd = "iwpriv config_get realmap\r\n"
    logger.info("EFUSE dump cmd: %s", cmd)
    if hasattr(dut, "send_receive"):
        out = dut.send_receive(cmd)
        time.sleep(2)
    else:
        raise AttributeError("dut object has no send_receive interface")

    if out is None:
        return ""

    if isinstance(out, bytes):
        return out.decode("utf-8", errors="ignore")

    if isinstance(out, bytearray):
        return bytes(out).decode("utf-8", errors="ignore")

    return str(out)


def _parse_realmap(realmap_text: str):
    result = {}
    line_pattern = re.compile(r"0x([0-9A-Fa-f]{3})\s+(.*)")
    byte_pattern = re.compile(r"\b([0-9A-Fa-f]{2})\b")
    _logger.debug(f"current splites:{realmap_text.splitlines()}")
    for line in realmap_text.splitlines():
        _logger.debug(line)
        m = line_pattern.search(line)
        if not m:
            continue

        base_addr = int(m.group(1), 16)
        byte_part = m.group(2)

        bytes_list = byte_pattern.findall(byte_part)

        for i, b in enumerate(bytes_list):
            addr = base_addr + i
            result[addr] = int(b, 16)
    _logger.debug(result)
    return result


def compare_realmap_with_image(
    realmap_text: str,
    image: Dict[int, int],
) -> Tuple[bool, Dict[int, Tuple[int | None, int]]]:
    realmap = _parse_realmap(realmap_text)
    diff: Dict[int, Tuple[int | None, int]] = {}

    for addr, expected in image.items():
        actual = realmap.get(addr)
        if actual != expected:
            diff[addr] = (actual, expected)

    return len(diff) == 0, diff
