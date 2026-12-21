# ============================================================
# CROP AUTOMATOR CONTROLLER v1.0
#
# DESIGN:
# - Initialize the shared cultivation controller.
# - Delegate crop management to lib/cultivation/.
# ============================================================

# ============================================================
# Crop Layout (8 Rows × 24 Columns)
#
#    01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24
# A   J  J  A  P  A  A  A  P  A  E  E  A  A  P  A  A  .  O  P  H  .  O  P  H
# B   J  J  F  I  A  P  A  A  A  E  E  P  A  A  A  P  O  Q  O  .  O  Q  O  .
# C   V  A  C  Q  V  O  V  A  P  A  V  O  .  A  V  O  .  O  V  O  P  O  V  H
# D   D  P  I  K  K  Q  O  .  O  .  O  Q  O  P  O  Q  O  P  O  Q  O  .  O  P
# E   .  O  Q  K  K  I  P  O  Q  O  P  O  X  O  .  O  .  O  P  O  P  O  Q  O
# F   H  P  I  I  Q  I  A  P  O  V  O  V  O  Q  O  P  O  Q  O  .  O  V  O  .
# G   V  A  A  P  O  P  A  A  U  O  Q  O  P  O  P  A  V  O  .  O  Q  O  P  A
# H   H  P  A  A  V  M  U  N  L  P  O  .  H  .  A  G  A  P  H  P  O  .  A  B
#
# Legend:
#   A : Sunpetal
#   B : Shadeleaf
#   C : Dewmoss
#   D : Lonethorn
#   E : Packfern
#   F : Twinvine
#   G : Spitebud
#   H : Sunspur
#   I : Glowvine
#   J : Crowncap
#   K : Pondmoss
#   L : Saltbloom
#   M : Brinethorn
#   N : Saltmate
#   O : Grandbloom
#
#   P : Grow Lamp Mk I
#   Q : Sprinkler Mk I
#   U : Dispenser
#   V : Crop Automator
#   . : Empty Cell
#   X : Forbidden Cell
# ============================================================

from storage.core.equipment import get_home_outpost_reference
from cultivation.config import (
    FERTILIZER_ID,
    GROWTH_ACCELERANT_ID,
    STOCK_TARGET,
    STOCK_REPLENISH_THRESHOLD,
    ACCELERANT_DURATION_HOURS,
    ACCELERANT_SPEED_MULTIPLIER,
    FERTILIZER_DURATION_HOURS,
    OUTPUT_TRANSFER_THRESHOLD,
    POLL_INTERVAL,
)
from cultivation.controller import CropAutomatorController


# ============================================================
# CROP LAYOUT
# ============================================================

PLANT_LAYOUT = {
    # A
    "A1": "J", "A2": "J", "A3": "A", "A5": "A",
    "A6": "A", "A7": "A", "A9": "A", "A10": "E",
    "A11": "E", "A12": "A", "A13": "A", "A15": "A",
    "A16": "A", "A18": "O", "A20": "H", "A22": "O",
    "A24": "H",

    # B
    "B1": "J", "B2": "J", "B3": "F", "B4": "I",
    "B5": "A", "B7": "A", "B8": "A", "B9": "A",
    "B10": "E", "B11": "E", "B13": "A", "B14": "A",
    "B15": "A", "B17": "O", "B19": "O", "B21": "O",
    "B23": "O",

    # C
    "C2": "A", "C3": "C", "C6": "O", "C8": "A",
    "C10": "A", "C12": "O", "C14": "A", "C16": "O",
    "C18": "O", "C20": "O", "C22": "O", "C24": "H",

    # D
    "D1": "D", "D3": "I", "D4": "K", "D5": "K",
    "D7": "O", "D9": "O", "D11": "O", "D13": "O",
    "D15": "O", "D17": "O", "D19": "O", "D21": "O",
    "D23": "O",

    # E
    "E2": "O", "E4": "K", "E5": "K", "E6": "I",
    "E8": "O", "E10": "O", "E12": "O", "E14": "O",
    "E16": "O", "E18": "O", "E20": "O", "E22": "O",
    "E24": "O",

    # F
    "F1": "H", "F3": "I", "F4": "I", "F6": "I",
    "F7": "A", "F9": "O", "F11": "O", "F13": "O",
    "F15": "O", "F17": "O", "F19": "O", "F21": "O",
    "F23": "O",

    # G
    "G2": "A", "G3": "A", "G5": "O", "G7": "A",
    "G8": "A", "G10": "O", "G12": "O", "G14": "O",
    "G16": "A", "G18": "O", "G20": "O", "G22": "O",
    "G24": "A",

    # H
    "H1": "H", "H3": "A", "H4": "A", "H6": "M",
    "H8": "N", "H9": "L", "H11": "O", "H13": "H",
    "H15": "A", "H16": "G", "H17": "A", "H19": "H",
    "H21": "O", "H23": "A", "H24": "B",
}


