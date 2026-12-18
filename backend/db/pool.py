"""Tiny bounded psycopg connection pool for the chat/history writer. Autocommit connections; explicit transactions
via `with conn.transaction()`. A dead connection (Neon closes idle ones) is discarded and replaced once."""
from __future__ import annotations

import queue
import threading
from contextlib import contextmanager
from typing import Callable

import psycopg


class PoolExhausted(RuntimeError):
    pass


class BoundedPool:
    def __init__(self, connect: Callable, size: int = 5, acquire_timeout_s: float = 10.0):
        self._connect, self._size, self._timeout = connect, size, acquire_timeout_s
        self._idle: queue.LifoQueue = queue.LifoQueue()
        self._made, self._lock = 0, threading.Lock()

    def _acquire(self):
        try:
            return self._idle.get_nowait()
        except queue.Empty:
            pass
        with self._lock:
            if self._made < self._size:
                self._made += 1
                try:
                    return self._connect()
                except Exception:
                    self._made -= 1
                    raise
        try:
            return self._idle.get(timeout=self._timeout)
        except queue.Empty:
            raise PoolExhausted() from None

    def _discard(self, conn) -> None:
        try:
            conn.close()
        except Exception:
            pass
        with self._lock:
            self._made -= 1

    @contextmanager
    def connection(self):
        conn = self._acquire()
        if conn.closed:
            self._discard(conn)
            conn = self._acquire()
        try:
            yield conn
        except psycopg.OperationalError:
            self._discard(conn)
            raise
        except BaseException:
            self._idle.put(conn)
            raise
        else:
            self._idle.put(conn)

    def close(self) -> None:
        while True:
            try:
                self._idle.get_nowait().close()
            except queue.Empty:
                break
            except Exception:
                pass
