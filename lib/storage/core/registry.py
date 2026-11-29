# ==========================================
# STORAGE MANAGER
# EQUIPMENT REGISTRY v1.0
#
# DESIGN:
# - Maintain a central registry of equipment types.
# - Associate scanners and transfer capabilities with each type.
# ==========================================

EQUIPMENT_REGISTRY = {}


def register_equipment_type(
    equipment_type,
    scanner,
    transfer_source=False
):

    if not isinstance(equipment_type, str) or not equipment_type:
        raise ValueError("Equipment type is required")

    if not callable(scanner):
        raise ValueError("Scanner must be callable")

    if not isinstance(transfer_source, bool):
        raise ValueError("Transfer source must be boolean")

    if equipment_type in EQUIPMENT_REGISTRY:
        raise ValueError(
            "Equipment type already registered: "
            + equipment_type
        )

    EQUIPMENT_REGISTRY[equipment_type] = {
        "type": equipment_type,
        "scanner": scanner,
        "transfer_source": transfer_source,
    }

    return True


def get_equipment_types():

    return list(EQUIPMENT_REGISTRY.keys())


def get_equipment_scanner(equipment_type):

    entry = EQUIPMENT_REGISTRY.get(equipment_type)

    if entry is None:
        return None

    return entry["scanner"]


def is_transfer_source(equipment_type):

    entry = EQUIPMENT_REGISTRY.get(equipment_type)

    if entry is None:
        return False

    return entry.get("transfer_source", False)


def get_transfer_source_types():

    result = []

    for equipment_type, entry in EQUIPMENT_REGISTRY.items():

        if entry.get("transfer_source", False):
            result.append(equipment_type)

    return result


def get_equipment_registry():

    return {
        equipment_type: dict(entry)
        for equipment_type, entry in EQUIPMENT_REGISTRY.items()
    }
