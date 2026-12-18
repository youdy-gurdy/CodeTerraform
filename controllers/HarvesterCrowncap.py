
# HARVESTER PLANTER v2.0
# Continuously monitor target sectors, harvest mature crops and replant.
#
# Immediately after planting, apply fertilizer repeatedly until its
# remaining duration covers the estimated time until maturity.
# Existing immature crops are topped up when their fertilizer duration
# is insufficient.

# ============================================================
# CONFIGURATION
# ============================================================

MODE = "both"  # "plant", "harvest", "both"

SEED_ID = "seed_crowncap"

FERTILIZER_ID = "fertilizer"

# Crowncap maturity duration in game hours.
GROWTH_DURATION_HOURS = 48.0

# Small tolerance to avoid unnecessary fertilizer applications.
FERTILIZER_TIME_TOLERANCE = 0.05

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
    "C15",
    "D15",
    "D14",
    "C14",
    "C13",
    "D13",
    "D12",
    "C12",
    "C11",
    "D11",
]

COOL_AT_HEAT = 85
COOL_TO_HEAT = 55

MAX_RETRIES = 20
MAX_HARVEST_PASSES = 10

POLL_INTERVAL = 1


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
# GROWTH / FERTILIZER CALCULATION
# ============================================================

def get_growth_remaining(cell):
    growth = float(cell.growth)

    if growth < 0:
        growth = 0.0

    if growth > 1:
        growth = 1.0

    remaining = (
        (1.0 - growth) * GROWTH_DURATION_HOURS
    )

    return max(0.0, remaining)


def get_fertilizer_remaining(cell):
    remaining = float(cell.fertilizer_remaining)

    return max(0.0, remaining)


def is_fertilizer_sufficient(cell):
    growth_remaining = get_growth_remaining(cell)
    fertilizer_remaining = get_fertilizer_remaining(cell)

    return (
        fertilizer_remaining + FERTILIZER_TIME_TOLERANCE
        >= growth_remaining
    )


def log_fertilizer_status(sector, cell):
    growth_remaining = get_growth_remaining(cell)
    fertilizer_remaining = get_fertilizer_remaining(cell)

    log(
        "Fertilizer check " + sector +
        ": growth_remaining=" +
        str(round(growth_remaining, 2)) +
        "h, fertilizer_remaining=" +
        str(round(fertilizer_remaining, 2)) + "h"
    )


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
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not has_immature_plant(cell):
        return "not_ready"

    # Check whether the current fertilizer duration is sufficient.
    log_fertilizer_status(sector, cell)

    if is_fertilizer_sufficient(cell):
        return "covered"

    if not move_to(sector):
        log("ERROR: Could not reach fertilizing sector " + sector)
        return "failed"

    # Recheck after movement.
    success, cell = inspect_cell(sector)

    if not success:
        return "failed"

    if not has_immature_plant(cell):
        return "not_ready"

    retries = 0
    doses_applied = 0

    while True:
        # Recalculate using the latest Cell snapshot.
        growth_remaining = get_growth_remaining(cell)
        fertilizer_remaining = get_fertilizer_remaining(cell)

        if (
            fertilizer_remaining + FERTILIZER_TIME_TOLERANCE
            >= growth_remaining
        ):
            log(
                "Fertilizing complete at " + sector +
                ": doses=" + str(doses_applied) +
                ", fertilizer_remaining=" +
                str(round(fertilizer_remaining, 2)) +
                "h, growth_remaining=" +
                str(round(growth_remaining, 2)) + "h"
            )
            if doses_applied > 0:
                return "fertilized"
            return "covered"

        log(
            "Fertilizer needed at " + sector +
            ": short by " +
            str(round(
                growth_remaining - fertilizer_remaining, 2
            )) + "h"
        )

        prepare_action()

        result = self.fertilize(FERTILIZER_ID)

        if result is None:
            log("ERROR: FERTILIZE returned no result.")
            return "failed"

        status = result.status

        if status == "ok":
            doses_applied += 1
            log(
                "Fertilizer applied at " + sector +
                " (" + str(doses_applied) + " doses this visit)"
            )

            # Refresh the snapshot after every dose.
            success, cell = inspect_cell(sector)

            if not success:
                return "failed"

            if not has_immature_plant(cell):
                return "not_ready"

            log_fertilizer_status(sector, cell)

            # A successful application should extend the duration.
            retries = 0
            continue

        if status == "already_mature":
            log("Fertilizing skipped: already mature at " + sector)
            return "not_ready"

        if status == "no_dose":
            log(
                "FERTILIZER OUT OF STOCK at " + sector +
                "; applied " + str(doses_applied) +
                " dose(s). Will retry on a later visit."
            )
            return "no_dose"

        if status == "overheated":
            cool_down()
            retries += 1

            if retries >= MAX_RETRIES:
                log("ERROR: Fertilizing retry limit reached at " + sector)
                return "failed"

            continue

        if status == "moving" or status == "busy":
            sleep(1)
            retries += 1

            if retries >= MAX_RETRIES:
                log("ERROR: Fertilizing retry limit reached at " + sector)
                return "failed"

            continue

        log(
            "ERROR: Fertilizing failed at " +
            sector + ": " + str(status)
        )
        return "failed"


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
        log("Planted " + SEED_ID + " at " + sector)

        # Apply the full required fertilizer coverage immediately,
        # before moving to the next sector.
        fertilizer_result = fertilize_at(sector)

        if fertilizer_result == "no_dose":
            log(
                "WARNING: Initial fertilizing incomplete at " +
                sector + "; will retry on a later visit."
            )
        elif fertilizer_result == "failed":
            log(
                "WARNING: Initial fertilizing failed at " +
                sector + "; will retry on a later visit."
            )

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
            return plant_at(sector)

        return result

    # Fertilize existing immature plants only when necessary.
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
    log(
        "Growth duration: " +
        str(GROWTH_DURATION_HOURS) + " hours"
    )
    log("Monitoring sectors: " + str(TARGET_SECTORS))

    while True:
        for sector in TARGET_SECTORS:
            process_sector(sector)

        sleep(POLL_INTERVAL)


main()
