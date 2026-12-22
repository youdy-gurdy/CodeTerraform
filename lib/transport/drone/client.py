# ==========================================
# DRONE CLIENT v1.1
#
# DESIGN:
# - Request permission before unloading at a Depot.
# - Retry unload requests while the Depot is busy.
# - Ignore unrelated responses on the shared Drone channel.
# - Validate the matching Depot response.
# - Execute the caller's unload operation.
# - Undock before sending the completion message.
# - Let the Depot detect departure if undocking fails.
# ==========================================

from transport.drone.depot.communication import (
    receive_response,
    send_unload_request,
    send_unload_complete,
    validate_response,
)

from transport.drone import navigation
from transport.drone.status import is_stalled


DEFAULT_POLL_INTERVAL = 5


def unload_with_permission(
    drone,
    depot_id,
    unload_fn,
    poll_interval=DEFAULT_POLL_INTERVAL
):

    if not callable(unload_fn):
        print("DEPOT UNLOAD: INVALID UNLOAD FUNCTION")
        return False

    comms = get_component("comms")

    if comms is None:
        print("DEPOT UNLOAD: SIGNAL BUS NOT FOUND")
        return False

    request = send_unload_request(
        comms,
        depot_id,
        drone
    )

    if not request.get("success"):
        print(
            "DEPOT UNLOAD REQUEST FAILED:",
            request.get("status")
        )
        return False

    print("DEPOT UNLOAD: WAITING FOR PERMISSION")

    while True:

        if is_stalled(drone):
            print(
                "DEPOT UNLOAD PERMISSION WAIT STOPPED:",
                drone.status()
            )
            return False

        response = receive_response(
            comms,
            drone
        )

        if response is None:
            sleep(poll_interval)
            continue

        if not response.get("success"):

            print(
                "DEPOT UNLOAD RESPONSE FAILED:",
                response.get("status")
            )
            return False

        message = response.get("message")

        if not isinstance(message, dict):

            print(
                "DEPOT UNLOAD RESPONSE FAILED:",
                "invalid_message"
            )
            return False

        response_type = message.get("type")

        if response_type != "unload_permission":

            print(
                "DEPOT UNLOAD: IGNORING UNRELATED RESPONSE:",
                response_type
            )

            continue

        if message.get("drone_id") != getattr(drone, "id", None):

            print(
                "DEPOT UNLOAD: IGNORING RESPONSE FOR ANOTHER DRONE:",
                message.get("drone_id")
            )

            continue

        if message.get("depot_id") != depot_id:

            print(
                "DEPOT UNLOAD: IGNORING RESPONSE FROM ANOTHER DEPOT:",
                message.get("depot_id")
            )

            continue

        validated = validate_response(
            response,
            "unload_permission",
            drone,
            depot_id
        )

        if not validated.get("success"):

            print(
                "DEPOT UNLOAD RESPONSE FAILED:",
                validated.get("status")
            )
            return False

        permission = validated.get("message", {})
        permission_status = permission.get("status")

        if permission_status == "denied":

            denial_message = permission.get("message", "")

            if denial_message == "Depot is busy":

                print(
                    "DEPOT UNLOAD: DEPOT BUSY, RETRYING IN",
                    poll_interval,
                    "SECONDS"
                )

                sleep(poll_interval)

                request = send_unload_request(
                    comms,
                    depot_id,
                    drone
                )

                if not request.get("success"):
                    print(
                        "DEPOT UNLOAD REQUEST FAILED:",
                        request.get("status")
                    )
                    return False

                continue

            print(
                "DEPOT UNLOAD DENIED:",
                denial_message
            )
            return False

        if permission_status != "granted":

            print(
                "DEPOT UNLOAD INVALID PERMISSION:",
                permission_status
            )
            return False

        break

    print("DEPOT UNLOAD: PERMISSION GRANTED")

    unload_success = False

    try:
        unload_success = bool(unload_fn())

    except Exception as error:
        print(
            "DEPOT UNLOAD OPERATION ERROR:",
            str(error)
        )

    if not unload_success:
        print("DEPOT UNLOAD: OPERATION FAILED")

    # Leave the Depot before notifying completion.
    # If undocking fails, the Depot retains the lock and
    # releases it after it detects the Drone's departure.
    if not navigation.undock(
        drone,
        poll_interval
    ):
        print(
            "DEPOT UNLOAD: UNDOCK FAILED:",
            drone.status()
        )
        return False

    completion_status = (
        "completed"
        if unload_success
        else "failed"
    )

    completion = send_unload_complete(
        comms,
        depot_id,
        drone,
        status=completion_status,
        message=(
            "Unload completed"
            if unload_success
            else "Unload operation failed"
        )
    )

    if not completion.get("success"):
        print(
            "DEPOT UNLOAD COMPLETION MESSAGE FAILED:",
            completion.get("status")
        )

        # The Drone has already departed. The Depot can
        # release its lock through its docking-state check.
        return unload_success

    print(
        "DEPOT UNLOAD COMPLETION SENT:",
        completion_status
    )

    return unload_success
