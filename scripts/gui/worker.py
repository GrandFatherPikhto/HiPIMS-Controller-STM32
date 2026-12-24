"""Background serial worker: queue, buffering, priority Stop and async connect.

All serial I/O runs in this QThread. The GUI only enqueues commands and
receives Qt signals; one request is in flight at a time and STATUS/background
GET are coalesced so they cannot pile up.
"""

from __future__ import annotations

import queue
import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

from hipims.link import HipimsLink, LinkError, autodetect_port
from hipims.sim import LoopbackLink, SimHipims

PRIO_URGENT = 0
PRIO_USER = 10
PRIO_APPLY = 20
PRIO_BG_GET = 85
PRIO_STATUS = 90
PRIO_STOP = -100


class LinkWorker(QThread):
    connected = pyqtSignal(str, object, object)   # port, state, regs
    connectFailed = pyqtSignal(str)
    disconnected = pyqtSignal()
    linkLost = pyqtSignal(str)
    stateUpdated = pyqtSignal(object)
    regsUpdated = pyqtSignal(object, object, str)  # state, regs, context
    applyFinished = pyqtSignal(int, object, str, bool)  # batch, succeeded, error, cancelled
    modeFinished = pyqtSignal(int, object)  # requested mode, state or None if stale/failed
    commandRejected = pyqtSignal(str)
    log = pyqtSignal(str)

    def __init__(self, parent=None, *, link_factory=None, detector=None) -> None:
        super().__init__(parent)
        self._link_factory = link_factory
        self._detector = detector or autodetect_port
        self._queue: queue.PriorityQueue = queue.PriorityQueue()
        self._lock = threading.Lock()
        self._seq = 0
        self._epoch = 0
        self._link = None
        self._link_alive = False
        self._status_pending = False
        self._get_pending = False
        self._batches: dict[int, dict] = {}
        self._next_batch = 1
        self._stopping = False
        self._start_pending = False

    # --- thread-safe API (called from the GUI thread) -----------------------
    def _enqueue_locked(self, priority: int, command: tuple) -> None:
        self._seq += 1
        self._queue.put((priority, self._seq, command))

    def _enqueue(self, priority: int, command: tuple) -> None:
        with self._lock:
            self._enqueue_locked(priority, command)

    def request_connect(self, port: str) -> None:
        with self._lock:
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
            self._enqueue_locked(PRIO_USER, ("connect", port))

    def request_disconnect(self) -> None:
        with self._lock:
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
            self._enqueue_locked(PRIO_URGENT, ("disconnect",))

    def request_stop(self) -> None:
        with self._lock:
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
            self._enqueue_locked(PRIO_URGENT, ("mode", 0, None))

    def request_mode(self, mode: int) -> bool:
        mode = int(mode)
        with self._lock:
            if mode == 0:
                self._epoch += 1
                self._start_pending = False
                self._cancel_batches_locked()
                self._enqueue_locked(PRIO_URGENT, ("mode", 0, None))
                return True
            if not self._link_alive or self._start_pending:
                return False
            self._start_pending = True
            self._enqueue_locked(PRIO_USER, ("mode", mode, self._epoch))
            return True

    def request_reset(self) -> bool:
        with self._lock:
            if not self._link_alive:
                return False
            self._enqueue_locked(PRIO_USER, ("reset", self._epoch))
            return True

    def request_status(self) -> None:
        with self._lock:
            if not self._link_alive or self._status_pending:
                return
            self._status_pending = True
            self._enqueue_locked(PRIO_STATUS, ("status",))

    def request_get(self, context: str = "manual", *, background: bool = False) -> None:
        with self._lock:
            if background:
                if not self._link_alive or self._get_pending:
                    return
                self._get_pending = True
                self._enqueue_locked(PRIO_BG_GET, ("get", context, True))
            else:
                self._enqueue_locked(PRIO_USER, ("get", context, False))

    def request_apply(self, items: list[tuple[int, int]]) -> int:
        with self._lock:
            batch_id = self._next_batch
            self._next_batch += 1
            self._batches[batch_id] = {
                "remaining": len(items),
                "succeeded": [],
                "failed": None,
                "error": None,
                "cancelled": False,
                "aborted": False,
            }
            epoch = self._epoch
            for addr, value in items:
                self._enqueue_locked(PRIO_APPLY,
                                     ("set", batch_id, int(addr), int(value), epoch))
        return batch_id

    def shutdown(self) -> None:
        self._stopping = True
        self._enqueue(PRIO_STOP, ("__stop__",))

    def _cancel_batches_locked(self) -> None:
        for batch in self._batches.values():
            batch["cancelled"] = True

    # --- worker loop ---------------------------------------------------------
    def run(self) -> None:
        while True:
            _prio, _seq, cmd = self._queue.get()
            if cmd[0] == "__stop__":
                break
            try:
                self._dispatch(cmd)
            except Exception as exc:  # keep the worker alive on unexpected data
                self.log.emit(f"Ошибка фонового потока: {exc}")
        self._close_link()

    def _open_link(self, port: str):
        if self._link_factory is not None:
            link = self._link_factory(port)
            return link, getattr(link, "port", port) or port
        if port.upper() == "SIM":
            return LoopbackLink(SimHipims()), "SIM"
        if port.strip().upper() in ("", "AUTO"):
            found = self._detector()
            if not found:
                raise LinkError("автоопределение: контроллер не найден")
            return HipimsLink(found), found
        return HipimsLink(port), port

    def _dispatch(self, cmd: tuple) -> None:
        kind = cmd[0]
        if kind == "connect":
            self._do_connect(cmd[1])
        elif kind == "disconnect":
            self._do_disconnect()
        elif kind == "status":
            self._do_status()
        elif kind == "get":
            self._do_get(cmd[1], cmd[2])
        elif kind == "mode":
            self._do_mode(cmd[1], cmd[2])
        elif kind == "reset":
            self._do_reset(cmd[1])
        elif kind == "set":
            self._do_set(cmd[1], cmd[2], cmd[3], cmd[4])

    def _do_connect(self, port: str) -> None:
        self._close_link()
        with self._lock:
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
            self._link_alive = False
            self._status_pending = False
            self._get_pending = False
        link = None
        try:
            link, resolved = self._open_link(port)
            state, regs = link.get()
        except Exception as exc:
            if link is not None:
                try:
                    link.close()
                except Exception:
                    pass
            self.connectFailed.emit(str(exc))
            return
        with self._lock:
            self._link = link
            self._link_alive = True
        self.connected.emit(resolved, state, regs)

    def _close_link(self) -> None:
        link = self._link
        self._link = None
        if link is not None:
            try:
                link.close()
            except Exception:
                pass

    def _do_disconnect(self) -> None:
        self._close_link()
        with self._lock:
            self._link_alive = False
            self._status_pending = False
            self._get_pending = False
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
        self.disconnected.emit()

    def _do_status(self) -> None:
        link = self._link
        try:
            if link is None:
                return
            state = link.status()
        except Exception as exc:
            self._handle_error(exc)
        else:
            self.stateUpdated.emit(state)
        finally:
            with self._lock:
                self._status_pending = False

    def _do_get(self, context: str, _background: bool) -> None:
        link = self._link
        try:
            if link is None:
                return
            state, regs = link.get()
        except Exception as exc:
            self._handle_error(exc)
        else:
            self.regsUpdated.emit(state, regs, context)
        finally:
            with self._lock:
                self._get_pending = False

    def _do_mode(self, mode: int, epoch: int | None) -> None:
        link = self._link
        if link is None:
            if mode != 0:
                with self._lock:
                    self._start_pending = False
            self.modeFinished.emit(mode, None)
            return
        with self._lock:
            stale = mode != 0 and epoch != self._epoch
            if stale:
                self._start_pending = False
        if stale:
            self.modeFinished.emit(mode, None)
            return
        try:
            state = link.mode(mode)
        except Exception as exc:
            self._handle_error(exc)
            if mode != 0:
                with self._lock:
                    self._start_pending = False
            self.modeFinished.emit(mode, None)
            return
        with self._lock:
            stale = mode != 0 and epoch != self._epoch
            if mode != 0:
                self._start_pending = False
        if stale:
            self.modeFinished.emit(mode, None)
            return
        self.modeFinished.emit(mode, state)
        self.stateUpdated.emit(state)

    def _do_reset(self, epoch: int) -> None:
        link = self._link
        if link is None:
            return
        with self._lock:
            if epoch != self._epoch:
                return
        try:
            state = link.reset_fault()
        except Exception as exc:
            self._handle_error(exc)
            return
        with self._lock:
            if epoch != self._epoch:
                return
        self.stateUpdated.emit(state)

    def _do_set(self, batch_id: int, addr: int, value: int, epoch: int) -> None:
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None:
                return
            skip = (epoch != self._epoch or batch["cancelled"] or
                    batch["aborted"] or not self._link_alive)
        if skip:
            self._finish_batch_item(batch_id)
            return
        link = self._link
        try:
            link.set_register(addr, value)
        except Exception as exc:
            desync = isinstance(exc, LinkError) and getattr(link, "desynced", False)
            with self._lock:
                batch = self._batches.get(batch_id)
                if batch is not None and batch["failed"] is None:
                    batch["failed"] = (addr, value)
                    batch["error"] = str(exc)
                    batch["aborted"] = True
            if desync:
                self._lose_link(str(exc))
            else:
                self.commandRejected.emit(f"SET {addr}: {exc}")
            self._finish_batch_item(batch_id)
            return
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is not None:
                batch["succeeded"].append((addr, value))
        self._finish_batch_item(batch_id)

    def _finish_batch_item(self, batch_id: int) -> None:
        payload = None
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None:
                return
            batch["remaining"] -= 1
            if batch["remaining"] <= 0:
                payload = (
                    batch_id,
                    list(batch["succeeded"]),
                    batch["error"] or "",
                    bool(batch["cancelled"]),
                )
                del self._batches[batch_id]
        if payload is not None:
            self.applyFinished.emit(*payload)

    def _handle_error(self, exc: Exception) -> None:
        link = self._link
        if isinstance(exc, LinkError) and getattr(link, "desynced", False):
            self._lose_link(str(exc))
        else:
            self.commandRejected.emit(str(exc))

    def _lose_link(self, message: str) -> None:
        self._close_link()
        with self._lock:
            self._link_alive = False
            self._status_pending = False
            self._get_pending = False
            self._epoch += 1
            self._start_pending = False
            self._cancel_batches_locked()
        self.linkLost.emit(message)
