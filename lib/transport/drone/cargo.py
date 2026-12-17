# ==========================================
# DRONE CARGO v1.1
# Unified cargo operations
# ==========================================

DEFAULT_POLL_INTERVAL = 5


def contents(drone):
    return drone.cargo.contents()


def count(drone, item_id):
    return contents(drone).get(item_id, 0)


def items(drone):

    found = []

    for item_id, amount in contents(drone).items():

        if amount > 0:
            found.append(item_id)

    return found


def total_count(drone):

    total = 0

    for amount in contents(drone).values():

        if amount > 0:
            total += amount

    return total


def capacity(drone):
    return drone.cargo.capacity()


def space_for(drone, item_id):
    return drone.cargo.space_for(item_id)


def load(drone, item_id, amount):

    if amount <= 0:
        return 0

    available = space_for(
        drone,
        item_id
    )

    load_amount = min(
        amount,
        available
    )

    if load_amount <= 0:
        return 0

    result = drone.cargo.load(
        item_id,
        load_amount
    )

    return result.moved


def unload(drone, item_id, amount):

    if amount <= 0:
        return 0

    before = count(
        drone,
        item_id
    )

    if before <= 0:
        return 0

    drone.cargo.unload(
        item_id,
        min(amount, before)
    )

    after = count(
        drone,
        item_id
    )

    return max(
        0,
        before - after
    )


def unload_until_empty(
    drone,
    item_id,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    while True:

        remaining = count(
            drone,
            item_id
        )

        if remaining <= 0:
            return True

        moved = unload(
            drone,
            item_id,
            remaining
        )

        if moved <= 0:
            sleep(poll_interval)
