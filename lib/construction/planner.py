# ==========================================
# CONSTRUCTION PLANNER v1.0
# Construction job discovery and route optimization
# ==========================================


def build_order():

    jobs = [
        "thermal_cap_blueprint_1"
    ]

    for blueprint_number in range(14, 82):
        jobs.append(
            "pipe_blueprint_" + str(blueprint_number)
        )

    for blueprint_number in range(3, 71):
        jobs.append(
            "power_line_blueprint_" + str(blueprint_number)
        )

    return jobs


def find_job(blueprint, blueprint_id):

    for job in blueprint.pending_constructions():

        if job.id == blueprint_id:
            return "pending", job

    for job in blueprint.active_constructions():

        if job.id == blueprint_id:
            return "active", job

    for job in blueprint.paused_constructions():

        if job.id == blueprint_id:
            return "paused", job

    return None, None


def collect_pending_jobs(blueprint, blueprint_ids):

    pending = {}

    for job in blueprint.pending_constructions():
        pending[job.id] = job

    result = []

    for blueprint_id in blueprint_ids:

        job = pending.get(blueprint_id)

        if job is None:
            continue

        result.append({
            "id": job.id,
            "x": job.position.x,
            "y": job.position.y,
            "required_item": job.required_item,
            "required_count": job.required_count,
        })

    return result


def distance(x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1

    return (dx * dx + dy * dy) ** 0.5


def route_length(route, reference_x, reference_y):

    if not route:
        return 0

    total = 0

    previous_x = reference_x
    previous_y = reference_y

    for job in route:

        total += distance(
            previous_x,
            previous_y,
            job["x"],
            job["y"]
        )

        previous_x = job["x"]
        previous_y = job["y"]

    return total


def nearest_neighbor(jobs, reference_x, reference_y):

    remaining = list(jobs)
    route = []

    current_x = reference_x
    current_y = reference_y

    while remaining:

        nearest = None
        nearest_distance = None

        for job in remaining:

            current_distance = distance(
                current_x,
                current_y,
                job["x"],
                job["y"]
            )

            if (
                nearest is None
                or current_distance < nearest_distance
            ):

                nearest = job
                nearest_distance = current_distance

        route.append(nearest)
        remaining.remove(nearest)

        current_x = nearest["x"]
        current_y = nearest["y"]

    return route


def improve_route_2opt(route, reference_x, reference_y):

    route = list(route)

    if len(route) < 3:
        return route

    improved = True

    while improved:

        improved = False

        for i in range(len(route) - 1):

            if i == 0:

                previous_x = reference_x
                previous_y = reference_y

            else:

                previous_x = route[i - 1]["x"]
                previous_y = route[i - 1]["y"]

            for j in range(i + 1, len(route)):

                current_before = distance(
                    previous_x,
                    previous_y,
                    route[i]["x"],
                    route[i]["y"]
                )

                current_after = distance(
                    previous_x,
                    previous_y,
                    route[j]["x"],
                    route[j]["y"]
                )

                if j + 1 < len(route):

                    next_x = route[j + 1]["x"]
                    next_y = route[j + 1]["y"]

                    current_before += distance(
                        route[j]["x"],
                        route[j]["y"],
                        next_x,
                        next_y
                    )

                    current_after += distance(
                        route[i]["x"],
                        route[i]["y"],
                        next_x,
                        next_y
                    )

                if current_after + 0.000001 < current_before:

                    route[i:j + 1] = reversed(
                        route[i:j + 1]
                    )

                    improved = True

                    break

            if improved:
                break

    return route


def optimize_route(jobs, reference_x, reference_y):

    initial_route = nearest_neighbor(
        jobs,
        reference_x,
        reference_y
    )

    optimized_route = improve_route_2opt(
        initial_route,
        reference_x,
        reference_y
    )

    print(
        "Route distance:",
        round(
            route_length(
                optimized_route,
                reference_x,
                reference_y
            ),
            2
        )
    )

    return optimized_route