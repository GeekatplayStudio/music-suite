from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import numpy as np

# Tests never start a real Ollama, even on a computer that has one installed.
os.environ["MUSIC_SUITE_OLLAMA_AUTOSTART"] = "0"

# Tests never touch the songs, sessions and settings of the person running them: some of them
# clear the whole library. Set before anything imports audioqi, which reads it once, and
# always replaced, so an exported AUDIOQI_DATA_DIR is safe too. One folder per process.
_DATA_DIR = tempfile.mkdtemp(prefix="music-suite-tests-")
os.environ["AUDIOQI_DATA_DIR"] = _DATA_DIR
atexit.register(shutil.rmtree, _DATA_DIR, ignore_errors=True)


def pytest_configure() -> None:
    np.random.seed(0)
