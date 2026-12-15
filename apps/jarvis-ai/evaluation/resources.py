"""Small Windows RAM sampler. No monitoring service or additional dependency."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import os
from threading import Event, Thread

GIB = 1024 ** 3
MODEL_WORKER_NAMES = ('llama-server.exe', 'ollama_llama_server.exe', 'runner.exe')


def ollama_process_ids(entries):
    owned = {pid for pid, _, name in entries if name.startswith('ollama')}
    while True:
        descendants = owned | {pid for pid, parent, _ in entries if parent in owned}
        if descendants == owned:
            return owned
        owned = descendants


class MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in (
            'total_physical', 'available_physical', 'total_page_file',
            'available_page_file', 'total_virtual', 'available_virtual', 'extended_virtual',
        )
    ]


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
        ('heap', ctypes.c_size_t), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
        ('parent_pid', wintypes.DWORD), ('priority', wintypes.LONG),
        ('flags', wintypes.DWORD), ('name', wintypes.WCHAR * 260),
    ]


class ProcessMemory(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('page_faults', wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            'peak_working_set', 'working_set', 'peak_paged_pool', 'paged_pool',
            'peak_nonpaged_pool', 'nonpaged_pool', 'page_file', 'peak_page_file', 'private_bytes',
        )
    ]


def memory_snapshot() -> dict:
    if os.name != 'nt':
        raise RuntimeError('This benchmark requires Windows RAM measurements')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise RuntimeError('RAM measurement failed')
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise RuntimeError('Process inventory failed')
    entries = []
    try:
        entry = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
        found = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            entries.append((entry.pid, entry.parent_pid, entry.name.lower()))
            found = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    # Current Ollama workers are named llama-server.exe, not ollama.exe.
    # Include the descendant tree, without counting unrelated llama.cpp servers.
    owned = ollama_process_ids(entries)
    working_set = private_bytes = count = unreadable = runners = 0
    for pid, _, name in entries:
        if pid not in owned:
            continue
        process = kernel.OpenProcess(0x1000 | 0x0010, False, pid)
        if process:
            try:
                memory = ProcessMemory(size=ctypes.sizeof(ProcessMemory))
                if psapi.GetProcessMemoryInfo(process, ctypes.byref(memory), memory.size):
                    working_set += memory.working_set
                    private_bytes += memory.private_bytes
                    count += 1
                    runners += int(name in MODEL_WORKER_NAMES)
                else:
                    unreadable += 1
            finally:
                kernel.CloseHandle(process)
        elif ctypes.get_last_error() != 87:  # Process exited after the snapshot.
            unreadable += 1
    return {
        'total_physical_bytes': status.total_physical,
        'available_physical_bytes': status.available_physical,
        'ollama_working_set_bytes': working_set, 'ollama_private_bytes': private_bytes,
        'ollama_process_count': count, 'runner_process_count': runners,
        'unreadable_processes': unreadable,
    }


@contextmanager
def sample_memory(reserve_bytes: int):
    measurements = {'samples': [], 'unsafe': False, 'errors': 0}
    stop = Event()

    def collect():
        while not stop.is_set():
            try:
                sample = memory_snapshot()
                measurements['samples'].append(sample)
                if sample['available_physical_bytes'] < reserve_bytes:
                    measurements['unsafe'] = True
            except Exception:
                measurements['errors'] += 1
                measurements['unsafe'] = True
            stop.wait(0.1)

    thread = Thread(target=collect, daemon=True)
    thread.start()
    try:
        yield measurements
    finally:
        stop.set()
        thread.join(timeout=2)


def summarize_memory(measurements: dict) -> dict:
    samples = measurements['samples']
    return {
        'sample_interval_ms': 100, 'samples': len(samples), 'sampler_errors': measurements['errors'],
        'peak_ollama_working_set_bytes': max((s['ollama_working_set_bytes'] for s in samples), default=0),
        'peak_ollama_private_bytes': max((s['ollama_private_bytes'] for s in samples), default=0),
        'minimum_available_physical_bytes': min((s['available_physical_bytes'] for s in samples), default=0),
        'unreadable_processes': sum(s['unreadable_processes'] for s in samples),
        'headroom_breached': measurements['unsafe'],
        'scope': 'Ollama and its descendant workers; working-set sums can double-count shared pages',
    }
