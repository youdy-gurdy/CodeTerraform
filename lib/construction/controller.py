# ==========================================
# CONSTRUCTION CONTROLLER v2.0
# Battery-aware construction with dynamic cargo return destinations
# ==========================================

from .planner import (
    find_job,
    collect_pending_jobs,
    optimize_route,
)

from .materials import (
    plan_batch,
    load_batch,
    get_cargo_item_count,
)

from .navigation import (
    stop,
    return_to_base,
)

from .power import (
    recover_battery,
    travel_with_reserve,
)

from storage.core.query import get_outposts_snapshot

from storage.integrations.pioneer import (
    preflight_pioneer_delivery,
    execute_pioneer_delivery,
    get_pioneer_cargo,
)


def validate_material_source_outpost_ids(outpost_ids):

    if not isinstance(outpost_ids, (list, tuple)):
        return None

    if not outpost_ids:
        return None

    for outpost_id in outpost_ids:

        if (
            not isinstance(outpost_id, str)
            or not outpost_id.strip()
        ):
            return None

    return list(dict.fromkeys(outpost_ids))


def get_factory_item_map():

    notebook = get_component("notebook")

    if notebook is None:
        return None, "Data Archive unavailable"

    try:
        config = notebook.get(
            "production.factories",
            {}
        )
    except Exception as error:
        return None, "Factory configuration read failed: " + str(error)

    if not isinstance(config, dict) or not config:
        return None, "Invalid production.factories configuration"

    item_factories = {}

    for factory_key, factory in config.items():

        if not isinstance(factory, dict):
            continue

        factory_outpost_id = factory.get("outpost_id")

        if (
            not isinstance(factory_outpost_id, str)
            or not factory_outpost_id.strip()
        ):
            continue

        smelter_items = factory.get("smelter_items", [])
        fabricator_items = factory.get("fabricator_items", {})

        if not isinstance(smelter_items, list):
            return None, (
                "Invalid smelter_items in factory: "
                + str(factory_key)
            )

        if not isinstance(fabricator_items, dict):
            return None, (
                "Invalid fabricator_items in factory: "
                + str(factory_key)
            )

        registered_items = list(smelter_items)

        for group_name in (
            "bulk",
            "stock",
            "on_demand",
        ):

            items = fabricator_items.get(group_name, [])

            if not isinstance(items, list):
                return None, (
                    "Invalid fabricator_items."
                    + group_name
                    + " in factory: "
                    + str(factory_key)
                )

            registered_items.extend(items)

        for item_id in registered_items:

            if not isinstance(item_id, str) or not item_id:
                return None, (
                    "Invalid production item in factory: "
                    + str(factory_key)
                )

            destinations = item_factories.setdefault(
                item_id,
                []
            )

            if factory_outpost_id not in destinations:
                destinations.append(factory_outpost_id)

    return item_factories, None


def get_cargo_return_candidates(
    item_id,
    fallback_outpost_id,
    item_factories
):

    configured_outposts = item_factories.get(
        item_id,
        []
    )

    if configured_outposts:
        return configured_outposts

    return [fallback_outpost_id]


def get_warehouse_position(outpost_id, equipment_id):

    try:

        snapshot = get_outposts_snapshot([
            outpost_id
        ])

    except Exception as error:

        return None, (
            "Warehouse position scan failed: "
            + str(error)
        )

    if (
        not isinstance(snapshot, dict)
        or not snapshot.get("success")
        or snapshot.get("errors")
        or outpost_id not in snapshot.get(
            "scanned_outposts",
            []
        )
    ):

        return None, "Warehouse position scan incomplete"

    for equipment in snapshot.get("equipment", []):

        if (
            equipment.get("id") != equipment_id
            or equipment.get("outpost_id") != outpost_id
            or equipment.get("type") not in (
                "warehouse",
                "large_warehouse",
            )
        ):
            continue

        position = equipment.get("position")

        if (
            hasattr(position, "x")
            and hasattr(position, "y")
        ):

            x = position.x
            y = position.y

        elif isinstance(position, dict):

            x = position.get("x")
            y = position.get("y")

        elif isinstance(position, (list, tuple)) and len(position) >= 2:

            x = position[0]
            y = position[1]

        else:

            return None, (
                "Warehouse position unavailable: "
                + str(equipment_id)
            )

        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, (int, float))
            or not isinstance(y, (int, float))
        ):

            return None, (
                "Invalid Warehouse position: "
                + str(equipment_id)
            )

        return (x, y), None

    return None, (
        "Warehouse not found in inventory snapshot: "
        + str(equipment_id)
    )


