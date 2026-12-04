# ==========================================
# CONSTRUCTION MATERIALS v1.0
# Cargo planning and Storage Manager transfers
# ==========================================

from storage.core.query import get_outpost_inventory_snapshot
from storage.logistics.transfer import execute_transfer
from storage.integrations.pioneer import get_pioneer_cargo


def get_cargo_counts(pioneer):

    try:

        variants, status = get_pioneer_cargo(
            pioneer
        )

    except Exception as error:

        return None, str(error)

    if status != "ok":
        return None, "Cargo read failed: " + str(status)

    counts = {}

    for variant in variants:

        if variant["properties"] is not None:
            continue

        item_id = variant["item_id"]
        quantity = variant["quantity"]

        counts[item_id] = (
            counts.get(item_id, 0) + quantity
        )

    return counts, None


def get_cargo_item_count(pioneer, item_id):

    counts, error = get_cargo_counts(pioneer)

    if error is not None:
        return None

    return counts.get(item_id, 0)


def get_warehouse_position(equipment):

    position = equipment.get("position")

    if position is None:
        return None, None

    if hasattr(position, "x") and hasattr(position, "y"):

        return position.x, position.y

    if isinstance(position, dict):

        if "x" in position and "y" in position:

            return position["x"], position["y"]

    if isinstance(position, (list, tuple)):

        if len(position) >= 2:

            return position[0], position[1]

    return None, None


def get_warehouse_sources(outpost_id):

    snapshot = get_outpost_inventory_snapshot(
        outpost_id
    )

    if not isinstance(snapshot, dict):

        return None, "Invalid inventory snapshot"

    if not snapshot.get("success"):

        return None, "Inventory scan failed"

    if snapshot.get("errors"):

        return None, "Inventory scan contains errors"

    sources = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("type") != "warehouse":
            continue

        if equipment.get("outpost_id") != outpost_id:
            continue

        source_id = equipment.get("id")

        if not source_id:
            continue

        x, y = get_warehouse_position(equipment)

        if x is None or y is None:
            continue

        materials = {}

        for stack in equipment.get("stacks", []):

            if stack.get("properties") is not None:
                continue

            item_id = stack.get("item_id")
            quantity = stack.get("count", 0)

            if not item_id or quantity <= 0:
                continue

            materials[item_id] = (
                materials.get(item_id, 0) + quantity
            )

        sources.append({
            "id": source_id,
            "x": x,
            "y": y,
            "materials": materials,
        })

    return sources, None


def build_source_map(sources):

    source_map = {}

    for source in sources:

        for item_id, quantity in source["materials"].items():

            if quantity <= 0:
                continue

            source_map.setdefault(
                item_id,
                []
            )

            source_map[item_id].append({
                "id": source["id"],
                "x": source["x"],
                "y": source["y"],
                "count": quantity,
            })

    return source_map


def get_job_requirement(job):

    item_id = job.get("required_item")
    quantity = job.get("required_count", 0)

    if not item_id:
        return None, 0

    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity < 0
    ):
        return None, None

    return item_id, quantity


