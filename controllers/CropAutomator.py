# ============================================================
# CROP AUTOMATOR CONTROLLER v1.0
#
# DESIGN:
# - Configure crop layout and growth materials.
# - Initialize the shared cultivation controller.
# - Delegate crop management to lib/cultivation/.
# ============================================================

# ============================================================
# Crop Layout (8 Rows × 24 Columns)
#
#    01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24
# A   J  J  B  A  A  P  A  A  V  O  P  H  .  O  P  H  P  O  .  D  .  O  P  H
# B   J  J  A  P  A  A  I  P  O  Q  O  P  O  Q  O  .  O  Q  O  P  O  Q  O  V
# C   E  E  V  A  F  C  Q  O  .  O  V  O  .  O  V  O  P  O  V  O  .  O  .  H
# D   E  E  A  A  P  A  I  V  O  P  O  Q  O  P  O  Q  O  .  O  Q  O  P  O  P
# E   A  A  P  A  A  A  P  O  Q  O  .  O  X  O  .  O  P  O  P  O  .  O  Q  O
# F   P  A  A  G  A  V  O  .  O  P  O  P  O  Q  O  .  O  Q  O  P  O  P  O  .
# G   H  P  A  A  P  O  Q  O  .  O  Q  O  .  O  P  H  .  O  V  O  Q  O  V  H
# H   V  M  U  L  N  U  O  P  H  V  O  P  H  V  H  .  H  P  H  .  O  P  H  P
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
from cultivation.controller import CropAutomatorController


# ============================================================
# MATERIAL CONFIGURATION
# ============================================================

FERTILIZER_ID = "fertilizer"
GROWTH_ACCELERANT_ID = "growth_accelerant"

STOCK_TARGET = 50
STOCK_REPLENISH_THRESHOLD = 20

ACCELERANT_DURATION_HOURS = 8
ACCELERANT_SPEED_MULTIPLIER = 2
FERTILIZER_DURATION_HOURS = 8

OUTPUT_TRANSFER_THRESHOLD = 10000
POLL_INTERVAL = 1


# ============================================================
# CROP LAYOUT
# ============================================================

PLANT_LAYOUT = {
    # A
    "A1": "J", "A2": "J", "A3": "B", "A4": "A", "A5": "A",
    "A7": "A", "A8": "A", "A10": "O", "A12": "H", "A14": "O",
    "A16": "H", "A18": "O", "A20": "D", "A22": "O", "A24": "H",

    # B
    "B1": "J", "B2": "J", "B3": "A", "B5": "A", "B6": "A",
    "B7": "I", "B9": "O", "B11": "O", "B13": "O", "B15": "O",
    "B17": "O", "B19": "O", "B21": "O", "B23": "O",

    # C
    "C1": "E", "C2": "E", "C4": "A", "C5": "F", "C6": "C",
    "C8": "O", "C10": "O", "C12": "O", "C14": "O", "C16": "O",
    "C18": "O", "C20": "O", "C22": "O", "C24": "H",

    # D
    "D1": "E", "D2": "E", "D3": "A", "D4": "A", "D6": "A",
    "D7": "I", "D9": "O", "D11": "O", "D13": "O", "D15": "O",
    "D17": "O", "D19": "O", "D21": "O", "D23": "O",

    # E
    "E1": "A", "E2": "A", "E4": "A", "E5": "A", "E6": "A",
    "E8": "O", "E10": "O", "E12": "O", "E14": "O", "E16": "O",
    "E18": "O", "E20": "O", "E22": "O", "E24": "O",

    # F
    "F2": "A", "F3": "A", "F4": "G", "F5": "A", "F7": "O",
    "F9": "O", "F11": "O", "F13": "O", "F15": "O", "F17": "O",
    "F19": "O", "F21": "O", "F23": "O",

    # G
    "G1": "H", "G3": "A", "G4": "A", "G6": "O", "G8": "O",
    "G10": "O", "G12": "O", "G14": "O", "G16": "H", "G18": "O",
    "G20": "O", "G22": "O", "G24": "H",

    # H
    "H2": "M", "H4": "L", "H5": "N", "H7": "O", "H9": "H",
    "H11": "O", "H13": "H", "H15": "H", "H17": "H", "H19": "H",
    "H21": "O", "H23": "H",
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
