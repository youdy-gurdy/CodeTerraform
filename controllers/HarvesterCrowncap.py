
# HARVESTER PLANTER CROWNCAP v1.0
# Continuously monitor target sectors, fertilize immature crops,
# harvest mature crops and replant.

# ============================================================
# CONFIGURATION
# ============================================================

MODE = "both"  # "plant", "harvest", "both"

SEED_ID = "seed_crowncap"

FERTILIZER_ID = "fertilizer"
FERTILIZER_DOSES = 6

TARGET_SECTORS = [
    "A11",
    "B11",
    "B12",
    "A12",
    "A13",
    "B13",
    "B14",
    "A14",
    "A15",
    "B15",
    "C11",
    "D11",
    "D12",
    "C12",
    "C13",
    "D13",
    "D14",
    "C14",
    "C15",
    "D15",
]

COOL_AT_HEAT = 85
COOL_TO_HEAT = 55

MAX_RETRIES = 20
MAX_HARVEST_PASSES = 10

POLL_INTERVAL = 1


# ============================================================
# RUNTIME STATE
# ============================================================

# Fertilizer doses already applied during this script execution.
# The count is kept per sector so interrupted applications can resume.
FERTILIZER_DOSES_DONE = {}

# Sectors where fertilizer was unavailable.
# Avoid repeatedly attempting the same failed operation.
FERTILIZER_BLOCKED_SECTORS = []


# ============================================================
# LOGGING
# ============================================================

def log(message):
    print("[HARVESTER] " + str(message))


# ============================================================
# SECTOR UTILITIES
# ============================================================

def sector_to_coords(sector):
    row_text = ""
    col_text = ""

    for char in sector:
        if char.isalpha():
            if col_text:
                raise ValueError("Invalid sector: " + sector)
            row_text += char.upper()
        elif char.isdigit():
            col_text += char
        else:
            raise ValueError("Invalid sector: " + sector)

    if not row_text or not col_text:
        raise ValueError("Invalid sector: " + sector)

    row = 0

    for char in row_text:
        row = row * 26 + ord(char) - ord("A") + 1

    col = int(col_text)

    if col < 1:
        raise ValueError("Invalid sector: " + sector)

    return row, col


def coords_to_sector(row, col):
    row_text = ""

    while row > 0:
        row -= 1
        row_text = chr(ord("A") + row % 26) + row_text
        row //= 26

    return row_text + str(col)


def validate_targets():
    if MODE not in ["plant", "harvest", "both"]:
        raise ValueError("Invalid MODE: " + MODE)

    if MODE in ["plant", "both"] and not SEED_ID:
        raise ValueError("SEED_ID is empty.")

    if not TARGET_SECTORS:
        raise ValueError("No target sectors configured.")

    seen = []

    for sector in TARGET_SECTORS:
        sector_to_coords(sector)

        if sector in seen:
            raise ValueError("Duplicate target sector: " + sector)

        seen.append(sector)


# ============================================================
# CELL INSPECTION
# ============================================================

def inspect_cell(sector):
    try:
        cell = self.cell(sector)

        if cell is None:
            log("ERROR: No cell returned for " + sector)
            return False, None

        return True, cell

    except Exception as error:
        log(
            "ERROR: Cell inspection failed at " +
            sector + ": " + str(error)
        )
        return False, None


def is_empty_cell(cell):
    return not cell.plant and cell.status == "empty"


def is_mature_cell(cell):
    return bool(cell.plant) and cell.status == "mature"


def has_immature_plant(cell):
    return bool(cell.plant) and not is_mature_cell(cell)


# ============================================================
# HEAT MANAGEMENT
# ============================================================

def cool_down():
    heat = self.get_heat()

    if heat < COOL_AT_HEAT:
        return

    while self.get_heat() > COOL_TO_HEAT:
        sleep(1)


def prepare_action():
    if self.get_heat() >= COOL_AT_HEAT:
        cool_down()


# ============================================================
# ACTION EXECUTION
# ============================================================