def return_cargo_to_base(
    pioneer,
    fallback_outpost_id,
    base_x,
    base_y
):

    cargo, status = get_pioneer_cargo(
        pioneer
    )

    if status != "ok":

        print(
            "Cargo inspection failed:",
            status
        )

        return False

    if not cargo:
        print("Cargo is empty")
        return True

    item_factories, error = get_factory_item_map()

    if error is not None:

        print(
            "Cargo return routing failed:",
            error
        )

        return False

    print(
        "Cargo return routing loaded:",
        len(item_factories),
        "registered items"
    )

    # Resolve every cargo variant before moving so destinations can be grouped.
    outpost_groups = []

    for variant in cargo:

        item_id = variant["item_id"]
        properties = variant["properties"]
        quantity = variant["quantity"]

        candidates = get_cargo_return_candidates(
            item_id,
            fallback_outpost_id,
            item_factories
        )

        print(
            "Cargo return target candidates:",
            item_id,
            candidates
        )

        selected_outpost_id = None
        selected_equipment_id = None

        for candidate_outpost_id in candidates:

            preflight = preflight_pioneer_delivery(
                candidate_outpost_id,
                item_id,
                quantity,
                pioneer_id=pioneer.id,
                properties=properties
            )

            if preflight.get("success"):

                selected_outpost_id = candidate_outpost_id
                selected_equipment_id = preflight.get(
                    "equipment_id"
                )

                break

            print(
                "Cargo return destination unavailable:",
                item_id,
                candidate_outpost_id,
                preflight.get("status"),
                preflight.get("message")
            )

        if selected_outpost_id is None:

            print(
                "Cargo return failed: no configured destination has capacity",
                item_id,
                quantity
            )

            return False

        if not selected_equipment_id:

            print(
                "Cargo return failed: destination Warehouse ID unavailable",
                item_id,
                selected_outpost_id
            )

            return False

        warehouse_position, error = get_warehouse_position(
            selected_outpost_id,
            selected_equipment_id
        )

        if error is not None:

            print(
                "Cargo return navigation failed:",
                error
            )

            return False

        warehouse_x, warehouse_y = warehouse_position

        group = None

        for existing_group in outpost_groups:

            if existing_group["outpost_id"] == selected_outpost_id:
                group = existing_group
                break

        if group is None:

            group = {
                "outpost_id": selected_outpost_id,
                "warehouses": [],
            }

            outpost_groups.append(group)

        warehouse = None

        for existing_warehouse in group["warehouses"]:

            if existing_warehouse["equipment_id"] == selected_equipment_id:
                warehouse = existing_warehouse
                break

        if warehouse is None:

            warehouse = {
                "equipment_id": selected_equipment_id,
                "x": warehouse_x,
                "y": warehouse_y,
                "deliveries": [],
            }

            group["warehouses"].append(warehouse)

        warehouse["deliveries"].append({
            "item_id": item_id,
            "properties": properties,
            "quantity": quantity,
        })

    # Visit all selected Warehouses in one Outpost before returning home.
    for group in outpost_groups:

        selected_outpost_id = group["outpost_id"]
        warehouses = group["warehouses"]

        print(
            "Cargo return Outpost route:",
            selected_outpost_id,
            "Warehouses:",
            len(warehouses)
        )

        for warehouse_index, warehouse in enumerate(warehouses):

            selected_equipment_id = warehouse["equipment_id"]
            warehouse_x = warehouse["x"]
            warehouse_y = warehouse["y"]

            remaining_stops = []

            for remaining_warehouse in warehouses[warehouse_index + 1:]:

                remaining_stops.append((
                    remaining_warehouse["x"],
                    remaining_warehouse["y"]
                ))

            print(
                "Traveling to destination Warehouse:",
                selected_equipment_id,
                warehouse_x,
                warehouse_y
            )

            if not travel_with_reserve(
                pioneer,
                warehouse_x,
                warehouse_y,
                base_x,
                base_y,
                fallback_outpost_id,
                remaining_stops
            ):

                print(
                    "Cargo return stopped: Warehouse navigation failed",
                    selected_equipment_id
                )

                return False

            distance = pioneer.nav.get_distance_to(
                warehouse_x,
                warehouse_y
            )

            if distance > 2:

                print(
                    "Cargo return stopped: Warehouse not reached",
                    selected_equipment_id,
                    "DISTANCE:",
                    round(distance, 2)
                )

                return False

            stop(pioneer)

            print(
                "Warehouse service area reached:",
                selected_equipment_id,
                "DISTANCE:",
                round(distance, 2)
            )

            for delivery in warehouse["deliveries"]:

                item_id = delivery["item_id"]
                properties = delivery["properties"]
                quantity = delivery["quantity"]

                result = execute_pioneer_delivery(
                    selected_outpost_id,
                    item_id,
                    quantity,
                    pioneer_id=pioneer.id,
                    properties=properties,
                    destination_equipment_id=selected_equipment_id
                )

                if not result.get("success"):

                    print(
                        "Cargo return transfer failed:",
                        item_id,
                        selected_outpost_id,
                        "STATUS:",
                        result.get("status"),
                        "MESSAGE:",
                        result.get("message"),
                        "TRANSFER STATUS:",
                        result.get("transfer_status"),
                        "TRANSFER MESSAGE:",
                        result.get("transfer_message"),
                        "MOVED:",
                        result.get("moved"),
                        "REQUESTED:",
                        result.get("requested"),
                        "TRANSFER ERROR:",
                        result.get("transfer_error")
                    )

                    return False

                print(
                    "Cargo returned:",
                    item_id,
                    quantity,
                    "OUTPOST:",
                    selected_outpost_id,
                    "EQUIPMENT:",
                    result.get("equipment_id")
                )

        print(
            "Cargo return Outpost deliveries completed:",
            selected_outpost_id
        )

        # Return home only after every Warehouse in this Outpost was serviced.
        if not return_to_base(
            pioneer,
            base_x,
            base_y
        ):

            print(
                "Cargo return stopped: failed to return to base"
            )

            return False

    remaining, status = get_pioneer_cargo(
        pioneer
    )

    if status != "ok":

        print(
            "Cargo return verification failed:",
            status
        )

        return False

    if remaining:

        print(
            "Cargo return incomplete:",
            remaining
        )

        return False

    print("Cargo return completed")

    return True


