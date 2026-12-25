# ==========================================
# PLANT TERRAFORMER
# AUTOMATIC MATERIAL SUPPLY v1.4
#
# DESIGN:
# - Supply Terraformer from Warehouses in the same Outpost.
# - Use Storage Manager for all item transfers.
# - Supply materials according to current batch requirements.
# - Support fertilizer tiers without hardcoded item IDs.
# - Automatically connect a local Water Tank.
# - Keep Terraformer enabled while materials are available.
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.logistics.transfer import execute_transfer


CHECK_INTERVAL = 30

WATER_TANK_TYPES = (
    "liquid_tank",
    "bulk_liquid_reservoir"
)


def set_terraformer_status(message, level="info"):

    try:
        self.set_status(message, level)
    except Exception:
        pass


def ensure_water_connection():

    try:
        outpost = self.outpost
        water_tank_ids = []

        for tank_type in WATER_TANK_TYPES:

            for ref in outpost.buildings(tank_type):

                tank = get_component(ref.id)

                if tank is None:
                    continue

                if tank.fluid() != "water":
                    continue

                if ref.id not in water_tank_ids:
                    water_tank_ids.append(ref.id)

        connected_id = self.water_in.connected_id()

        if connected_id in water_tank_ids:
            return True, "Water source already connected"

        if not water_tank_ids:
            return False, "No water tank found in outpost"

        target_id = water_tank_ids[0]

        result = self.water_in.connect(target_id)

        if getattr(result, "status", None) != "ok":

            return False, "Water connection failed: " + str(
                getattr(result, "message", result)
            )

        if self.water_in.connected_id() != target_id:
            return False, "Water connection verification failed"

        return True, "Water connected: " + target_id

    except Exception as error:

        return False, "Water connection error: " + str(error)


def get_stack_value(stack, key, default=None):

    try:
        return getattr(stack, key)
    except Exception:
        return default


def get_machine_input_count(item_id):

    total = 0

    try:
        for stack in self.input.stacks():

            if (
                get_stack_value(stack, "id") == item_id
                and get_stack_value(stack, "count", 0) > 0
            ):
                total += stack.count

    except Exception as error:

        print(
            "TERRAFORMER INPUT READ ERROR:",
            str(error)
        )

    return total


def get_machine_fertilizer_potency():

    total = 0

    try:
        for stack in self.input.stacks():

            count = get_stack_value(stack, "count", 0)

            if count <= 0:
                continue

            item_id = get_stack_value(stack, "id")

            try:
                potency = self.fertilizer_potency(item_id)
            except ValueError:
                continue

            total += potency * count

    except Exception as error:

        print(
            "TERRAFORMER FERTILIZER READ ERROR:",
            str(error)
        )

    return total


def get_local_warehouses(snapshot):

    outpost_id = self.outpost.id
    warehouses = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("type") != "warehouse":
            continue

        if equipment.get("outpost_id") != outpost_id:
            continue

        warehouses.append(equipment)

    return warehouses


def get_warehouse_stock(warehouse, item_id):

    total = 0

    for stack in warehouse.get("stacks", []):

        if stack.get("item_id") != item_id:
            continue

        if stack.get("properties") is not None:
            continue

        total += stack.get("count", 0)

    return total


def transfer_from_warehouses(
    warehouses,
    item_id,
    quantity
):

    remaining = quantity
    moved_total = 0

    if quantity <= 0:
        return True, 0

    for warehouse in warehouses:

        if remaining <= 0:
            break

        warehouse_id = warehouse.get("id")

        if not warehouse_id:
            continue

        available = get_warehouse_stock(
            warehouse,
            item_id
        )

        if available <= 0:
            continue

        transfer_quantity = min(
            available,
            remaining
        )

        result = execute_transfer(
            source_id=warehouse_id,
            destination_id=self.id,
            item_id=item_id,
            quantity=transfer_quantity,
            properties=None,
            local_input_slot=self.input
        )

        if not result.get("success"):

            print(
                "TERRAFORMER TRANSFER FAILED:",
                item_id,
                "SOURCE:",
                warehouse_id,
                "STATUS:",
                result.get("status"),
                "MESSAGE:",
                result.get("message")
            )

            continue

        moved = result.get("moved", 0)

        if not isinstance(moved, int) or moved <= 0:
            continue

        moved_total += moved
        remaining -= moved

        print(
            "TERRAFORMER MATERIAL:",
            item_id,
            "MOVED:",
            moved,
            "SOURCE:",
            warehouse_id
        )

    return remaining == 0, moved_total


def supply_normal_material(
    warehouses,
    item_id,
    required
):

    if required <= 0:
        return True

    current = get_machine_input_count(item_id)

    remaining = max(
        0,
        required - current
    )

    if remaining <= 0:
        return True

    success, moved = transfer_from_warehouses(
        warehouses,
        item_id,
        remaining
    )

    if not success:

        print(
            "TERRAFORMER MATERIAL SHORTAGE:",
            item_id,
            "REQUIRED:",
            required,
            "CURRENT:",
            current,
            "MOVED:",
            moved
        )

        return False

    return True


def get_fertilizer_candidates(warehouses):

    candidates = []

    for warehouse in warehouses:

        for stack in warehouse.get("stacks", []):

            item_id = stack.get("item_id")
            count = stack.get("count", 0)

            if (
                not isinstance(item_id, str)
                or not isinstance(count, int)
                or count <= 0
                or stack.get("properties") is not None
            ):
                continue

            try:
                potency = self.fertilizer_potency(item_id)
            except ValueError:
                continue

            candidates.append({
                "item_id": item_id,
                "count": count,
                "potency": potency,
            })

    # Use lower potency first to avoid exceeding the requirement.
    candidates.sort(
        key=lambda candidate: candidate["potency"]
    )

    return candidates