def execute_action(action, action_name):
    retries = 0

    while retries < MAX_RETRIES:
        prepare_action()

        result = action()

        if result is None:
            log("ERROR: " + action_name + " returned no result.")
            return None

        status = result.status

        if status in ["ok", "already_here"]:
            return result

        if status == "overheated":
            cool_down()
            retries += 1
            continue

        if status == "moving" or status == "busy":
            sleep(1)
            retries += 1
            continue

        log(
            "ERROR: " + action_name +
            " failed: " + str(status)
        )
        return result

    log("ERROR: " + action_name + " retry limit reached.")
    return None


# ============================================================
# MOVEMENT
# ============================================================

def move_to(destination):
    target_row, target_col = sector_to_coords(destination)

    while True:
        current = self.get_position()

        if current == destination:
            return True

        current_row, current_col = sector_to_coords(current)

        if current_row < target_row:
            next_sector = coords_to_sector(
                current_row + 1, current_col
            )
        elif current_row > target_row:
            next_sector = coords_to_sector(
                current_row - 1, current_col
            )
        elif current_col < target_col:
            next_sector = coords_to_sector(
                current_row, current_col + 1
            )
        else:
            next_sector = coords_to_sector(
                current_row, current_col - 1
            )

        result = execute_action(
            lambda: self.move(next_sector),
            "MOVE"
        )

        if result is None:
            return False

        if result.status not in ["ok", "already_here"]:
            log("ERROR: Movement failed at " + next_sector)
            return False


# ============================================================
# SEED HANDLING
# ============================================================

def load_seed():
    held = self.get_held()

    if held == SEED_ID:
        return True

    if held:
        log("ERROR: Holding another item: " + str(held))
        return False

    retries = 0

    while retries < MAX_RETRIES:
        prepare_action()

        result = self.load_seed(SEED_ID)

        if result is None:
            log("ERROR: Seed loading returned no result.")
            return False

        status = result.status

        if status == "ok":
            if self.get_held() == SEED_ID:
                return True

            log("ERROR: Seed loading verification failed.")
            return False

        if status == "overheated":
            cool_down()
            retries += 1
            continue

        if status == "moving" or status == "busy":
            sleep(1)
            retries += 1
            continue

        log("ERROR: Seed loading failed: " + str(status))
        return False

    log("ERROR: Seed loading retry limit reached.")
    return False


# ============================================================
# FERTILIZING
# ============================================================

def fertilize_at(sector):
    if sector in FERTILIZER_BLOCKED_SECTORS:
        return "no_dose"

    doses_done = FERTILIZER_DOSES_DONE.get(sector, 0)

    if doses_done >= FERTILIZER_DOSES:
        return "fertilized"

    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not has_immature_plant(cell):
        return "not_ready"

    if not move_to(sector):
        log("ERROR: Could not reach fertilizing sector " + sector)
        return "failed"

    # Recheck after movement.
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not has_immature_plant(cell):
        return "not_ready"

    while doses_done < FERTILIZER_DOSES:
        prepare_action()

        result = self.fertilize(FERTILIZER_ID)

        if result is None:
            log("ERROR: FERTILIZE returned no result.")
            return "failed"

        status = result.status

        if status == "ok":
            doses_done += 1
            FERTILIZER_DOSES_DONE[sector] = doses_done

            log(
                "Fertilized " + sector +
                " (" + str(doses_done) +
                "/" + str(FERTILIZER_DOSES) + ")"
            )
            continue

        if status == "already_mature":
            log("Fertilizing skipped: already mature at " + sector)
            return "not_ready"

        if status == "no_dose":
            log("FERTILIZER OUT OF STOCK at " + sector)
            FERTILIZER_BLOCKED_SECTORS.append(sector)
            return "no_dose"

        if status == "overheated":
            cool_down()
            continue

        if status == "moving" or status == "busy":
            sleep(1)
            continue

        log(
            "ERROR: Fertilizing failed at " +
            sector + ": " + str(status)
        )
        return "failed"

    log(
        "Fertilizing completed at " + sector +
        ": " + str(FERTILIZER_DOSES) + " doses"
    )

    return "fertilized"


