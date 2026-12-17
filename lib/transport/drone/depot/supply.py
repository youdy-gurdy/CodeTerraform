
# ==========================================
# DEPOT SUPPLY COMMUNICATION v1.0
#
# DESIGN:
# - Send generic drone supply requests to a Depot.
# - Receive supply results from a Depot.
# - Request permission before unloading cargo.
# - Notify the Depot when unloading is complete.
# - Use Signal Bus queues for all communication.
# - Keep request handling non-blocking.
# ==========================================


# ==========================================
# CHANNELS
# ==========================================

DEPOT_REQUEST_PREFIX = "depot."
DEPOT_REQUEST_SUFFIX = ".request"

DRONE_RESULT_PREFIX = "drone."
DRONE_RESULT_SUFFIX = ".result"


# ==========================================
# VALIDATION
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_drone_id(drone):

    if isinstance(drone, str):
        drone_id = drone
    else:
        drone_id = get_value(drone, "id")

    if not isinstance(drone_id, str) or not drone_id:
        raise ValueError("Invalid Drone ID")

    return drone_id


def validate_identifier(value):

    if not isinstance(value, str) or not value:
        return False

    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_.:-"
    )

    for character in value:

        if character not in allowed:
            return False

    return True


def validate_channel(channel):

    if not isinstance(channel, str):
        return False

    if not channel or len(channel) > 64:
        return False

    return validate_identifier(channel)


def get_channels(drone, depot_id):

    drone_id = get_drone_id(drone)

    if not validate_identifier(drone_id):
        raise ValueError("Invalid Drone ID")

    if not validate_identifier(depot_id):
        raise ValueError("Invalid Depot ID")

    request_channel = (
        DEPOT_REQUEST_PREFIX
        + depot_id
        + DEPOT_REQUEST_SUFFIX
    )

    result_channel = (
        DRONE_RESULT_PREFIX
        + drone_id
        + DRONE_RESULT_SUFFIX
    )

    if not validate_channel(request_channel):
        raise ValueError("Invalid Depot request channel")

    if not validate_channel(result_channel):
        raise ValueError("Invalid Drone result channel")

    return {
        "drone_id": drone_id,
        "depot_id": depot_id,
        "request_channel": request_channel,
        "result_channel": result_channel,
    }


def validate_quantity(quantity):

    return (
        isinstance(quantity, int)
        and not isinstance(quantity, bool)
        and quantity > 0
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

    if not validate_channel(channel):
        return {
            "success": False,
            "status": "invalid_channel",
            "message": "Invalid Signal Bus channel",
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
                "message": get_value(
                    result,
                    "message",
                    "Signal Bus send failed"
                ),
            }

        return {
            "success": True,
            "status": "ok",
            "message": "Message sent",
        }

    except Exception as error:

        return {
            "success": False,
            "status": "send_error",
            "message": str(error),
        }


def receive_message(comms, channel):

    if comms is None:
        return {
            "success": False,
            "status": "comms_unavailable",
            "message": "Signal Bus is unavailable",
        }

    if not validate_channel(channel):
        return {
            "success": False,
            "status": "invalid_channel",
            "message": "Invalid Signal Bus channel",
        }

    try:

        received = comms.receive(channel)

        if received is None:
            return None

        packet = get_value(
            received,
            "packet"
        )

        if packet is None:

            status = get_value(
                received,
                "status"
            )

            if status == "empty":
                return None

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
                "message": "Received message is not a dictionary",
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
# RESPONSE VALIDATION
# ==========================================

def validate_response(
    response,
    expected_type,
    drone_id,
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


# ==========================================
# SUPPLY REQUEST
# ==========================================

def send_supply_request(
    comms,
    drone,
    depot_id,
    item_id,
    quantity
):

    if not isinstance(item_id, str) or not item_id:

        return {
            "success": False,
            "status": "invalid_item",
            "message": "Invalid item ID",
        }

    if not validate_quantity(quantity):

        return {
            "success": False,
            "status": "invalid_quantity",
            "message": "Quantity must be a positive integer",
        }

    try:

        channels = get_channels(
            drone,
            depot_id
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    payload = {
        "type": "supply_request",
        "drone_id": channels["drone_id"],
        "depot_id": channels["depot_id"],
        "item_id": item_id,
        "quantity": quantity,
        "reply_channel": channels["result_channel"],
    }

    return send_message(
        comms,
        channels["request_channel"],
        payload
    )


def receive_supply_result(
    comms,
    drone,
    depot_id
):

    try:

        channels = get_channels(
            drone,
            depot_id
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    response = receive_message(
        comms,
        channels["result_channel"]
    )

    result = validate_response(
        response,
        "supply_result",
        channels["drone_id"],
        channels["depot_id"]
    )

    if result is None:
        return None

    if not result.get("success"):
        return result

    message = result["message"]

    if (
        not isinstance(message.get("item_id"), str)
        or not validate_quantity(message.get("requested"))
        or not isinstance(message.get("moved"), int)
        or isinstance(message.get("moved"), bool)
        or message.get("moved") < 0
        or not isinstance(message.get("status"), str)
    ):

        return {
            "success": False,
            "status": "invalid_response",
            "message": "Invalid supply result data",
            "received": message,
        }

    return message


# ==========================================
# UNLOAD REQUEST
# ==========================================

def send_unload_request(
    comms,
    drone,
    depot_id
):

    try:

        channels = get_channels(
            drone,
            depot_id
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    payload = {
        "type": "unload_request",
        "drone_id": channels["drone_id"],
        "depot_id": channels["depot_id"],
        "reply_channel": channels["result_channel"],
    }

    return send_message(
        comms,
        channels["request_channel"],
        payload
    )


def receive_unload_permission(
    comms,
    drone,
    depot_id
):

    try:

        channels = get_channels(
            drone,
            depot_id
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    response = receive_message(
        comms,
        channels["result_channel"]
    )

    result = validate_response(
        response,
        "unload_permission",
        channels["drone_id"],
        channels["depot_id"]
    )

    if result is None:
        return None

    if not result.get("success"):
        return result

    message = result["message"]

    if message.get("status") not in (
        "granted",
        "denied"
    ):

        return {
            "success": False,
            "status": "invalid_response",
            "message": "Invalid unload permission status",
            "received": message,
        }

    return message


# ==========================================
# UNLOAD COMPLETE
# ==========================================

def send_unload_complete(
    comms,
    drone,
    depot_id,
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

    try:

        channels = get_channels(
            drone,
            depot_id
        )

    except Exception as error:

        return {
            "success": False,
            "status": "invalid_request",
            "message": str(error),
        }

    payload = {
        "type": "unload_complete",
        "drone_id": channels["drone_id"],
        "depot_id": channels["depot_id"],
        "status": status,
        "message": message,
    }

    return send_message(
        comms,
        channels["request_channel"],
        payload
    )