def supply_fertilizer(warehouses, required_potency):

    if required_potency <= 0:
        return True

    current_potency = get_machine_fertilizer_potency()

    remaining = max(
        0,
        required_potency - current_potency
    )

    if remaining <= 0:
        return True

    candidates = get_fertilizer_candidates(
        warehouses
    )

    for candidate in candidates:

        if remaining <= 0:
            break

        potency = candidate["potency"]

        quantity = min(
            candidate["count"],
            remaining // potency
        )

        if quantity <= 0:
            continue

        success, moved = transfer_from_warehouses(
            warehouses,
            candidate["item_id"],
            quantity
        )

        if moved > 0:
            remaining -= moved * potency

        if not success:

            print(
                "TERRAFORMER FERTILIZER TRANSFER INCOMPLETE:",
                candidate["item_id"],
                "MOVED:",
                moved
            )

    if remaining > 0:

        print(
            "TERRAFORMER FERTILIZER SHORTAGE:",
            "REMAINING POTENCY:",
            remaining
        )

        return False

    return True


def supply_batch():

    try:
        requirements = self.batch_requirements() or {}
    except Exception as error:

        print(
            "TERRAFORMER REQUIREMENTS ERROR:",
            str(error)
        )

        return False

    try:
        snapshot = get_outposts_snapshot(
            [self.outpost.id]
        )
    except Exception as error:

        print(
            "TERRAFORMER INVENTORY SCAN ERROR:",
            str(error)
        )

        return False

    if (
        not snapshot.get("success")
        or snapshot.get("errors")
    ):

        print(
            "TERRAFORMER INVENTORY SCAN FAILED:",
            snapshot.get("errors", [])
        )

        return False

    if self.outpost.id not in snapshot.get(
        "scanned_outposts",
        []
    ):

        print(
            "TERRAFORMER OUTPOST MISSING FROM SNAPSHOT:",
            self.outpost.id
        )

        return False

    warehouses = get_local_warehouses(snapshot)

    if not warehouses:

        print(
            "TERRAFORMER NO LOCAL WAREHOUSE:",
            self.outpost.id
        )

        return False

    all_supplied = True

    # Forage
    forage_required = requirements.get("forage", 0)

    if forage_required > 0:

        if not supply_normal_material(
            warehouses,
            "forage",
            forage_required
        ):
            all_supplied = False

    # Salt
    salt_required = requirements.get("salt", 0)

    if salt_required > 0:

        if not supply_normal_material(
            warehouses,
            "salt",
            salt_required
        ):
            all_supplied = False

    # Fertilizer
    fertilizer_required = requirements.get(
        "fertilizer_potency",
        0
    )

    if fertilizer_required > 0:

        if not supply_fertilizer(
            warehouses,
            fertilizer_required
        ):
            all_supplied = False

    # Growth Accelerant
    accelerant_required = requirements.get(
        "growth_accelerant",
        0
    )

    if accelerant_required > 0:

        if not supply_normal_material(
            warehouses,
            "growth_accelerant",
            accelerant_required
        ):
            all_supplied = False

    return all_supplied


def report_machine_status():

    status = self.status()
    phase = self.phase()
    tier = self.tier()
    remaining = self.remaining()
    progress = self.get_progress()
    batch = self.batch_size()

    print(
        "TERRAFORMER STATUS:",
        status,
        "PHASE:",
        phase,
        "TIER:",
        tier,
        "BATCH:",
        batch,
        "PROGRESS:",
        round(progress * 100, 1),
        "REMAINING KM2:",
        int(remaining)
    )

    return status


def run():

    print(
        "PLANT TERRAFORMER START:",
        self.id,
        "OUTPOST:",
        self.outpost.id
    )

    set_terraformer_status(
        "Automatic material supply started"
    )

    try:
        self.set_enabled(True)
    except Exception as error:

        print(
            "TERRAFORMER ENABLE ERROR:",
            str(error)
        )

        set_terraformer_status(
            "Failed to enable Terraformer",
            "error"
        )

        return

    while True:

        try:

            water_connected, water_message = ensure_water_connection()

            if not water_connected:

                print(
                    "TERRAFORMER WATER CONNECTION:",
                    water_message
                )

            status = report_machine_status()

            if status == "complete":

                self.set_enabled(False)

                set_terraformer_status(
                    "Terraforming complete"
                )

                print(
                    "TERRAFORMER COMPLETE:",
                    self.id
                )

                break

            supplied = supply_batch()

            # Keep the machine enabled.
            self.set_enabled(True)

            status = self.status()

            if status == "running":

                set_terraformer_status(
                    "Terraforming in progress"
                )

            elif status == "no_water":

                set_terraformer_status(
                    "Waiting for water supply",
                    "warn"
                )

            elif status == "needs_mk2":

                set_terraformer_status(
                    "Mk II Terraformer required",
                    "warn"
                )

            elif status in (
                "no_forage",
                "no_salt",
                "no_fertilizer",
                "no_accelerant"
            ):

                set_terraformer_status(
                    "Waiting for materials: {}".format(status),
                    "warn"
                )

            elif status == "no_power":

                set_terraformer_status(
                    "Waiting for power",
                    "warn"
                )

            elif status == "disabled":

                set_terraformer_status(
                    "Terraformer is disabled",
                    "warn"
                )

            elif not water_connected:

                set_terraformer_status(
                    water_message,
                    "warn"
                )

            elif supplied:

                set_terraformer_status(
                    "Materials supplied; waiting for next batch"
                )

        except Exception as error:

            print(
                "TERRAFORMER CYCLE ERROR:",
                str(error)
            )

            set_terraformer_status(
                "Terraformer script error",
                "error"
            )

        sleep(CHECK_INTERVAL)


run()