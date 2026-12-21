# ==========================================
# GEOTHERMAL DNA SEQUENCER
# ==========================================

from bio_exchange.processors.dna_sequencer import run


POLL_INTERVAL = 5


run(
    self,
    POLL_INTERVAL,
)
