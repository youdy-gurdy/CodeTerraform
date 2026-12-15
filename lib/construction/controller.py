# ==========================================
# CONSTRUCTION CONTROLLER v1.7
# Battery-aware construction with scoped material sources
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

from storage.integrations.pioneer import (
    deliver_cargo,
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


def return_cargo_to_base(pioneer, outpost_id):

    result = deliver_cargo(
        outpost_id,
        pioneer_id=pioneer.id
    )

    if not result.get("success"):

        print(
            "Cargo return failed:",
            result.get("status"),
            result.get("message")
        )

        return False

    remaining, status = get_pioneer_cargo(
        pioneer
    )

    if status != "ok":

        print("Cargo return verification failed:", status)
        return False

    if remaining:

        print(
            "Cargo return incomplete:",
            remaining
        )

        return False

    print("Cargo returned to base:", result.get("status"))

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

    print("=== CONSTRUCTION CONTROLLER V1.7 ===")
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

    if not recover_battery(
        pioneer,
        outpost_id,
        base_x,
        base_y
    ):

        print("Construction aborted: initial battery recovery failed")
        return False

    print("Returning existing cargo to base")

    if not return_cargo_to_base(
        pioneer,
        outpost_id
    ):

        print("Construction aborted: existing cargo could not be returned")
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
        outpost_id
    ):

        print("Construction completed, but cargo return failed")
        return False

    return True