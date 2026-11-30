# ==========================================
# PRODUCTION
# MANUAL ORDERS v1.1
#
# DESIGN:
# - Receive manual production orders and maintain a FIFO queue.
# ==========================================


def create_order_id(clock, order_counter):

    order_counter += 1

    order_id = (
        "manual_"
        + str(clock.get_day())
        + "_"
        + str(clock.tick())
        + "_"
        + str(order_counter)
    )

    return order_id, order_counter


def find_order(manual_queue, order_id):

    for order in manual_queue:

        if order["order_id"] == order_id:
            return order

    return None


def get_in_flight_quantity(
    order_id,
    active_requests
):

    total = 0

    for request in active_requests.values():

        if request.get("order_id") != order_id:
            continue

        total += request.get("expected_output", 0)

    return total


def update_order_progress(
    order,
    active_requests
):

    in_flight = get_in_flight_quantity(
        order["order_id"],
        active_requests
    )

    order["in_flight_quantity"] = in_flight

    planned = order.get("planned_quantity")

    if planned is None:
        order["remaining_quantity"] = order["requested_quantity"]
    else:
        order["remaining_quantity"] = max(
            0,
            planned
            - order["delivered_quantity"]
            - in_flight
        )


def process_manual_orders(
    comms,
    channel,
    manual_queue,
    active_requests,
    clock,
    order_counter,
    receive_messages
):

    messages = receive_messages(
        comms,
        channel
    )

    for message in messages:

        action = message.get("action")

        if action == "produce":

            item_id = message.get("item")
            quantity = message.get("quantity")
            order_id = message.get("order_id")

            if not isinstance(item_id, str) or not item_id:
                print("INVALID MANUAL ORDER ITEM")
                continue

            if (
                not isinstance(quantity, int)
                or isinstance(quantity, bool)
                or quantity <= 0
            ):
                print(
                    "INVALID MANUAL ORDER QUANTITY:",
                    quantity
                )
                continue

            if order_id is None:
                order_id, order_counter = create_order_id(
                    clock,
                    order_counter
                )

            if not isinstance(order_id, str) or not order_id:
                print("INVALID MANUAL ORDER ID")
                continue

            if find_order(manual_queue, order_id) is not None:
                print(
                    "DUPLICATE MANUAL ORDER:",
                    order_id
                )
                continue

            manual_queue.append({
                "order_id": order_id,
                "item": item_id,
                "requested_quantity": quantity,
                "planned_quantity": None,
                "remaining_quantity": quantity,
                "in_flight_quantity": 0,
                "delivered_quantity": 0,
                "cancelled": False,
                "status": "pending",
            })

            print(
                "MANUAL ORDER RECEIVED:",
                "ORDER =", order_id,
                "ITEM =", item_id,
                "QUANTITY =", quantity
            )

            continue

        if action == "cancel":

            order_id = message.get("order_id")

            if not isinstance(order_id, str) or not order_id:
                print("INVALID MANUAL CANCELLATION")
                continue

            order = find_order(
                manual_queue,
                order_id
            )

            if order is None:
                print(
                    "MANUAL ORDER NOT FOUND:",
                    order_id
                )
                continue

            if order["cancelled"]:
                continue

            order["cancelled"] = True
            order["remaining_quantity"] = 0
            order["status"] = "cancelling"

            update_order_progress(
                order,
                active_requests
            )

            print(
                "MANUAL ORDER CANCELLATION:",
                "ORDER =", order_id,
                "IN FLIGHT =", order["in_flight_quantity"]
            )

            continue

        print(
            "UNKNOWN MANUAL ORDER ACTION:",
            action
        )

    return order_counter


def remove_finished_orders(
    manual_queue,
    active_requests
):

    remaining_orders = []

    for order in manual_queue:

        update_order_progress(
            order,
            active_requests
        )

        in_flight = order["in_flight_quantity"]

        if order["cancelled"] and in_flight == 0:

            print(
                "MANUAL ORDER CANCELLED:",
                order["order_id"]
            )

            continue

        if (
            not order["cancelled"]
            and order["planned_quantity"] is not None
            and order["delivered_quantity"]
            >= order["planned_quantity"]
            and in_flight == 0
        ):

            order["status"] = "completed"

            print(
                "MANUAL ORDER COMPLETED:",
                "ORDER =", order["order_id"],
                "ITEM =", order["item"],
                "REQUESTED =", order["requested_quantity"],
                "DELIVERED =", order["delivered_quantity"]
            )

            continue

        remaining_orders.append(order)

    manual_queue[:] = remaining_orders