"""Test environment: one throw-away data directory shared by every test module.

``app.db`` builds its engine at import time, so the data directory must be configured before
any test module imports the application. conftest.py is loaded first.
"""

import atexit
import os
import shutil
import tempfile

TEST_DATA = tempfile.mkdtemp(prefix="jaildocs-tests-")
os.environ["JAILDOCS_DATA_DIR"] = TEST_DATA
os.environ["JAILDOCS_TEST_MODE"] = "1"
atexit.register(shutil.rmtree, TEST_DATA, ignore_errors=True)