def inspect_job_state(blueprint, blueprint_id):

    state, job = find_job(
        blueprint,
        blueprint_id
    )

    print(
        "Blueprint state:",
        blueprint_id,
        state
    )

    if job is not None:

        print(
            "Progress:",
            job.progress,
            "| Material:",
            job.required_item,
            "| Required:",
            job.required_count
        )

    return state


def run(
    pioneer,
    outpost_id,
    material_source_outpost_ids,
    excluded_blueprint_ids=None
):

    print("=== CONSTRUCTION CONTROLLER V2.0 ===")
    print("Pioneer:", pioneer.id)
    print("Outpost:", outpost_id)

    source_outpost_ids = validate_material_source_outpost_ids(
        material_source_outpost_ids
    )

    if source_outpost_ids is None:

        print(
            "Construction aborted: material source outpost IDs are required"
        )

        return False

    print(
        "Material source outposts:",
        source_outpost_ids
    )

    excluded_ids = set(
        excluded_blueprint_ids or []
    )

    outpost = get_component(outpost_id)

    if outpost is None:

        print("Construction aborted: outpost unavailable")
        return False

    blueprint = get_component("construction_blueprint")

    if blueprint is None:

        print("Construction aborted: blueprint unavailable")
        return False

    if pioneer.constructor is None:

        print("Construction aborted: constructor unavailable")
        return False

    base_coords = outpost.coords()

    base_x = base_coords[0]
    base_y = base_coords[1]

    print("Base coordinates:", base_x, base_y)

    print("Returning existing cargo to base")

    if not return_cargo_to_base(
        pioneer,
        outpost_id,
        base_x,
        base_y
    ):

        print("Construction aborted: existing cargo could not be returned")
        return False

    if not recover_battery(
        pioneer,
        outpost_id,
        base_x,
        base_y
    ):

        print("Construction aborted: initial battery recovery failed")
        return False

    jobs = collect_pending_jobs(
        blueprint
    )

    if excluded_ids:

        original_count = len(jobs)

        jobs = [
            job
            for job in jobs
            if job["id"] not in excluded_ids
        ]

        excluded_count = original_count - len(jobs)

        print("Excluded blueprints:", excluded_count)

    if not jobs:

        print("No pending construction jobs")

        if not return_to_base(
            pioneer,
            base_x,
            base_y
        ):

            print("Return to outpost failed")
            return False

        print("Pioneer returned to outpost")
        return True

    print("Pending construction jobs:", len(jobs))

    route = optimize_route(
        jobs,
        base_x,
        base_y
    )

    executed_count = 0
    skipped_count = 0
    batch_count = 0

    while route:

        batch_count += 1

        print("================================")
        print("Preparing material batch:", batch_count)

        batch_plan = plan_batch(
            pioneer,
            outpost_id,
            route,
            base_x,
            base_y,
            source_outpost_ids
        )

        if not batch_plan.get("success"):

            print(
                "Construction stopped:",
                batch_plan.get("message")
            )

            return False

        batch_jobs = batch_plan["jobs"]
        skipped_jobs = batch_plan.get("skipped_jobs", [])

        processed_ids = []

        for skipped_job in skipped_jobs:

            blueprint_id = skipped_job["id"]

            print(
                "Skipping unavailable material:",
                blueprint_id,
                skipped_job["item_id"],
                "Required:",
                skipped_job["required"],
                "Available:",
                skipped_job["available"]
            )

            skipped_count += 1
            processed_ids.append(blueprint_id)

        if not batch_jobs:

            if not processed_ids:

                print("Construction stopped: empty batch without skipped jobs")
                return False

            processed_set = set(processed_ids)

            route = [
                job
                for job in route
                if job["id"] not in processed_set
            ]

            continue

        print("Batch jobs:", len(batch_jobs))
        print("Skipped jobs:", len(skipped_jobs))
        print("Material source stops:", batch_plan["source_count"])
        print("Cargo count:", batch_plan["cargo_count"])
        print("Cargo capacity:", batch_plan["cargo_capacity"])
        print("Planned loading:", batch_plan["planned_load"])

        source_stops = batch_plan.get(
            "transfers",
            []
        )

        source_cursor = 0

        def travel_to_source(source_x, source_y):

            nonlocal source_cursor

            source_index = source_cursor

            for index in range(source_cursor, len(source_stops)):

                source = source_stops[index]

                if (
                    source["x"] == source_x
                    and source["y"] == source_y
                ):

                    source_index = index
                    break

            source_cursor = source_index + 1

            remaining_stops = []

            for source in source_stops[source_cursor:]:

                remaining_stops.append((
                    source["x"],
                    source["y"]
                ))

            for job in batch_jobs:

                remaining_stops.append((
                    job["x"],
                    job["y"]
                ))

            return travel_with_reserve(
                pioneer,
                source_x,
                source_y,
                base_x,
                base_y,
                outpost_id,
                remaining_stops
            )

        if not load_batch(
            pioneer,
            batch_plan,
            travel_to_source
        ):

            print("Construction stopped: material loading failed")
            return False

        load_skipped_jobs = batch_plan.get(
            "load_skipped_jobs",
            []
        )

        for skipped_job in load_skipped_jobs:

            blueprint_id = skipped_job["id"]

            print(
                "Skipping job: cargo could not be loaded",
                blueprint_id,
                skipped_job.get("item_id"),
                "Required:",
                skipped_job.get("required"),
                "Available:",
                skipped_job.get("available")
            )

            skipped_count += 1
            processed_ids.append(blueprint_id)

        if not batch_jobs:

            print("No jobs in this batch could be loaded")

            processed_set = set(processed_ids)

            route = [
                job
                for job in route
                if job["id"] not in processed_set
            ]

            continue

        for job_index, planned_job in enumerate(batch_jobs):

            blueprint_id = planned_job["id"]

            print("================================")
            print("Processing:", blueprint_id)

            state, job = find_job(
                blueprint,
                blueprint_id
            )

            if state == "active":

                print("Already active; skipping")
                skipped_count += 1
                processed_ids.append(blueprint_id)
                continue

            if state == "paused":

                print("Paused job; skipping")
                skipped_count += 1
                processed_ids.append(blueprint_id)
                continue

            if state is None:

                print("Blueprint not found; skipping")
                skipped_count += 1
                processed_ids.append(blueprint_id)
                continue

            target_x = job.position.x
            target_y = job.position.y

            item_id = job.required_item
            required_count = job.required_count

            print("Target:", target_x, target_y)
            print("Material:", item_id)
            print("Required count:", required_count)

            if item_id and required_count > 0:

                cargo_count = get_cargo_item_count(
                    pioneer,
                    item_id
                )

                if cargo_count is None:

                    print("Construction stopped: Cargo inspection failed")
                    return False

                if cargo_count < required_count:

                    print(
                        "Skipping construction: material unavailable in cargo",
                        item_id,
                        "Required:",
                        required_count,
                        "Cargo:",
                        cargo_count
                    )

                    skipped_count += 1
                    processed_ids.append(blueprint_id)
                    continue

            remaining_stops = []

            for remaining_job in batch_jobs[job_index + 1:]:

                remaining_stops.append((
                    remaining_job["x"],
                    remaining_job["y"]
                ))

            if not travel_with_reserve(
                pioneer,
                target_x,
                target_y,
                base_x,
                base_y,
                outpost_id,
                remaining_stops
            ):

                print("Construction stopped: navigation or battery failure")
                return False

            distance = pioneer.nav.get_distance_to(
                target_x,
                target_y
            )

            if distance > 2:

                print("Construction stopped: target not reached")
                return False

            stop(pioneer)

            print("Executing construction:", blueprint_id)

            start_wh = pioneer.battery.wh()

            result = pioneer.constructor.execute(
                blueprint_id
            )

            end_wh = pioneer.battery.wh()

            print(
                "Construction result:",
                result.status,
                result.message
            )

            print(
                "Construction energy:",
                round(start_wh - end_wh, 3),
                "Wh"
            )

            if result.status != "ok":

                print("Construction stopped: execution failed")
                return False

            executed_count += 1
            processed_ids.append(blueprint_id)

            inspect_job_state(
                blueprint,
                blueprint_id
            )

        processed_set = set(processed_ids)

        route = [
            job
            for job in route
            if job["id"] not in processed_set
        ]

    print("=== CONSTRUCTION RUN COMPLETED ===")
    print("Executed:", executed_count)
    print("Skipped:", skipped_count)
    print("Batches:", batch_count)

    print("Returning to outpost:", outpost_id)

    if not return_to_base(
        pioneer,
        base_x,
        base_y
    ):

        print("Construction completed, but return to outpost failed")
        return False

    print("Pioneer returned to outpost")

    print("Returning remaining cargo to base")

    if not return_cargo_to_base(
        pioneer,
        outpost_id,
        base_x,
        base_y
    ):

        print("Construction completed, but cargo return failed")
        return False

    return True