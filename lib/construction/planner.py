# ==========================================
# CONSTRUCTION PLANNER v1.0
# Fast nearest-neighbor construction route planning
# ==========================================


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


def collect_pending_jobs(blueprint):

    result = []

    for job in blueprint.pending_constructions():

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

    count = len(jobs)

    if count == 0:
        return []

    visited = [False] * count
    route = []

    current_x = reference_x
    current_y = reference_y

    for _ in range(count):

        nearest_index = -1
        nearest_distance = None

        for index in range(count):

            if visited[index]:
                continue

            job = jobs[index]

            dx = job["x"] - current_x
            dy = job["y"] - current_y

            current_distance = dx * dx + dy * dy

            if (
                nearest_index == -1
                or current_distance < nearest_distance
            ):

                nearest_index = index
                nearest_distance = current_distance

        if nearest_index == -1:
            break

        nearest = jobs[nearest_index]

        visited[nearest_index] = True
        route.append(nearest)

        current_x = nearest["x"]
        current_y = nearest["y"]

    return route


def optimize_route(jobs, reference_x, reference_y):

    optimized_route = nearest_neighbor(
        jobs,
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
