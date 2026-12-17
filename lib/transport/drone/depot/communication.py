# ==========================================
# DRONE DEPOT
# COMMUNICATION v1.0
#
# DESIGN:
# - Send supply and unload requests to a Depot.
# - Receive all response types through one function.
# - Use one request channel per Depot.
# - Use one result channel per Drone.
# - Keep Signal Bus operations independent from storage transfers.
# - Do not consume responses through type-specific receivers.
# ==========================================


# ==========================================
# VALIDATION
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def validate_identifier(value, name):

    if not isinstance(value, str) or not value:
        raise ValueError("{} is required".format(name))

    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_.:-"
    )

    for character in value:

        if character not in allowed:
            raise ValueError(
                "{} contains an invalid character".format(name)
            )

    return value


def validate_quantity(quantity):

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):
        raise ValueError(
            "Quantity must be a positive integer"
        )

    return quantity


def get_channels(depot_id, drone_id):

    validate_identifier(
        depot_id,
        "depot_id"
    )

    validate_identifier(
        drone_id,
        "drone_id"
    )

    request_channel = (
        "depot.{}.request".format(depot_id)
    )

    result_channel = (
        "drone.{}.result".format(drone_id)
    )

    if len(request_channel) > 64:
        raise ValueError(
            "Depot request channel is too long"
        )

    if len(result_channel) > 64:
        raise ValueError(
            "Drone result channel is too long"
        )

    return {
        "request": request_channel,
        "result": result_channel,
    }


def get_drone_id(drone):

    if isinstance(drone, str):
        drone_id = drone
    else:
        drone_id = get_value(drone, "id")

    return validate_identifier(
        drone_id,
        "drone_id"
    )


# ==========================================
# SIGNAL BUS
# ==========================================

def send_message(comms, channel, payload):

    if comms is None:
        return {
            "success": False,
            "status": "comms_unavailable",
            "message": "Signal Bus is unavailable",
        }

    try:

        result = comms.send(
            channel,
            payload
        )

        status = get_value(
            result,
            "status"
        )

        if status != "ok":

            return {
                "success": False,
                "status": status or "send_failed",
                "message": "Signal Bus send failed",
            }

        return {
            "success": True,
            "status": "ok",
            "message_id": get_value(
                result,
                "message_id"
            ),
        }

    except Exception as error:

        return {
            "success": False,
            "status": "send_error",
            "message": str(error),
        }


def receive_response(comms, drone):

    if comms is None:
        return {
            "success": False,
            "status": "comms_unavailable",
            "message": "Signal Bus is unavailable",
        }

    try:

        drone_id = get_drone_id(drone)

        result_channel = (
            "drone.{}.result".format(drone_id)
        )

        if len(result_channel) > 64:
            raise ValueError(
                "Drone result channel is too long"
            )

        received = comms.receive(
            result_channel
        )

        if received is None:
            return None

        status = get_value(
            received,
            "status"
        )

        if status == "empty":
            return None

        packet = get_value(
            received,
            "packet"
        )

        if packet is None:

            if status is None:
                return None

            return {
                "success": False,
                "status": status,
                "message": "Signal Bus receive failed",
            }

        value = get_value(
            packet,
            "value"
        )

        if not isinstance(value, dict):

            return {
                "success": False,
                "status": "invalid_message",
                "message": "Response payload must be a dictionary",
            }

        return {
            "success": True,
            "status": "ok",
            "message": value,
        }

    except Exception as error:

        return {
            "success": False,
            "status": "receive_error",
            "message": str(error),
        }


# ==========================================
# REQUEST
# ==========================================

def send_request(
    comms,
    depot_id,
    drone,
    payload
):

    try:

        drone_id = get_drone_id(drone)

        channels = get_channels(
            depot_id,
            drone_id
        )

        message = dict(payload)

        message["drone_id"] = drone_id
        message["depot_id"] = depot_id
        message["reply_channel"] = channels["result"]

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    return send_message(
        comms,
        channels["request"],
        message
    )


# ==========================================
# SUPPLY REQUEST
# ==========================================

def send_supply_request(
    comms,
    depot_id,
    drone,
    item_id,
    quantity
):

    try:

        validate_identifier(
            item_id,
            "item_id"
        )

        validate_quantity(quantity)

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    return send_request(
        comms,
        depot_id,
        drone,
        {
            "type": "supply_request",
            "item_id": item_id,
            "quantity": quantity,
        }
    )


# ==========================================
# UNLOAD REQUEST
# ==========================================

def send_unload_request(
    comms,
    depot_id,
    drone
):

    return send_request(
        comms,
        depot_id,
        drone,
        {
            "type": "unload_request",
        }
    )


# ==========================================
# UNLOAD COMPLETE
# ==========================================

def send_unload_complete(
    comms,
    depot_id,
    drone,
    status="completed",
    message=""
):

    if status not in (
        "completed",
        "failed"
    ):

        return {
            "success": False,
            "status": "invalid_status",
            "message": "Invalid unload completion status",
        }

    if not isinstance(message, str):

        return {
            "success": False,
            "status": "invalid_message",
            "message": "Completion message must be a string",
        }

    return send_request(
        comms,
        depot_id,
        drone,
        {
            "type": "unload_complete",
            "status": status,
            "message": message,
        }
    )


# ==========================================
# RESPONSE HELPERS
# ==========================================

def get_response_type(response):

    if response is None:
        return None

    if not response.get("success"):
        return None

    message = response.get("message")

    if not isinstance(message, dict):
        return None

    return message.get("type")


def validate_response(
    response,
    expected_type,
    drone,
    depot_id
):

    if response is None:
        return None

    if not response.get("success"):
        return response

    message = response.get("message")

    if not isinstance(message, dict):
        return {
            "success": False,
            "status": "invalid_response",
            "message": "Invalid response payload",
        }

    try:

        drone_id = get_drone_id(drone)

        validate_identifier(
            depot_id,
            "depot_id"
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    if message.get("type") != expected_type:

        return {
            "success": False,
            "status": "unexpected_message",
            "message": "Unexpected response type",
            "received": message,
        }

    if message.get("drone_id") != drone_id:

        return {
            "success": False,
            "status": "drone_mismatch",
            "message": "Response Drone ID does not match",
        }

    if message.get("depot_id") != depot_id:

        return {
            "success": False,
            "status": "depot_mismatch",
            "message": "Response Depot ID does not match",
        }

    return {
        "success": True,
        "status": "ok",
        "message": message,
    }
