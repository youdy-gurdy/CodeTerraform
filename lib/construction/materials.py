# ==========================================
# CONSTRUCTION MATERIALS v1.6
# Multi-variant cargo loading with scoped material sources
# ==========================================

from storage.core.query import get_outposts_snapshot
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


def get_variant_space(pioneer, item_id, properties=None):

    try:

        space = pioneer.cargo.space_for(
            item_id,
            properties
        )

    except Exception as error:

        return None, str(error)

    if (
        isinstance(space, bool)
        or not isinstance(space, int)
        or space < 0
    ):

        return None, (
            "Invalid cargo space_for result: "
            + str(space)
        )

    return space, None


def get_empty_bin_count(pioneer):

    try:

        racks = pioneer.cargo.racks()

        empty_count = 0

        for rack in racks:

            for bin_item in rack.bins:

                if bin_item is None:
                    empty_count += 1

        return empty_count, None

    except Exception as error:

        return None, str(error)


def get_loaded_jobs(pioneer, jobs):

    counts, error = get_cargo_counts(
        pioneer
    )

    if error is not None:
        return None, None, error

    executable = []
    skipped = []

    remaining = dict(counts)

    for job in jobs:

        item_id, required_count = get_job_requirement(
            job
        )

        if required_count is None:

            skipped.append({
                "id": job["id"],
                "item_id": item_id,
                "required": 0,
                "available": 0,
                "reason": "invalid_requirement",
            })

            continue

        if item_id is None or required_count == 0:

            executable.append(job)
            continue

        available = remaining.get(
            item_id,
            0
        )

        if available < required_count:

            skipped.append({
                "id": job["id"],
                "item_id": item_id,
                "required": required_count,
                "available": available,
                "reason": "cargo_insufficient",
            })

            continue

        remaining[item_id] = (
            available - required_count
        )

        executable.append(job)

    return executable, skipped, None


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


def validate_material_source_outpost_ids(outpost_ids):

    if not isinstance(outpost_ids, (list, tuple)):
        raise ValueError(
            "material_source_outpost_ids must be a list or tuple"
        )

    if not outpost_ids:
        raise ValueError(
            "material_source_outpost_ids must not be empty"
        )

    for outpost_id in outpost_ids:

        if (
            not isinstance(outpost_id, str)
            or not outpost_id.strip()
        ):
            raise ValueError(
                "Every material source outpost ID must be a non-empty string"
            )

    return list(dict.fromkeys(outpost_ids))


def get_inventory_sources(material_source_outpost_ids):

    try:

        selected_ids = validate_material_source_outpost_ids(
            material_source_outpost_ids
        )

        snapshot = get_outposts_snapshot(
            selected_ids
        )

    except Exception as error:

        return None, "Inventory scan failed: " + str(error)

    if not isinstance(snapshot, dict):
        return None, "Invalid inventory snapshot"

    if not snapshot.get("success"):
        return None, "Inventory scan failed"

    if snapshot.get("errors"):

        return None, (
            "Inventory scan contains errors: "
            + str(snapshot["errors"])
        )

    scanned_outposts = snapshot.get(
        "scanned_outposts",
        []
    )

    if any(
        outpost_id not in scanned_outposts
        for outpost_id in selected_ids
    ):

        return None, (
            "Inventory snapshot scope mismatch: "
            + str(selected_ids)
        )

    home_outpost_id = snapshot.get("home_outpost_id")

    if (
        not isinstance(home_outpost_id, str)
        or not home_outpost_id
    ):
        return None, "Home outpost ID unavailable"

    sources = []

    for equipment in snapshot.get("equipment", []):

        if equipment.get("type") not in (
            "warehouse",
            "large_warehouse"
        ):
            continue

        source_id = equipment.get("id")

        if not source_id:
            continue

        if equipment.get("outpost_id") not in selected_ids:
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
            "type": equipment.get("type"),
            "outpost_id": equipment.get("outpost_id"),
            "x": x,
            "y": y,
            "materials": materials,
        })

    if home_outpost_id in selected_ids:

        nocturna_stacks = snapshot.get(
            "nocturna_stacks"
        )

        if nocturna_stacks is None:
            return None, "Nocturna stack data unavailable"

        nocturna_materials = get_unmodified_materials(
            nocturna_stacks
        )

        if nocturna_materials:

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

            return None, (
                "Source allocation incomplete: "
                + item_id
            )

    return list(transfers_by_source.values()), None


