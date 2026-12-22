# ==========================================
# CROP AUTOMATOR ASSIGNMENT v1.0
# Assign crop cells using the fixed layout
# ==========================================


# ============================================================
# AUTOMATOR ASSIGNMENT LAYOUT
#
# Each label identifies the Crop Automator responsible
# for that cell. "-" means unassigned.
# ============================================================

ASSIGNMENT_LAYOUT = {
    "A": "C1 C1 C5 - C7 C7 C7 - C7 C11 C11 C11 C15 - C15 C15 - C19 - C19 - C23 - C23",
    "B": "C1 C1 C1 C5 C7 - C7 C7 C7 C11 C11 - C15 C15 C15 - C15 - C19 - C23 - C23 -",
    "C": "- C1 C1 - - C7 - C7 - C11 - C11 - C15 - C15 - C19 - C19 - C23 - C23",
    "D": "C1 - C5 C5 C5 - C7 - C7 - F12 - F12 - C15 - C15 - C19 - C19 - F22 -",
    "E": "- C1 - C5 C5 C5 - C7 - F12 - F12 - F12 - G17 - C19 - F22 - F22 - F22 -",
    "F": "G1 - G1 H5 - H5 H5 - F10 - F12 - F12 - G17 - G17 - G17 - F22 - F22 -",
    "G": "- G1 H5 - H5 - H5 F10 - F12 - F12 - F12 - G17 - G17 - F22 - F22 - F22",
    "H": "G1 - H5 H5 - H5 - F10 F10 - F12 - F12 - G17 G17 G17 - G17 - F22 - F22 F22",
}


# ============================================================
# HELPERS
# ============================================================

def log_message(log_fn, message):
    log_fn("[CROP AUTOMATOR] " + str(message))


def sector_to_coords(sector):
    row = ord(sector[0].upper()) - ord("A")
    col = int(sector[1:]) - 1
    return row, col


def get_assignment_label(sector):
    row = sector[0].upper()
    col = int(sector[1:]) - 1

    if row not in ASSIGNMENT_LAYOUT:
        return None

    labels = ASSIGNMENT_LAYOUT[row].split()

    if col < 0 or col >= len(labels):
        return None

    label = labels[col]

    if label == "-":
        return None

    return label


# ============================================================
# CROP AUTOMATOR DISCOVERY
# ============================================================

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


# ============================================================
# ASSIGNMENT
# ============================================================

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

    if current_position not in ASSIGNMENT_LAYOUT:
        raise RuntimeError(
            "Unknown Crop Automator position: " +
            str(current_position)
        )

    targetable_ids = [cell.id for cell in machine.cells()]
    assigned = []

    for sector in plant_layout:
        if sector not in targetable_ids:
            continue

        assigned_label = get_assignment_label(sector)

        if assigned_label == current_position:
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
