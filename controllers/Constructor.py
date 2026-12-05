# ==========================================
# CONSTRUCTION CONTROLLER v1.0
# Pioneer construction with route, material and battery management
# ==========================================

from construction.controller import run as run_construction


OUTPOST_ID = "outpost_4"


def run(pioneer, outpost_id=OUTPOST_ID):

    return run_construction(
        pioneer,
        outpost_id
    )


run(self)