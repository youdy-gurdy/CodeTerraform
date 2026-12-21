# ==========================================
# BIO LUMINIZER
# ==========================================

from bio_exchange.processors.luminizer import run


POLL_INTERVAL = 5


run(
    self,
    POLL_INTERVAL,
)