# ============================================================
# PLANTING
# ============================================================

def plant_at(sector):
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not is_empty_cell(cell):
        return "skipped"

    if not move_to(sector):
        log("ERROR: Could not reach planting sector " + sector)
        return "failed"

    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not is_empty_cell(cell):
        return "skipped"

    if not load_seed():
        return "failed"

    result = execute_action(
        lambda: self.plant(SEED_ID),
        "PLANT"
    )

    if result is None:
        return "failed"

    status = result.status

    if status == "ok":
        # A new plant needs its own fertilizer doses.
        FERTILIZER_DOSES_DONE.pop(sector, None)

        if sector in FERTILIZER_BLOCKED_SECTORS:
            FERTILIZER_BLOCKED_SECTORS.remove(sector)

        log("Planted " + SEED_ID + " at " + sector)
        return "planted"

    if status == "not_empty":
        return "skipped"

    log("ERROR: Planting failed at " + sector + ": " + str(status))
    return "failed"


# ============================================================
# HARVESTING
# ============================================================

def harvest_at(sector):
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not is_mature_cell(cell):
        return "not_ready"

    if not move_to(sector):
        log("ERROR: Could not reach harvesting sector " + sector)
        return "failed"

    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not is_mature_cell(cell):
        return "not_ready"

    passes = 0

    while passes < MAX_HARVEST_PASSES:
        success, cell = inspect_cell(sector)

        if not success:
            return "failed"

        if not is_mature_cell(cell):
            return "harvested"

        result = execute_action(
            lambda: self.harvest(),
            "HARVEST"
        )

        if result is None:
            return "failed"

        status = result.status

        if status == "ok":
            log("Harvested at " + sector)
            return "harvested"

        if status == "partial":
            passes += 1
            continue

        if status == "no_plant":
            log("ERROR: No plant found at " + sector)
            return "failed"

        if status == "not_mature":
            return "not_ready"

        if status == "no_forage":
            return "empty"

        if status == "inventory_full":
            log("ERROR: Inventory full at " + sector)
            return "failed"

        log(
            "ERROR: Harvesting failed at " +
            sector + ": " + str(status)
        )
        return "failed"

    log("ERROR: Harvest pass limit reached at " + sector)
    return "partial"


# ============================================================
# SECTOR PROCESSING
# ============================================================

def process_sector(sector):
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    # Harvest mature crops.
    if MODE in ["harvest", "both"] and is_mature_cell(cell):
        result = harvest_at(sector)

        if result == "failed":
            return "failed"

        success, cell = inspect_cell(sector)

        if not success:
            return "failed"

        # Replant only after the harvested cell becomes empty.
        if MODE in ["plant", "both"] and is_empty_cell(cell):
            FERTILIZER_DOSES_DONE.pop(sector, None)

            if sector in FERTILIZER_BLOCKED_SECTORS:
                FERTILIZER_BLOCKED_SECTORS.remove(sector)

            return plant_at(sector)

        return result

    # Fertilize existing immature plants.
    if MODE in ["plant", "both"] and has_immature_plant(cell):
        return fertilize_at(sector)

    # Plant empty cells.
    if MODE in ["plant", "both"] and is_empty_cell(cell):
        return plant_at(sector)

    return "waiting"


# ============================================================
# MAIN
# ============================================================

def main():
    try:
        validate_targets()
    except Exception as error:
        log("CONFIGURATION ERROR: " + str(error))
        return

    log("Started. Mode=" + MODE + ", Seed=" + SEED_ID)
    log("Fertilizer: " + FERTILIZER_ID)
    log("Fertilizer doses per plant: " + str(FERTILIZER_DOSES))
    log("Monitoring sectors: " + str(TARGET_SECTORS))

    while True:
        for sector in TARGET_SECTORS:
            process_sector(sector)

        sleep(POLL_INTERVAL)


main()
