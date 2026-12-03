import os

import pytest

from clinforma.paths import demo_data_path, vocab_path


def pytest_collection_modifyitems(config, items):
    have_demo = demo_data_path().exists() and vocab_path().exists()
    live = os.environ.get("CLINFORMA_LIVE") == "1"
    skip_demo = pytest.mark.skip(reason="demo data not built: run bash scripts/build_demo_data.sh")
    skip_live = pytest.mark.skip(reason="live LLM test: set CLINFORMA_LIVE=1")
    for item in items:
        if "demo_data" in item.keywords and not have_demo:
            item.add_marker(skip_demo)
        if "live" in item.keywords and not live:
            item.add_marker(skip_live)
