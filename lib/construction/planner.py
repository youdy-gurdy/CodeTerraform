# ==========================================
# CONSTRUCTION PLANNER v1.1
# Spatial-grid nearest-neighbor route planning
# ==========================================

GRID_CELL_SIZE = 100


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


def build_spatial_grid(jobs):

    grid = {}
    max_cell_x = 0
    max_cell_y = 0
    min_cell_x = 0
    min_cell_y = 0

    for index, job in enumerate(jobs):

        cell_x = int(job["x"] // GRID_CELL_SIZE)
        cell_y = int(job["y"] // GRID_CELL_SIZE)

        cell = (cell_x, cell_y)

        grid.setdefault(cell, []).append(index)

        if index == 0:
            min_cell_x = cell_x
            max_cell_x = cell_x
            min_cell_y = cell_y
            max_cell_y = cell_y
        else:
            min_cell_x = min(min_cell_x, cell_x)
            max_cell_x = max(max_cell_x, cell_x)
            min_cell_y = min(min_cell_y, cell_y)
            max_cell_y = max(max_cell_y, cell_y)

    return grid, min_cell_x, max_cell_x, min_cell_y, max_cell_y


def nearest_neighbor(jobs, reference_x, reference_y):

    count = len(jobs)

    if count == 0:
        return []

    grid, min_cell_x, max_cell_x, min_cell_y, max_cell_y = (
        build_spatial_grid(jobs)
    )

    remaining_by_cell = {
        cell: list(indices)
        for cell, indices in grid.items()
    }

    current_x = reference_x
    current_y = reference_y

    current_cell_x = int(current_x // GRID_CELL_SIZE)
    current_cell_y = int(current_y // GRID_CELL_SIZE)

    route = []

    while len(route) < count:

        nearest_index = -1
        nearest_distance = None

        max_radius = max(
            abs(current_cell_x - min_cell_x),
            abs(current_cell_x - max_cell_x),
            abs(current_cell_y - min_cell_y),
            abs(current_cell_y - max_cell_y)
        )

        radius = 0

        # Always inspect the current cell and its immediate neighbors.
        while radius <= max_radius and (
            nearest_index == -1 or radius < 1
        ):

            for offset_x in range(-radius, radius + 1):

                for offset_y in range(-radius, radius + 1):

                    if radius > 0 and (
                        abs(offset_x) != radius
                        and abs(offset_y) != radius
                    ):
                        continue

                    cell = (
                        current_cell_x + offset_x,
                        current_cell_y + offset_y
                    )

                    indices = remaining_by_cell.get(cell)

                    if not indices:
                        continue

                    for index in indices:

                        job = jobs[index]

                        dx = job["x"] - current_x
                        dy = job["y"] - current_y

                        current_distance = (
                            dx * dx + dy * dy
                        )

                        if (
                            nearest_index == -1
                            or current_distance < nearest_distance
                        ):

                            nearest_index = index
                            nearest_distance = current_distance

            radius += 1

        if nearest_index == -1:
            break

        nearest = jobs[nearest_index]
        route.append(nearest)

        selected_cell = (
            int(nearest["x"] // GRID_CELL_SIZE),
            int(nearest["y"] // GRID_CELL_SIZE)
        )

        selected_indices = remaining_by_cell[selected_cell]
        selected_indices.remove(nearest_index)

        if not selected_indices:
            del remaining_by_cell[selected_cell]

        current_x = nearest["x"]
        current_y = nearest["y"]

        current_cell_x = int(current_x // GRID_CELL_SIZE)
        current_cell_y = int(current_y // GRID_CELL_SIZE)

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
