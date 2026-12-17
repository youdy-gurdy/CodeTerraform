# ==========================================
# ORE COLLECTOR
# ==========================================

from collection.ore import run


OUTPOST_ID = "outpost_17"

DRILL_TARGETS = (
    ("iron_ore", "mining_drill_heavy_4"),
    ("silicon", "mining_drill_heavy_1"),
    ("titanium", "mining_drill_heavy_2"),
    ("cobalt", "mining_drill_heavy_3"),
    ("rare_earth", "mining_drill_heavy_5"),
    ("neutronium", "mining_drill_heavy_6"),
)

run(self, OUTPOST_ID, DRILL_TARGETS)
