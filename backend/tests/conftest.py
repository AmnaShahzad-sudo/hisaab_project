import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
SAMPLES = BACKEND.parent / "data" / "samples"

# use a throwaway data folder so tests never touch data/hisaab.db
os.environ["HISAAB_DATA_DIR"] = tempfile.mkdtemp(prefix="hisaab-test-")
os.environ["HISAAB_WARMUP"] = "0"  # tests use a fake model, never Ollama
sys.path.insert(0, str(BACKEND))


@pytest.fixture
def sample():
    def read(name):
        return (SAMPLES / name).read_bytes()
    return read


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    import main
    return TestClient(main.app)
