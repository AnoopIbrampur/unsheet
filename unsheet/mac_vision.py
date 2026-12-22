"""Local Apple Vision bridge. No uploads, recording caches, or shell expansion."""

from contextlib import contextmanager
from functools import lru_cache
import json
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile

from .providers import ProviderError

MODEL = "apple-vision"
SOURCE = Path(__file__).with_name("vision.swift")


@lru_cache(maxsize=1)
def available():
    if sys.platform != "darwin" or not SOURCE.is_file():
        return False
    try:
        return subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@lru_cache(maxsize=1)
def _build():
    # Private process-lifetime directory. Never load executables from the data directory.
    directory = tempfile.TemporaryDirectory(prefix="unsheet-vision-")
    binary = Path(directory.name) / "read"
    try:
        subprocess.run(["/usr/bin/swiftc", str(SOURCE), "-o", str(binary)],
                       check=True, capture_output=True, timeout=90)
    except (OSError, subprocess.SubprocessError) as exc:
        directory.cleanup()
        raise ProviderError("Apple Vision could not start. Check the Mac developer tools or choose Qwen.") from exc
    return directory, binary


@contextmanager
def reader():
    if not available():
        raise ProviderError("This device does not support the Apple Vision reader.")
    directory, binary = _build()
    try:
        with subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process, selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)

            def read(image, *, enlarge=False):
                if enlarge:
                    image = "zoom:" + image
                process.stdin.write(image.encode("ascii") + b"\n")
                process.stdin.flush()
                if not selector.select(timeout=60):
                    raise ProviderError("Text recognition timed out. Try a single frame or choose Qwen.")
                output = process.stdout.readline(2_500_000)
                if not output.endswith(b"\n"):
                    raise ProviderError("Apple Vision did not finish. Try a smaller recording.")
                lines = json.loads(output)
                return lines if isinstance(lines, list) else []

            try:
                yield read
            finally:
                process.stdin.close()
                if process.poll() is None:
                    process.terminate()
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ProviderError("Apple Vision is unavailable. Try a single frame or choose Qwen.") from exc
