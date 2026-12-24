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
    FrameParser,
    build_frame,
    pack_mode,
    pack_set,
    parse_data,
    parse_state,
)

ERR_MESSAGES = {1: "FORMAT", 2: "RANGE", 3: "UNKNOWN"}


class LinkError(RuntimeError):
    pass


class HipimsLink:
    """Strict request/response link: one request until its reply.

    The parser and the input buffer are reset before every request; replies
    are matched by type and by the echoed command type (OK/ERR). A timeout or
    serial error marks the link desynchronised and requires a fresh connection,
    so a late reply can never be taken for the result of the next request.
    """

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        timeout: float = 0.6,
        *,
        ser=None,
    ) -> None:
        self._port = port
        self._timeout = timeout
        self._desynced = False
        self._parser = FrameParser()
        if ser is None:
            self._ser = serial.Serial(
                port=port,
                baudrate=baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=min(0.05, timeout),
                write_timeout=timeout,
            )
        else:
            self._ser = ser

    @property
    def port(self) -> str:
        return self._port

    @property
    def desynced(self) -> bool:
        return self._desynced

    def close(self) -> None:
        try:
            self._ser.close()
        except Exception:
            pass

    def _request(
        self,
        frame_type: int,
        payload: bytes = b"",
        accept: tuple[int, ...] = (),
    ) -> tuple[int, bytes]:
        if self._desynced:
            raise LinkError("link desynchronised: reconnect required")
        try:
            self._parser.reset()
            self._ser.reset_input_buffer()
            self._ser.write(build_frame(frame_type, payload))
            self._ser.flush()
            deadline = time.monotonic() + self._timeout
            while time.monotonic() < deadline:
                waiting = self._ser.in_waiting or 1
                data = self._ser.read(waiting)
                if not data:
                    time.sleep(0.002)
                    continue
                for ftype, fpayload in self._parser.feed(data):
                    if ftype not in accept:
                        continue
                    if ftype in (OK, ERR):
                        # OK/ERR always echo the command type; ignore stale
                        # replies addressed to another command.
                        if not fpayload or fpayload[0] != frame_type:
                            continue
                    return ftype, fpayload
            self._desynced = True
            raise LinkError(f"no reply for type {frame_type:#04x}")
        except LinkError:
            raise
        except (serial.SerialException, OSError) as exc:
            self._desynced = True
            raise LinkError(f"serial error: {exc}") from exc

    @staticmethod
    def _err_code(payload: bytes) -> int:
        return payload[1] if len(payload) > 1 else 0

    def ping(self) -> bool:
        try:
            ftype, payload = self._request(PING, accept=(OK, ERR))
        except LinkError:
            return False
        return ftype == OK and len(payload) >= 1 and payload[0] == PING

    def get(self) -> tuple[dict, dict[int, int]]:
        ftype, payload = self._request(GET, accept=(DATA, ERR))
        if ftype == ERR:
            raise LinkError(f"GET rejected: {ERR_MESSAGES.get(self._err_code(payload), '?')}")
        if ftype != DATA:
            raise LinkError(f"unexpected GET reply {ftype:#04x}")
        try:
            return parse_data(payload)
        except ValueError as exc:
            raise LinkError(f"bad GET payload: {exc}") from exc

    def set_register(self, addr: int, value: int) -> None:
        ftype, payload = self._request(SET, pack_set(addr, value), accept=(OK, ERR))
        if ftype == OK:
            if not payload or payload[0] != SET:
                raise LinkError("SET OK without echo")
            return
        raise LinkError(f"SET {addr} rejected: {ERR_MESSAGES.get(self._err_code(payload), self._err_code(payload))}")

    def mode(self, value: int) -> dict:
        ftype, payload = self._request(MODE, pack_mode(value), accept=(STATE, ERR))
        if ftype == ERR:
            raise LinkError(f"MODE {value} rejected: {ERR_MESSAGES.get(self._err_code(payload), '?')}")
        try:
            return parse_state(payload)
        except ValueError as exc:
            raise LinkError(f"bad MODE reply: {exc}") from exc

    def reset_fault(self) -> dict:
        ftype, payload = self._request(RESET, accept=(STATE, ERR))
        if ftype == ERR:
            raise LinkError(f"RESET rejected: {ERR_MESSAGES.get(self._err_code(payload), '?')}")
        try:
            return parse_state(payload)
        except ValueError as exc:
            raise LinkError(f"bad RESET reply: {exc}") from exc

    def status(self) -> dict:
        ftype, payload = self._request(STATUS, accept=(STATE, ERR))
        if ftype == ERR:
            raise LinkError(f"STATUS rejected: {ERR_MESSAGES.get(self._err_code(payload), '?')}")
        try:
            return parse_state(payload)
        except ValueError as exc:
            raise LinkError(f"bad STATUS reply: {exc}") from exc


def list_serial_ports() -> list[str]:
    return [info.device for info in serial.tools.list_ports.comports()]


def autodetect_port(timeout: float = 0.2) -> Optional[str]:
    """Find the HiPIMS controller by sending PING over each USB COM port.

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
            with serial.Serial(info.device, 115200, timeout=min(0.05, timeout),
                               write_timeout=timeout) as ser:
                ser.reset_input_buffer()
                ser.write(ping)
                ser.flush()
                parser = FrameParser()
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    data = ser.read(ser.in_waiting or 1)
                    if not data:
                        time.sleep(0.002)
                        continue
                    for ftype, payload in parser.feed(data):
                        if ftype == OK and payload == bytes((PING,)):
                            return info.device
        except (serial.SerialException, OSError):
            continue
    return None
