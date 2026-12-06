# ==========================================
# CONSTRUCTION MATERIALS v1.2
# Global inventory sourcing with unavailable-job skipping
# ==========================================

from storage.core.query import get_inventory_snapshot
from storage.logistics.transfer import execute_transfer
from storage.integrations.pioneer import get_pioneer_cargo

from .planner import optimize_route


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


def get_position(position):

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


def get_outpost_position(outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        return None, None

    return get_position(outpost.coords())


def get_unmodified_materials(stacks):

    materials = {}

    for stack in stacks:

        if stack.get("properties") is not None:
            continue

        item_id = stack.get("item_id")
        quantity = stack.get("count", 0)

        if not item_id or quantity <= 0:
            continue

        materials[item_id] = (
            materials.get(item_id, 0) + quantity
        )

    return materials


def get_inventory_sources():

    try:

        snapshot = get_inventory_snapshot()

    except Exception as error:

        return None, "Inventory scan failed: " + str(error)

    if not isinstance(snapshot, dict):
        return None, "Invalid inventory snapshot"

    if not snapshot.get("success"):
        return None, "Inventory scan failed"

    if snapshot.get("errors"):
        return None, "Inventory scan contains errors: " + str(
            snapshot["errors"]
        )

    sources = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("type") != "warehouse":
            continue

        source_id = equipment.get("id")

        if not source_id:
            continue

        materials = get_unmodified_materials(
            equipment.get("stacks", [])
        )

        if not materials:
            continue

        x, y = get_position(
            equipment.get("position")
        )

        if x is None or y is None:

            return None, (
                "Warehouse position unavailable: "
                + source_id
            )

        sources.append({
            "id": source_id,
            "type": "warehouse",
            "outpost_id": equipment.get("outpost_id"),
            "x": x,
            "y": y,
            "materials": materials,
        })

    nocturna_stacks = snapshot.get("nocturna_stacks")

    if nocturna_stacks is None:
        return None, "Nocturna stack data unavailable"

    nocturna_materials = get_unmodified_materials(
        nocturna_stacks
    )

    if nocturna_materials:

        home_outpost_id = snapshot.get(
            "home_outpost_id"
        )

        if not home_outpost_id:
            return None, "Nocturna home outpost is unavailable"

        home_x, home_y = get_outpost_position(
            home_outpost_id
        )

        if home_x is None or home_y is None:

            return None, (
                "Nocturna home position unavailable: "
                + home_outpost_id
            )

        sources.append({
            "id": "inventory",
            "type": "inventory",
            "outpost_id": home_outpost_id,
            "x": home_x,
            "y": home_y,
            "materials": nocturna_materials,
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
                "type": source["type"],
                "outpost_id": source["outpost_id"],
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


def get_distance(x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1

    return (dx * dx + dy * dy) ** 0.5


def allocate_sources(
    source_map,
    missing_totals,
    base_x,
    base_y
):

    transfers_by_source = {}

    for item_id, required in missing_totals.items():

        remaining = required

        candidates = list(
            source_map.get(item_id, [])
        )

        candidates.sort(
            key=lambda source: (
                0 if source["id"] in transfers_by_source else 1,
                get_distance(
                    base_x,
                    base_y,
                    source["x"],
                    source["y"]
                ),
            )
        )

        for source in candidates:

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
                    "type": source["type"],
                    "outpost_id": source["outpost_id"],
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
            return None, "Source allocation incomplete: " + item_id

    return list(transfers_by_source.values()), None


def plan_batch(
    pioneer,
    outpost_id,
    ordered_jobs,
    base_x,
    base_y
):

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
            "skipped_jobs": [],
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
            "skipped_jobs": [],
        }

    free_capacity = cargo_capacity - cargo_count

    sources, source_error = get_inventory_sources()

    if source_error is not None:

        return {
            "success": False,
            "status": "inventory_error",
            "message": source_error,
            "jobs": [],
            "transfers": [],
            "skipped_jobs": [],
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
    skipped_jobs = []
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

        source_available = available.get(
            item_id,
            0
        )

        if source_available < missing:

            skipped_jobs.append({
                "id": job["id"],
                "item_id": item_id,
                "required": missing,
                "available": source_available,
            })

            continue

        if total_to_load + missing > free_capacity:

            blocked_reason = (
                "Cargo capacity cannot fit the next construction: "
                + job["id"]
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

        if skipped_jobs:

            return {
                "success": True,
                "status": "jobs_skipped",
                "message": "Unavailable-material jobs skipped",
                "jobs": [],
                "transfers": [],
                "skipped_jobs": skipped_jobs,
                "cargo_count": cargo_count,
                "cargo_capacity": cargo_capacity,
                "planned_load": 0,
                "blocked_reason": blocked_reason,
                "source_count": 0,
            }

        return {
            "success": False,
            "status": "batch_blocked",
            "message": blocked_reason or "No construction can be loaded",
            "jobs": [],
            "transfers": [],
            "skipped_jobs": [],
        }

    transfers, allocation_error = allocate_sources(
        source_map,
        missing_totals,
        base_x,
        base_y
    )

    if allocation_error is not None:

        return {
            "success": False,
            "status": "source_allocation_failed",
            "message": allocation_error,
            "jobs": [],
            "transfers": [],
            "skipped_jobs": skipped_jobs,
        }

    if transfers:

        transfers = optimize_route(
            transfers,
            base_x,
            base_y
        )

        last_source = transfers[-1]
        route_start_x = last_source["x"]
        route_start_y = last_source["y"]

    else:

        route_start_x = base_x
        route_start_y = base_y

    batch = optimize_route(
        batch,
        route_start_x,
        route_start_y
    )

    return {
        "success": True,
        "status": "ready",
        "message": "Construction batch planned",
        "jobs": batch,
        "transfers": transfers,
        "skipped_jobs": skipped_jobs,
        "cargo_count": cargo_count,
        "cargo_capacity": cargo_capacity,
        "planned_load": total_to_load,
        "blocked_reason": blocked_reason,
        "source_count": len(transfers),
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

        print(
            "Traveling to material source:",
            source["id"],
            source["type"],
            source["outpost_id"]
        )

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
