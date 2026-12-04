# ==========================================
# CONSTRUCTION CONTROLLER v1.0
# Pioneer construction with route, material and battery management
# ==========================================

from construction.controller import run as run_construction


REFERENCE_X = 0
REFERENCE_Y = 0

OUTPOST_ID = "outpost_4"


def run(pioneer, outpost_id=OUTPOST_ID):

    return run_construction(
        pioneer,
        outpost_id,
        REFERENCE_X,
        REFERENCE_Y
    )