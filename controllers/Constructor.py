# ==========================================
# CONSTRUCTION CONTROLLER v1.1
# Pioneer construction with configurable blueprint exclusions
# ==========================================

from construction.controller import run as run_construction


OUTPOST_ID = "outpost_4"

EXCLUDED_BLUEPRINT_IDS = [
    # "blueprint_id_1",
    # "blueprint_id_2",
]


def run(pioneer, outpost_id=OUTPOST_ID):

    return run_construction(
        pioneer,
        outpost_id,
        EXCLUDED_BLUEPRINT_IDS
    )


run(self)
