# ==========================================
# PRODUCTION
# MANAGER CONTROLLER v1.1
#
# DESIGN:
# - Coordinate worker availability and production results.
# ==========================================


def find_available_machine(
    machine_type,
    machines,
    active_requests,
    worker_status,
    is_worker_available
):

    for machine in machines:

        if machine["type"] != machine_type:
            continue

        machine_id = machine["id"]

        if machine_id in active_requests:
            continue

        status = worker_status.get(machine_id)

        if status is None:
            continue

        if not is_worker_available(
            status.get("data"),
            machine_type
        ):
            continue

        return machine

    return None


def process_results(
    comms,
    result_channel,
    active_requests,
    worker_status,
    cycle,
    receive_messages,
    manual_queue=None
):

    for message in receive_messages(
        comms,
        result_channel
    ):

        machine_id = message.get("machine_id")
        request_id = message.get("request_id")
        status = message.get("status")

        request = active_requests.get(machine_id)

        if request is None:
            continue

        if request_id != request["request_id"]:
            continue

        if status == "accepted":
            continue

        if status == "completed":

            delivered = message.get("delivered_count", 0)
            expected = request["expected_output"]

            if delivered != expected:

                print(
                    "DELIVERY COUNT MISMATCH:",
                    delivered,
                    "EXPECTED:",
                    expected
                )

                request["completion_mismatch"] = True
                continue

            print(
                "PRODUCTION COMPLETED:",
                request["item"],
                "MACHINE:",
                machine_id,
                "DELIVERED:",
                delivered
            )

            order_id = request.get("order_id")

            if order_id is not None and manual_queue is not None:

                for order in manual_queue:

                    if order["order_id"] != order_id:
                        continue

                    order["delivered_quantity"] += delivered

                    print(
                        "MANUAL ORDER PROGRESS:",
                        "ORDER =", order_id,
                        "DELIVERED =", order["delivered_quantity"],
                        "PLANNED =", order["planned_quantity"]
                    )

                    break

            status_entry = worker_status.get(machine_id)

            if status_entry is not None:

                data = dict(
                    status_entry.get("data", {})
                )

                data["running"] = False
                data["active_request"] = None

                status_entry["data"] = data
                status_entry["last_seen"] = cycle

            del active_requests[machine_id]

            print(
                "WORKER RELEASED:",
                machine_id,
                "NEXT DISPATCH AVAILABLE"
            )

            continue

        if status == "failed":

            print(
                "PRODUCTION FAILED:",
                request["item"],
                message.get("message")
            )

            request["failed"] = True
            continue

        if status == "busy":

            print(
                "WORKER BUSY:",
                machine_id
            )

            request["failed"] = True