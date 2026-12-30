# ==========================================
# BIO LAB
# ==========================================

from bio_exchange.lab.controller import run


POLL_INTERVAL = 5
RESULT_TIMEOUT = 120


run(
    self,
    POLL_INTERVAL,
    RESULT_TIMEOUT,
)