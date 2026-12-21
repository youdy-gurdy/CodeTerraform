# ==========================================
# BIO SPECIMEN COLLECTOR
# ==========================================

from bio_exchange.specimen_collector import run


POLL_INTERVAL = 2


run(
    self,
    POLL_INTERVAL,
)