def plan_batch(
    pioneer,
    outpost_id,
    ordered_jobs,
    base_x,
    base_y,
    material_source_outpost_ids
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

    sources, source_error = get_inventory_sources(
        material_source_outpost_ids
    )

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

        item_id, required_count = get_job_requirement(
            job
        )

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
            "message": (
                blocked_reason
                or "No construction can be loaded"
            ),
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


def load_batch(pioneer, batch_plan, travel_to_source):

    if not batch_plan.get("success"):
        return False

    load_skipped = []
    total_moved = 0

    empty_bins, bin_error = get_empty_bin_count(
        pioneer
    )

    if bin_error is None:
        print("Empty cargo bins:", empty_bins)
    else:
        print("Cargo bin inspection unavailable:", bin_error)

    for source in batch_plan.get("transfers", []):

        possible_items = []

        for item in source["items"]:

            available_space, space_error = get_variant_space(
                pioneer,
                item["item_id"],
                properties=None
            )

            if space_error is not None:

                print(
                    "Cargo capacity check failed:",
                    item["item_id"],
                    space_error
                )

                continue

            if available_space > 0:
                possible_items.append(item)

        if not possible_items:

            for item in source["items"]:

                load_skipped.append({
                    "item_id": item["item_id"],
                    "reason": "no_variant_capacity",
                    "requested": item["quantity"],
                    "moved": 0,
                })

            print(
                "Skipping material source: no compatible cargo space",
                source["id"]
            )

            continue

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

        for item in possible_items:

            item_id = item["item_id"]
            planned_quantity = item["quantity"]

            available_space, space_error = get_variant_space(
                pioneer,
                item_id,
                properties=None
            )

            if space_error is not None:

                print(
                    "Skipping material: cargo capacity check failed",
                    item_id,
                    space_error
                )

                load_skipped.append({
                    "item_id": item_id,
                    "reason": "capacity_check_failed",
                    "requested": planned_quantity,
                    "moved": 0,
                })

                continue

            request_quantity = min(
                planned_quantity,
                available_space
            )

            if request_quantity <= 0:

                print(
                    "Skipping material: no compatible cargo space",
                    item_id
                )

                load_skipped.append({
                    "item_id": item_id,
                    "reason": "no_variant_capacity",
                    "requested": planned_quantity,
                    "moved": 0,
                })

                continue

            before_count = pioneer.cargo.count()

            print(
                "Transferring:",
                item_id,
                request_quantity,
                "(planned:",
                planned_quantity,
                "space:",
                available_space,
                ")"
            )

            result = execute_transfer(
                source["id"],
                pioneer.id,
                item_id,
                request_quantity,
                properties=None
            )

            if not isinstance(result, dict):
                result = {}

            reported_moved = result.get("moved")

            after_count = pioneer.cargo.count()
            actual_delta = after_count - before_count

            print(
                "Transfer result:",
                result.get("status"),
                result.get("transfer_status"),
                result.get("message")
            )

            if actual_delta < 0:

                print(
                    "Cargo count decreased during material transfer:",
                    item_id,
                    actual_delta
                )

                return False

            if reported_moved is not None:

                if (
                    isinstance(reported_moved, bool)
                    or not isinstance(reported_moved, int)
                    or reported_moved < 0
                ):

                    print(
                        "Invalid transfer moved count:",
                        item_id,
                        reported_moved
                    )

                    return False

                if reported_moved != actual_delta:

                    print(
                        "Transfer movement could not be verified:",
                        item_id,
                        "API moved:",
                        reported_moved,
                        "Cargo delta:",
                        actual_delta
                    )

                    return False

                moved = reported_moved

            else:

                moved = actual_delta

            if moved <= 0:

                print(
                    "Material not loaded; continuing with other materials:",
                    item_id,
                    result.get("transfer_status"),
                    result.get("transfer_message")
                )

                load_skipped.append({
                    "item_id": item_id,
                    "reason": (
                        result.get("transfer_status")
                        or result.get("status")
                        or "not_moved"
                    ),
                    "requested": request_quantity,
                    "moved": 0,
                })

                continue

            total_moved += moved

            if moved < planned_quantity:

                print(
                    "Partial material load accepted:",
                    item_id,
                    "Moved:",
                    moved,
                    "Planned:",
                    planned_quantity
                )

                load_skipped.append({
                    "item_id": item_id,
                    "reason": "partial_transfer",
                    "requested": planned_quantity,
                    "moved": moved,
                })

            else:

                print(
                    "Material load verified:",
                    item_id,
                    moved
                )

    executable_jobs, skipped_jobs, cargo_error = get_loaded_jobs(
        pioneer,
        batch_plan["jobs"]
    )

    if cargo_error is not None:

        print(
            "Construction job cargo verification failed:",
            cargo_error
        )

        return False

    batch_plan["jobs"][:] = executable_jobs

    batch_plan["load_skipped_jobs"] = skipped_jobs
    batch_plan["load_transfer_issues"] = load_skipped
    batch_plan["planned_load"] = total_moved

    for skipped in skipped_jobs:

        print(
            "Skipping job after cargo verification:",
            skipped["id"],
            skipped["item_id"],
            "Required:",
            skipped["required"],
            "Available:",
            skipped["available"]
        )

    print(
        "Material loading completed:",
        total_moved,
        "Executable jobs:",
        len(executable_jobs),
        "Skipped jobs:",
        len(skipped_jobs)
    )

    return True
