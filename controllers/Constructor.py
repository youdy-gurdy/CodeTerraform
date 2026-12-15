# ==========================================
# CONSTRUCTION CONTROLLER v1.2
# Pioneer construction with explicit material sources
# ==========================================

from construction.controller import run as run_construction


OUTPOST_ID = "outpost_home"

MATERIAL_SOURCE_OUTPOST_IDS = [
    "outpost_home",
    "outpost_8",
    "outpost_10",
]

EXCLUDED_BLUEPRINT_IDS = [
    # "blueprint_id_1",
    # "blueprint_id_2",
]


def run(pioneer, outpost_id=OUTPOST_ID):

    return run_construction(
        pioneer,
        outpost_id,
        MATERIAL_SOURCE_OUTPOST_IDS,
        EXCLUDED_BLUEPRINT_IDS
    )


run(self)