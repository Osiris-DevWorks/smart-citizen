"""Who is connected to Star Citizen's telemetry service (Citizen Guard,
5.0.0). Windows only; every call gives nothing elsewhere.

``telemetry_connections(port)`` reads Windows' own TCP connection table
(``GetExtendedTcpTable``, what ``netstat -ano`` shows), so nothing is hooked
and the game is not touched: the programs whose connections reach the
service's port, and any device on the network connected to it. It also says
whether the service listens on every network interface (Local Services
Access set to External). ``program_path`` names a process's file
(``QueryFullProcessImageNameW``), ``file_signer`` who signed it (PowerShell's
``Get-AuthenticodeSignature``, off the GUI thread, cached by file and time),
and ``close_program`` ends a process the player asked to close.
"""
from __future__ import annotations

import ctypes
import ipaddress
import logging
import os
import socket
import struct
import subprocess
import sys
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

AF_INET, AF_INET6 = 2, 23
TCP_TABLE_OWNER_PID_ALL = 5
MIB_TCP_STATE_LISTEN = 2
MIB_TCP_STATE_ESTAB = 5
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
CREATE_NO_WINDOW = 0x08000000
SIGNER_TIMEOUT_S = 15


@dataclass(frozen=True)
class Connection:
    """One row of the table about the service's port."""
    pid: int
    local: str
    local_port: int
    remote: str
    remote_port: int
    state: int


@dataclass(frozen=True)
class PortView:
    """What the table says about the service now."""
    listening: bool = False           # the game serves the port
    listens_everywhere: bool = False  # on 0.0.0.0 or :: (External)
    server_pid: int = 0
    clients: tuple = ()               # (pid, remote address or "") of each client


def _loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def _rows(family: int) -> list:
    iphlpapi = ctypes.WinDLL("iphlpapi")
    size = wintypes.DWORD(0)
    iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, family,
                                 TCP_TABLE_OWNER_PID_ALL, 0)
    for _attempt in range(3):
        buffer = ctypes.create_string_buffer(size.value + 4096)
        size = wintypes.DWORD(len(buffer))
        result = iphlpapi.GetExtendedTcpTable(buffer, ctypes.byref(size), False, family,
                                              TCP_TABLE_OWNER_PID_ALL, 0)
        if result == 0:
            return _parse(buffer.raw, family)
    return []


def _port(value: int) -> int:
    return socket.ntohs(value & 0xFFFF)


def _parse(raw: bytes, family: int) -> list:
    """The rows of a MIB_TCPTABLE_OWNER_PID (or its IPv6 form)."""
    count = struct.unpack_from("<I", raw, 0)[0]
    rows = []
    if family == AF_INET:
        for index in range(count):
            state, local, lport, remote, rport, pid = struct.unpack_from(
                "<IIIIII", raw, 4 + index * 24)
            rows.append(Connection(pid, socket.inet_ntoa(struct.pack("<I", local)), _port(lport),
                                   socket.inet_ntoa(struct.pack("<I", remote)), _port(rport),
                                   state))
    else:
        for index in range(count):
            base = 4 + index * 56
            local = raw[base:base + 16]
            lport = struct.unpack_from("<I", raw, base + 20)[0]
            remote = raw[base + 24:base + 40]
            rport, state, pid = struct.unpack_from("<III", raw, base + 44)
            rows.append(Connection(pid, socket.inet_ntop(socket.AF_INET6, local), _port(lport),
                                   socket.inet_ntop(socket.AF_INET6, remote), _port(rport),
                                   state))
    return rows


def port_view(rows: list, port: int) -> PortView:
    """What *rows* say about *port*: who serves it, on which interfaces,
    and who is connected to it (a program on this PC by its process, a
    device on the network by its address)."""
    listening = [row for row in rows
                 if row.local_port == port and row.state == MIB_TCP_STATE_LISTEN]
    server_pid = listening[0].pid if listening else 0
    everywhere = any(row.local in ("0.0.0.0", "::") for row in listening)
    clients: list = []
    for row in rows:
        if row.state != MIB_TCP_STATE_ESTAB:
            continue
        if row.remote_port == port and _loopback(row.remote) and row.pid != server_pid:
            clients.append((row.pid, ""))
        elif row.local_port == port and not _loopback(row.remote):
            clients.append((row.pid, row.remote))
    return PortView(bool(listening), everywhere, server_pid, tuple(dict.fromkeys(clients)))


def telemetry_connections(port: int) -> PortView:
    """``port_view`` of Windows' table now; an empty one off Windows or when
    Windows will not say."""
    if sys.platform != "win32":
        return PortView()
    try:
        return port_view(_rows(AF_INET) + _rows(AF_INET6), port)
    except (OSError, struct.error, ValueError) as error:
        logger.info("Citizen Guard: could not read the connection table (%s)", error)
        return PortView()


def program_path(pid: int) -> str:
    """The file a process runs, "" when Windows will not say."""
    if sys.platform != "win32" or pid <= 0:
        return ""
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        return _image_path(kernel32, handle)
    finally:
        kernel32.CloseHandle(handle)


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    return kernel32


def _image_path(kernel32, handle) -> str:
    """The file the process behind *handle* runs, "" when Windows will not say."""
    size = wintypes.DWORD(32768)
    buffer = ctypes.create_unicode_buffer(size.value)
    if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
        return buffer.value
    return ""


def same_file(a: str, b: str) -> bool:
    """Whether two Windows paths name the same file (case and slashes aside)."""
    if not a or not b:
        return False
    return a.replace("/", "\\").lower() == b.replace("/", "\\").lower()


_signers: dict = {}


def file_signer(path: str) -> str:
    """Who signed *path*, when the signature is valid: its certificate's
    subject name. "" unsigned, not valid or not known. Runs PowerShell,
    so call it off the GUI thread; the answer is kept per file and time."""
    if sys.platform != "win32" or not path:
        return ""
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return ""
    key = (path.lower(), stamp)
    if key in _signers:
        return _signers[key]
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:SC_GUARD_FILE; "
              "if ($s.Status -eq 'Valid') { $s.SignerCertificate.GetNameInfo(0, $false) }")
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=SIGNER_TIMEOUT_S,
            creationflags=CREATE_NO_WINDOW, env={**os.environ, "SC_GUARD_FILE": path})
        signer = done.stdout.strip().splitlines()[-1].strip() if done.stdout.strip() else ""
    except (OSError, subprocess.SubprocessError) as error:
        logger.info("Citizen Guard: could not read the signature of %s (%s)", path, error)
        signer = ""
    _signers[key] = signer
    return signer


def close_program(pid: int, path: str, kernel32=None) -> bool:
    """End process *pid*, which the player asked for, but only while it still
    runs *path*. The PID comes from the last look at the connection table, and
    by the time the player says Yes that program may have ended and Windows
    may have given its PID to another one: the file is checked on the same
    handle that ends it, so the check and the end are about one process.
    True when Windows ended it."""
    if kernel32 is None:
        if sys.platform != "win32":
            return False
        kernel32 = _kernel32()
    if pid <= 0 or pid == os.getpid() or not path:
        return False
    handle = kernel32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION,
                                  False, pid)
    if not handle:
        return False
    try:
        running = _image_path(kernel32, handle)
        if not same_file(running, path):
            logger.info("Citizen Guard: process %s now runs %s, not %s; not closed",
                        pid, running or "an unknown file", path)
            return False
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


def is_game_file(path: str) -> bool:
    return Path(path.replace("\\", "/")).name.lower() == "starcitizen.exe"
