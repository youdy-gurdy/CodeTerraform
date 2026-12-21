
# ==========================================
# BIO CASTER
# ==========================================

from bio_exchange.processors.bio_caster import run


POLL_INTERVAL = 5


run(
    self,
    POLL_INTERVAL,
)
