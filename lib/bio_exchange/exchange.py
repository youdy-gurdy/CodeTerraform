# ==========================================
# BIO EXCHANGE
# ORDER ASSIGNMENT AND DELIVERY
# ==========================================

from .orders import (
    get_biome_orders,
    get_remaining_requirements,
)


# ==========================================
# ORDER ASSIGNMENT
# ==========================================

def assign_next_order(exchange):

    for order in get_biome_orders(exchange):

        if not get_remaining_requirements(order):
            continue

        print(
            "CANDIDATE ORDER:",
            order.id
        )

        print(
            "REMAINING:",
            get_remaining_requirements(order)
        )

        result = exchange.set_order(
            order.id
        )

        print(
            "SET ORDER RESULT:",
            result.status
        )

        if result.status == "ok":

            return {
                "status": "assigned",
                "order_id": order.id,
                "message": "Bio order assigned",
            }

        if result.status == "completed":
            continue

        return {
            "status": result.status,
            "order_id": order.id,
            "message": "Bio order assignment failed",
        }

    return {
        "status": "no_order",
        "order_id": None,
        "message": "No unfinished order available",
    }


# ==========================================
# ORDER CLEANUP
# ==========================================

def clear_completed_order(exchange, order):

    result = exchange.clear_order()

    print(
        "CLEAR COMPLETED ORDER:",
        result.status
    )

    if result.status == "ok":

        return {
            "status": "cleared",
            "order_id": order.id,
            "message": "Completed order cleared",
        }

    return {
        "status": result.status,
        "order_id": order.id,
        "message": "Failed to clear completed order",
    }


# ==========================================
# ACTIVE ORDER REPORT
# ==========================================

def report_active_order(exchange):

    order = exchange.active_order()

    if order is None:
        return "no_active_order"

    remaining = get_remaining_requirements(
        order
    )

    target_glow = getattr(
        order,
        "target_glow",
        None
    )

    print("------------------------------------------")
    print("ACTIVE ORDER:", order.id)
    print("STATUS:", order.status)
    print("BIOME:", order.biome)
    print("REQUIRED:", order.requires)
    print("DELIVERED:", order.delivered)
    print("IN TRANSIT:", order.in_transit)
    print("REMAINING:", remaining)
    print("TARGET GLOW:", target_glow)
    print("------------------------------------------")

    return "active"


# ==========================================
# DELIVERY
# ==========================================

def deliver_one(exchange):

    order = exchange.active_order()

    if order is None:

        return {
            "status": "no_active",
            "order_id": None,
            "message": "No active order",
        }

    # --------------------------------------
    # Check InputSlot before delivery.
    # --------------------------------------

    try:
        stacks = exchange.input.stacks()

    except Exception as error:

        print(
            "BIO EXCHANGE INPUT READ FAILED:",
            str(error)
        )

        return {
            "status": "input_read_error",
            "order_id": order.id,
            "message": str(error),
        }

    has_samples = False

    for stack in stacks:

        if stack.count <= 0:
            continue

        has_samples = True

        print("------------------------------------------")
        print("DELIVERY CANDIDATE:", stack.id)
        print("COUNT:", stack.count)
        print("PROPERTIES:", stack.properties)

    if not has_samples:

        return {
            "status": "input_empty",
            "order_id": order.id,
            "message": "Bio Exchange InputSlot is empty",
        }

    # --------------------------------------
    # Deliver to active order.
    # --------------------------------------

    print(
        "DELIVERING TO ORDER:",
        order.id
    )

    result = exchange.deliver()

    print(
        "BIO EXCHANGE DELIVERY RESULT:",
        result.status
    )

    if hasattr(result, "message"):

        print(
            "DELIVERY MESSAGE:",
            result.message
        )

    return {
        "status": result.status,
        "order_id": order.id,
        "message": "Bio Exchange delivery result",
    }


# ==========================================
# MAIN PROCESS
# ==========================================

def process_once(exchange):

    order = exchange.active_order()

    # --------------------------------------
    # Clear completed order.
    # --------------------------------------

    if order is not None and order.status == "complete":

        clear_result = clear_completed_order(
            exchange,
            order
        )

        if clear_result["status"] != "cleared":
            return clear_result

        order = None

    # --------------------------------------
    # Assign next unfinished order.
    # --------------------------------------

    if order is None:

        assignment = assign_next_order(
            exchange
        )

        if assignment["status"] != "assigned":
            return assignment

        order = exchange.active_order()

        if order is None:

            return {
                "status": "no_active",
                "order_id": assignment["order_id"],
                "message": "Assigned order could not be retrieved",
            }

    # --------------------------------------
    # Report active order.
    # --------------------------------------

    report_active_order(
        exchange
    )

    # --------------------------------------
    # Deliver pending samples.
    # --------------------------------------

    return deliver_one(
        exchange
    )


# ==========================================
# MAIN LOOP
# ==========================================

def run(exchange, poll_interval):

    print("=== BIO EXCHANGE v1.3 ===")
    print("BIO EXCHANGE:", exchange.id)
    print("OUTPOST:", exchange.outpost.id)
    print("BIOME:", exchange.outpost.biome)

    while True:

        result = process_once(
            exchange
        )

        status = result["status"]

        print("------------------------------------------")
        print("BIO EXCHANGE PROCESS:", status)
        print("ORDER:", result.get("order_id"))
        print("MESSAGE:", result.get("message"))
        print("------------------------------------------")

        if status == "input_empty":

            exchange.set_status(
                "Waiting for Bio Lab or Luminizer output"
            )

        elif status == "no_order":

            exchange.set_status(
                "Waiting for unfinished biome order"
            )

        elif status == "no_active":

            exchange.set_status(
                "No active Bio Exchange order",
                "warn"
            )

        elif status == "ok":

            exchange.set_status(
                "Bio Exchange delivery completed"
            )

        elif status in (
            "assigned",
            "cleared",
        ):

            exchange.set_status(
                "Bio Exchange order updated"
            )

        else:

            exchange.set_status(
                "Bio Exchange: " + str(status),
                "warn"
            )

        sleep(poll_interval)