"""Unix time that keeps going through sleep and never jumps when the system clock is corrected."""
import time

_START = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)


def now():
    return _START + time.clock_gettime(time.CLOCK_BOOTTIME)


def slept():
    """Seconds the computer has been suspended. Only differences mean anything."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