# ============================================================
# CROP CONFIGURATION
# ============================================================

CROP_CONFIG = {
    "A": {"name": "Sunpetal", "seed_id": "seed_sunpetal", "growth_hours": 12},
    "B": {"name": "Shadeleaf", "seed_id": "seed_shadeleaf", "growth_hours": 12},
    "C": {"name": "Dewmoss", "seed_id": "seed_dewmoss", "growth_hours": 12},
    "D": {"name": "Lonethorn", "seed_id": "seed_lonethorn", "growth_hours": 24},
    "E": {"name": "Packfern", "seed_id": "seed_packfern", "growth_hours": 24},
    "F": {"name": "Twinvine", "seed_id": "seed_twinvine", "growth_hours": 24},
    "G": {"name": "Spitebud", "seed_id": "seed_spitebud", "growth_hours": 24},
    "H": {"name": "Sunspur", "seed_id": "seed_sunspur", "growth_hours": 24},
    "I": {"name": "Glowvine", "seed_id": "seed_glowvine", "growth_hours": 48},
    "J": {"name": "Crowncap", "seed_id": "seed_crowncap", "growth_hours": 48},
    "K": {"name": "Pondmoss", "seed_id": "seed_pondmoss", "growth_hours": 48},
    "L": {"name": "Saltbloom", "seed_id": "seed_saltbloom", "growth_hours": 72},
    "M": {"name": "Brinethorn", "seed_id": "seed_brinethorn", "growth_hours": 72},
    "N": {"name": "Saltmate", "seed_id": "seed_saltmate", "growth_hours": 72},
    "O": {"name": "Grandbloom", "seed_id": "seed_grandbloom", "growth_hours": 72},
}


# ============================================================
# STARTUP
# ============================================================

def main():
    try:
        outpost = get_home_outpost_reference()

        if outpost is None:
            raise RuntimeError("Home outpost unavailable")

        controller = CropAutomatorController(
            machine=self,
            outpost=outpost,
            plant_layout=PLANT_LAYOUT,
            crop_config=CROP_CONFIG,
            fertilizer_id=FERTILIZER_ID,
            accelerant_id=GROWTH_ACCELERANT_ID,
            stock_target=STOCK_TARGET,
            replenish_threshold=STOCK_REPLENISH_THRESHOLD,
            output_transfer_threshold=OUTPUT_TRANSFER_THRESHOLD,
            poll_interval=POLL_INTERVAL,
            accelerant_duration_hours=ACCELERANT_DURATION_HOURS,
            accelerant_speed_multiplier=ACCELERANT_SPEED_MULTIPLIER,
            fertilizer_duration_hours=FERTILIZER_DURATION_HOURS,
            sleep_fn=sleep,
            log_fn=print
        )

        controller.run()

    except Exception as error:
        print("[CROP AUTOMATOR] FATAL ERROR: " + str(error))


main()
