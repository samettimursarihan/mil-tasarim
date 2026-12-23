import os
import sys

import pytest

_exit_status = 0


def pytest_sessionfinish(session, exitstatus):
    global _exit_status
    _exit_status = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """cadquery bazı Windows kurulumlarında süreç kapanırken çöküyor (bkz. __main__.exit_process).

    Testler bittikten sonra gerçek pytest çıkış koduyla sonlandırılır.
    """
    if "cadquery" in sys.modules:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_exit_status)
