# ==========================================
# CROP AUTOMATOR ASSIGNMENT v1.0
# Discover Crop Automators and assign crop cells
# ==========================================


def log_message(log_fn, message):
    log_fn("[CROP AUTOMATOR] " + str(message))


def sector_to_coords(sector):
    row = ord(sector[0].upper()) - ord("A")
    col = int(sector[1:]) - 1
    return row, col


def get_distance(first, second):
    first_row, first_col = sector_to_coords(first)
    second_row, second_col = sector_to_coords(second)
    return abs(first_row - second_row) + abs(first_col - second_col)


def is_in_machine_range(machine_sector, target_sector):
    machine_row, machine_col = sector_to_coords(machine_sector)
    target_row, target_col = sector_to_coords(target_sector)

    row_distance = abs(machine_row - target_row)
    col_distance = abs(machine_col - target_col)

    if row_distance > 2 or col_distance > 2:
        return False
    if row_distance == 0 and col_distance == 0:
        return False
    return True


def get_crop_automator_refs(outpost):
    result = []

    for ref in outpost.harvesting_machines():
        if ref.type_id != "crop_automator":
            continue
        if not ref.position:
            continue

        result.append({
            "id": ref.id,
            "position": ref.position,
        })

    return result


def get_nearest_machine(target_sector, machines):
    nearest = None
    nearest_distance = None

    for machine in machines:
        machine_sector = machine["position"]

        if not is_in_machine_range(machine_sector, target_sector):
            continue

        distance = get_distance(machine_sector, target_sector)

        if nearest is None or distance < nearest_distance:
            nearest = machine
            nearest_distance = distance
            continue

        if distance == nearest_distance and machine["id"] < nearest["id"]:
            nearest = machine
            nearest_distance = distance

    return nearest


def get_assigned_sectors(machine, outpost, plant_layout, log_fn=print):
    machines = get_crop_automator_refs(outpost)

    if not machines:
        raise RuntimeError("No Crop Automators found")

    current_position = machine.position()
    current_machine_found = False

    for ref in machines:
        if ref["id"] == machine.id:
            current_machine_found = True
            break

    if not current_machine_found:
        raise RuntimeError(
            "Current Crop Automator was not found in outpost"
        )

    targetable_ids = [cell.id for cell in machine.cells()]
    assigned = []

    for sector in plant_layout:
        if sector not in targetable_ids:
            continue

        nearest = get_nearest_machine(sector, machines)
        if nearest is not None and nearest["id"] == machine.id:
            assigned.append(sector)

    assigned.sort(
        key=lambda sector: (
            sector_to_coords(sector)[0],
            sector_to_coords(sector)[1]
        )
    )

    log_message(
        log_fn,
        "Machine " + str(machine.id) +
        " at " + current_position +
        " owns " + str(len(assigned)) + " cells"
    )

    return assigned
