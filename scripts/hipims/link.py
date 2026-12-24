"""Serial link to the HiPIMS controller (request/response over UART)."""

from __future__ import annotations

import time
from typing import Optional

import serial  # pyserial
import serial.tools.list_ports

from .protocol import (
    DATA,
    ERR,
    GET,
    MODE,
    OK,
    PING,
    RESET,
    SET,
    STATE,
    STATUS,
    build_frame,
    pack_mode,
    pack_set,
    parse_data,
    parse_state,
    FrameParser,
)

ERR_MESSAGES = {1: "FORMAT", 2: "RANGE", 3: "UNKNOWN"}


class LinkError(RuntimeError):
    pass


class HipimsLink:
    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 1.0) -> None:
        self._port = port
        self._ser = serial.Serial(
            port=port, baudrate=baudrate, bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
        )
        self._parser = FrameParser()

    @property
    def port(self) -> str:
        return self._port

    def close(self) -> None:
        self._ser.close()

    def _request(self, frame_type: int, payload: bytes = b"") -> tuple[int, bytes]:
        self._ser.reset_input_buffer()
        self._ser.write(build_frame(frame_type, payload))
        self._ser.flush()
        deadline = time.monotonic() + (self._ser.timeout or 1.0) * 3
        while time.monotonic() < deadline:
            waiting = self._ser.in_waiting or 1
            data = self._ser.read(waiting)
            if data:
                for ftype, fpayload in self._parser.feed(data):
                    return ftype, fpayload
            else:
                time.sleep(0.005)
        raise LinkError(f"no reply for type {frame_type:#04x}")

    def ping(self) -> bool:
        ftype, _ = self._request(GET if False else 0x01)  # PING
        return ftype == OK

    def get(self) -> tuple[dict, dict[int, int]]:
        ftype, payload = self._request(GET)
        if ftype != DATA:
            raise LinkError(f"unexpected GET reply {ftype:#04x}")
        return parse_data(payload)

    def set_register(self, addr: int, value: int) -> None:
        ftype, payload = self._request(SET, pack_set(addr, value))
        if ftype == OK:
            return
        if ftype == ERR and len(payload) >= 2:
            code = payload[1]
            raise LinkError(f"SET {addr} rejected: {ERR_MESSAGES.get(code, code)}")
        raise LinkError(f"unexpected SET reply {ftype:#04x}")

    def mode(self, value: int) -> dict:
        ftype, payload = self._request(MODE, pack_mode(value))
        if ftype != STATE:
            raise LinkError(f"unexpected MODE reply {ftype:#04x}")
        return parse_state(payload)

    def reset_fault(self) -> dict:
        ftype, payload = self._request(RESET)
        if ftype != STATE:
            raise LinkError(f"unexpected RESET reply {ftype:#04x}")
        return parse_state(payload)

    def status(self) -> dict:
        ftype, payload = self._request(STATUS)
        if ftype != STATE:
            raise LinkError(f"unexpected STATUS reply {ftype:#04x}")
        return parse_state(payload)


def list_serial_ports() -> list[str]:
    return [info.device for info in serial.tools.list_ports.comports()]


def autodetect_port(timeout: float = 0.2) -> Optional[str]:
    """Find the HiPIMS controller by sending PING over each COM port.

    USB serial adapters are probed first; non-controller devices simply get a
    short 5-byte PING frame and are closed again. Returns None when nothing
    answers with a CRC-valid OK(PING)."""
    # Only USB serial adapters (vid present): probing legacy/virtual COM ports
    # can block on a driver for a long time and is not where the controller is.
    ports = [info for info in serial.tools.list_ports.comports() if info.vid is not None]
    ports.sort(key=lambda info: 0 if any(k in (info.description or "").lower()
                                         for k in ("ch340", "cp210", "ftdi", "stm", "usb")) else 1)
    ping = build_frame(PING)
    for info in ports:
        try:
            with serial.Serial(info.device, 115200, timeout=timeout) as ser:
                ser.reset_input_buffer()
                ser.write(ping)
                ser.flush()
                parser = FrameParser()
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    data = ser.read(ser.in_waiting or 1)
                    if not data:
                        continue
                    for ftype, payload in parser.feed(data):
                        if ftype == OK and payload == bytes((PING,)):
                            return info.device
        except (serial.SerialException, OSError):
            continue
    return None
