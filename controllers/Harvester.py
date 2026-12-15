# HARVESTER PLANTER v1.1
# Plant seeds and harvest mature crops at configured sectors.

# ============================================================
# CONFIGURATION
# ============================================================

MODE = "both"  # "plant", "harvest", "both"

SEED_ID = "seed_crowncap"

TARGET_SECTORS = [
    "C11",
    "C12",
    "C13",
    "C14",
    "C15",
    "D11",
    "D12",
    "D13",
    "D14",
    "D15",
]

COOL_AT_HEAT = 85
COOL_TO_HEAT = 55

MAX_RETRIES = 20
MAX_HARVEST_PASSES = 10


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
# HEAT MANAGEMENT
# ============================================================

def cool_down():
    if self.get_heat() < COOL_AT_HEAT:
        return

    self.set_status("Cooling down. Heat: " + str(self.get_heat()))

    while self.get_heat() > COOL_TO_HEAT:
        sleep(1)

    self.set_status("Cooling complete.")


def prepare_action():
    if self.get_heat() >= COOL_AT_HEAT:
        cool_down()


# ============================================================
# ACTION RETRY
# ============================================================

def execute_action(action, action_name):
    retries = 0

    while retries < MAX_RETRIES:
        prepare_action()

        result = action()

        if result.status == "ok":
            return result

        if result.status == "already_here":
            return result

        if result.status == "overheated":
            cool_down()
            retries += 1
            continue

        if result.status == "moving" or result.status == "busy":
            sleep(1)
            retries += 1
            continue

        self.set_status(
            action_name + " failed: " + result.status,
            "error"
        )
        return result

    self.set_status(
        action_name + " stopped: retry limit reached.",
        "error"
    )
    return None


# ============================================================
# MOVEMENT
# ============================================================

def move_to(destination):
    target_row, target_col = sector_to_coords(destination)

    while True:
        current = self.get_position()
        current_row, current_col = sector_to_coords(current)

        if current == destination:
            return True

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

        self.set_status(
            "Moving: " + current + " -> " + next_sector
        )

        result = execute_action(
            lambda: self.move(next_sector),
            "Move"
        )

        if result is None:
            return False

        if result.status not in ["ok", "already_here"]:
            return False


# ============================================================
# SEED HANDLING
# ============================================================

def load_seed():
    held = self.get_held()

    if held == SEED_ID:
        return True

    if held:
        self.set_status(
            "Unexpected item in holding slot: " + held,
            "error"
        )
        return False

    self.set_status("Loading seed: " + SEED_ID)

    result = execute_action(
        lambda: self.load_seed(SEED_ID),
        "Load seed"
    )

    if result is None or result.status != "ok":
        return False

    return self.get_held() == SEED_ID


def return_unused_seed():
    held = self.get_held()

    if not held:
        return True

    result = self.store()

    if result.status == "ok":
        return True

    self.set_status(
        "Could not return seed: " + result.status,
        "warn"
    )
    return False


# ============================================================
# PLANTING
# ============================================================

def plant_at(sector):
    if not move_to(sector):
        return "failed"

    if not load_seed():
        return "failed"

    self.set_status("Planting " + SEED_ID + " at " + sector)

    result = execute_action(
        lambda: self.plant(SEED_ID),
        "Plant"
    )

    if result is None:
        return "failed"

    if result.status == "ok":
        return "planted"

    if result.status == "not_empty":
        return "skipped"

    self.set_status(
        "Planting failed at " + sector + ": " + result.status,
        "error"
    )
    return "failed"


# ============================================================
# HARVESTING
# ============================================================

def harvest_at(sector):
    if not move_to(sector):
        return "failed"

    cell = self.cell(sector)

    if cell is None:
        return "failed"

    if not cell.plant:
        return "empty"

    if not cell.plant.mature:
        return "immature"

    total_harvested = 0
    passes = 0

    while passes < MAX_HARVEST_PASSES:
        cell = self.cell(sector)

        if cell is None or not cell.plant:
            break

        if not cell.plant.mature:
            break

        self.set_status(
            "Harvesting " + sector +
            " pass " + str(passes + 1)
        )

        result = execute_action(
            lambda: self.harvest(),
            "Harvest"
        )

        if result is None:
            return "failed"

        if result.status == "ok":
            total_harvested += 1
            return "harvested"

        if result.status == "partial":
            total_harvested += 1
            passes += 1
            continue

        if result.status == "no_forage":
            return "empty"

        if result.status == "no_plant":
            return "harvested"

        self.set_status(
            "Harvest failed at " + sector +
            ": " + result.status,
            "error"
        )
        return "failed"

    if passes >= MAX_HARVEST_PASSES:
        self.set_status(
            "Harvest pass limit reached at " + sector,
            "warn"
        )
        return "partial"

    return "harvested"


# ============================================================
# MAIN
# ============================================================

def main():
    try:
        validate_targets()
    except Exception as error:
        self.set_status(
            "Configuration error: " + str(error),
            "error"
        )
        return

    planted = 0
    harvested = 0
    skipped = 0
    failed = 0

    self.set_status("Harvester operation started.")

    if MODE in ["harvest", "both"]:
        for sector in TARGET_SECTORS:
            result = harvest_at(sector)

            if result == "harvested":
                harvested += 1
            elif result in ["empty", "immature"]:
                skipped += 1
            else:
                failed += 1
                break

    if failed == 0 and MODE in ["plant", "both"]:
        for sector in TARGET_SECTORS:
            result = plant_at(sector)

            if result == "planted":
                planted += 1
            elif result == "skipped":
                skipped += 1
            else:
                failed += 1
                break

    return_unused_seed()

    self.set_status(
        "Finished. Planted: " + str(planted) +
        ", harvested: " + str(harvested) +
        ", skipped: " + str(skipped) +
        ", failed: " + str(failed)
    )


main()