def plan_batch(pioneer, outpost_id, ordered_jobs):

    cargo_counts, cargo_error = get_cargo_counts(
        pioneer
    )

    if cargo_error is not None:

        return {
            "success": False,
            "status": "cargo_read_error",
            "message": cargo_error,
            "jobs": [],
            "transfers": [],
        }

    cargo_count = pioneer.cargo.count()
    cargo_capacity = pioneer.cargo.capacity()

    if cargo_count > cargo_capacity:

        return {
            "success": False,
            "status": "invalid_cargo_capacity",
            "message": "Cargo count exceeds capacity",
            "jobs": [],
            "transfers": [],
        }

    free_capacity = cargo_capacity - cargo_count

    sources, source_error = get_warehouse_sources(
        outpost_id
    )

    if source_error is not None:

        return {
            "success": False,
            "status": "inventory_error",
            "message": source_error,
            "jobs": [],
            "transfers": [],
        }

    source_map = build_source_map(sources)

    available = {}

    for item_id, item_sources in source_map.items():

        available[item_id] = sum(
            source["count"]
            for source in item_sources
        )

    simulated_cargo = dict(cargo_counts)
    missing_totals = {}

    batch = []
    total_to_load = 0
    blocked_reason = None

    for job in ordered_jobs:

        item_id, required_count = get_job_requirement(job)

        if required_count is None:

            blocked_reason = (
                "Invalid construction material requirement: "
                + job["id"]
            )

            break

        if item_id is None or required_count == 0:

            batch.append(job)
            continue

        current = simulated_cargo.get(
            item_id,
            0
        )

        missing = max(
            0,
            required_count - current
        )

        if total_to_load + missing > free_capacity:

            blocked_reason = (
                "Cargo capacity cannot fit the next construction: "
                + job["id"]
            )

            break

        source_available = available.get(
            item_id,
            0
        )

        if source_available < missing:

            blocked_reason = (
                "Insufficient warehouse stock: "
                + item_id
            )

            break

        total_to_load += missing

        missing_totals[item_id] = (
            missing_totals.get(item_id, 0) + missing
        )

        available[item_id] = (
            source_available - missing
        )

        simulated_cargo[item_id] = (
            current + missing - required_count
        )

        batch.append(job)

    if not batch:

        return {
            "success": False,
            "status": "batch_blocked",
            "message": blocked_reason or "No construction can be loaded",
            "jobs": [],
            "transfers": [],
        }

    transfers_by_source = {}

    for item_id, required in missing_totals.items():

        remaining = required

        for source in source_map.get(item_id, []):

            if remaining <= 0:
                break

            quantity = min(
                remaining,
                source["count"]
            )

            if quantity <= 0:
                continue

            source_id = source["id"]

            if source_id not in transfers_by_source:

                transfers_by_source[source_id] = {
                    "id": source_id,
                    "x": source["x"],
                    "y": source["y"],
                    "items": [],
                }

            transfers_by_source[source_id]["items"].append({
                "item_id": item_id,
                "quantity": quantity,
            })

            remaining -= quantity

        if remaining > 0:

            return {
                "success": False,
                "status": "source_allocation_failed",
                "message": "Warehouse allocation incomplete: " + item_id,
                "jobs": [],
                "transfers": [],
            }

    return {
        "success": True,
        "status": "ready",
        "message": "Construction batch planned",
        "jobs": batch,
        "transfers": list(transfers_by_source.values()),
        "cargo_count": cargo_count,
        "cargo_capacity": cargo_capacity,
        "planned_load": total_to_load,
        "blocked_reason": blocked_reason,
    }


def transfer_succeeded(result, quantity):

    if not isinstance(result, dict):
        return False

    if not result.get("success"):
        return False

    if result.get("status") != "completed":
        return False

    if result.get("transfer_status") != "ok":
        return False

    if result.get("transfer_verified") is not True:
        return False

    moved = result.get("moved")

    if (
        isinstance(moved, bool)
        or not isinstance(moved, int)
    ):
        return False

    return moved == quantity


def load_batch(pioneer, batch_plan, travel_to_source):

    if not batch_plan.get("success"):
        return False

    for source in batch_plan.get("transfers", []):

        if not travel_to_source(
            source["x"],
            source["y"]
        ):

            print(
                "Material loading stopped: source not reached",
                source["id"]
            )

            return False

        pioneer.nav.brake()

        print("Material source:", source["id"])

        for item in source["items"]:

            item_id = item["item_id"]
            quantity = item["quantity"]

            before_count = pioneer.cargo.count()

            print(
                "Transferring:",
                item_id,
                quantity
            )

            result = execute_transfer(
                source["id"],
                pioneer.id,
                item_id,
                quantity,
                properties=None
            )

            print(
                "Transfer result:",
                result.get("status"),
                result.get("message")
            )

            if not transfer_succeeded(
                result,
                quantity
            ):

                print(
                    "Material transfer failed:",
                    item_id,
                    result
                )

                return False

            after_count = pioneer.cargo.count()

            if after_count - before_count != quantity:

                print(
                    "Cargo verification failed:",
                    item_id,
                    "Expected:",
                    quantity,
                    "Actual:",
                    after_count - before_count
                )

                return False

    print(
        "Material loading completed:",
        batch_plan.get("planned_load", 0)
    )

    return True