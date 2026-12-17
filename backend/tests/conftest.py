import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
SAMPLES = BACKEND.parent / "data" / "samples"

# use a throwaway data folder so tests never touch data/hisaab.db
os.environ["HISAAB_DATA_DIR"] = tempfile.mkdtemp(prefix="hisaab-test-")
os.environ["HISAAB_WARMUP"] = "0"
os.environ["HISAAB_LLM_PROVIDER"] = "openrouter"  # tests never call a real model
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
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
