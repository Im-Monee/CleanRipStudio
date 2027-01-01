"""Keep the computer awake while a job runs. The screen can still turn off."""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager
from typing import Iterator


def system_env() -> dict[str, str]:
    """For programs of the system: the built program has libraries that are not for them."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
        if old := env.get("LD_LIBRARY_PATH_ORIG"):
            env["LD_LIBRARY_PATH"] = old
    return env


@contextmanager
def keep() -> Iterator[None]:
    """Use this in the thread of the job. Where it is not possible, the job runs anyway."""
    if sys.platform == "win32":
        import ctypes
        state = ctypes.windll.kernel32.SetThreadExecutionState
        state(ctypes.c_uint(0x80000001))  # from now on, the system is needed
        try:
            yield
        finally:
            state(ctypes.c_uint(0x80000000))
        return
    try:
        # cat ends with this program, also after a crash, because its input is then closed.
        holder = subprocess.Popen(
            ["systemd-inhibit", "--what=sleep:idle", "--who=CleanRip Studio",
             "--why=A job is running", "--mode=block", "cat"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=system_env())
    except OSError:
        holder = None
    try:
        yield
    finally:
        if holder:
            holder.stdin.close()
            holder.wait()
