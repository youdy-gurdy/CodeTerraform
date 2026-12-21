# ==========================================
# GARBAGE DISPOSAL CONTROLLER v1.1
#
# DESIGN:
# - Recover remaining input items on startup.
# - Execute transfers through the local InputSlot.
# - Report command results through Signal Bus.
# - Process normal disposal commands.
# ==========================================

from storage.logistics.transfer import execute_transfer


COMMAND_CHANNEL_PREFIX = "waste.command."
RESULT_CHANNEL_PREFIX = "waste.result."

POLL_INTERVAL = 1

RECOVERY_POLL_INTERVAL = 2
RECOVERY_TIMEOUT = 300


comms = get_component("comms")

if comms is None:
    raise RuntimeError("Signal Bus unavailable")


COMMAND_CHANNEL = COMMAND_CHANNEL_PREFIX + self.id
RESULT_CHANNEL = RESULT_CHANNEL_PREFIX + self.id


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def make_response(
    request_id,
    action,
    status,
    **kwargs
):

    response = {
        "request_id": request_id,
        "action": action,
        "status": status,
        "unit_id": self.id,
    }

    response.update(kwargs)

    return response


def send_result(response):

    result = comms.send(
        RESULT_CHANNEL,
        response
    )

    if get_value(result, "status") != "ok":

        print(
            "GARBAGE DISPOSAL RESULT SEND FAILED:",
            get_value(result, "message", "")
        )


# ==========================================
# INPUT BUFFER
# ==========================================

def get_input_buffer_count():

    total = 0

    for stack in self.input.stacks():

        if stack.count > 0:
            total += stack.count

    return total


# ==========================================
# STARTUP RECOVERY
# ==========================================

def recover_input_buffer():

    buffer_count = get_input_buffer_count()

    if buffer_count <= 0:

        print(
            "GARBAGE DISPOSAL STARTUP: INPUT BUFFER EMPTY"
        )

        return

    print(
        "GARBAGE DISPOSAL STARTUP RECOVERY:",
        "BUFFER:",
        buffer_count
    )

    if self.mode() != "items":

        self.set_mode("items")

    if self.mode() != "items":

        raise RuntimeError(
            "STARTUP_RECOVERY_MODE_FAILED: "
            + str(self.mode())
        )

    if not self.is_enabled():

        result = self.set_enabled(True)

        if get_value(result, "status") != "ok":
            raise RuntimeError(
                "STARTUP_RECOVERY_ENABLE_FAILED: "
                + str(get_value(result, "message", ""))
            )

    if not self.is_enabled():

        raise RuntimeError(
            "STARTUP_RECOVERY_ENABLE_NOT_VERIFIED"
        )

    elapsed = 0

    while True:

        buffer_count = get_input_buffer_count()
        status = self.status()

        if status == "no_power":

            raise RuntimeError(
                "STARTUP_RECOVERY_NO_POWER"
            )

        if status == "disabled":

            raise RuntimeError(
                "STARTUP_RECOVERY_UNIT_DISABLED"
            )

        if status not in ("idle", "processing"):

            raise RuntimeError(
                "STARTUP_RECOVERY_UNKNOWN_STATUS: "
                + str(status)
            )

        if buffer_count <= 0 and status == "idle":

            print(
                "GARBAGE DISPOSAL STARTUP RECOVERY COMPLETED"
            )

            break

        if elapsed >= RECOVERY_TIMEOUT:

            raise RuntimeError(
                "STARTUP_RECOVERY_TIMEOUT: "
                + str(buffer_count)
                + " STATUS: "
                + str(status)
            )

        sleep(RECOVERY_POLL_INTERVAL)
        elapsed += RECOVERY_POLL_INTERVAL

    if self.is_enabled():

        result = self.set_enabled(False)

        if get_value(result, "status") != "ok":

            raise RuntimeError(
                "STARTUP_RECOVERY_DISABLE_FAILED: "
                + str(get_value(result, "message", ""))
            )

    if self.is_enabled():

        raise RuntimeError(
            "STARTUP_RECOVERY_DISABLE_NOT_VERIFIED"
        )


# ==========================================
# COMMANDS
# ==========================================

def handle_start(command):

    request_id = command.get("request_id")
    requested_mode = command.get("mode", "items")

    if requested_mode != "items":

        return make_response(
            request_id,
            "start",
            "failed",
            message="Unsupported disposal mode",
            mode=self.mode(),
            enabled=self.is_enabled()
        )

    if self.mode() != "items":

        self.set_mode("items")

    if self.mode() != "items":

        return make_response(
            request_id,
            "start",
            "failed",
            message="Failed to set items mode",
            mode=self.mode(),
            enabled=self.is_enabled()
        )

    result = self.set_enabled(True)

    if get_value(result, "status") != "ok":

        return make_response(
            request_id,
            "start",
            "failed",
            message=get_value(result, "message", ""),
            mode=self.mode(),
            enabled=self.is_enabled()
        )

    if not self.is_enabled():

        return make_response(
            request_id,
            "start",
            "failed",
            message="Garbage Disposal did not enable",
            mode=self.mode(),
            enabled=False
        )

    return make_response(
        request_id,
        "start",
        "started",
        mode=self.mode(),
        enabled=True,
        machine_status=self.status()
    )


def handle_transfer(command):

    request_id = command.get("request_id")

    source_id = command.get("source_id")
    item_id = command.get("item_id")
    quantity = command.get("quantity")
    properties = command.get("properties")

    if not self.is_enabled():

        return make_response(
            request_id,
            "transfer",
            "failed",
            message="Garbage Disposal is disabled"
        )

    if self.mode() != "items":

        return make_response(
            request_id,
            "transfer",
            "failed",
            message="Garbage Disposal is not in items mode"
        )

    if not isinstance(source_id, str) or not source_id:

        return make_response(
            request_id,
            "transfer",
            "failed",
            message="Invalid source_id"
        )

    if not isinstance(item_id, str) or not item_id:

        return make_response(
            request_id,
            "transfer",
            "failed",
            message="Invalid item_id"
        )

    if (
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity <= 0
    ):

        return make_response(
            request_id,
            "transfer",
            "failed",
            message="Invalid quantity"
        )

    transfer_result = execute_transfer(
        source_id,
        self.id,
        item_id,
        quantity,
        properties,
        local_input_slot=self.input
    )

    if (
        not transfer_result.get("success")
        or transfer_result.get("status") != "completed"
        or transfer_result.get("moved") != quantity
    ):

        return make_response(
            request_id,
            "transfer",
            "failed",
            transfer_result=transfer_result
        )

    return make_response(
        request_id,
        "transfer",
        "completed",
        transfer_result=transfer_result
    )


def handle_stop(command):

    request_id = command.get("request_id")

    if self.is_enabled():

        result = self.set_enabled(False)

        if get_value(result, "status") != "ok":

            return make_response(
                request_id,
                "stop",
                "failed",
                message=get_value(result, "message", ""),
                enabled=self.is_enabled()
            )

    if self.is_enabled():

        return make_response(
            request_id,
            "stop",
            "failed",
            message="Garbage Disposal remained enabled",
            enabled=True
        )

    return make_response(
        request_id,
        "stop",
        "stopped",
        enabled=False,
        machine_status=self.status()
    )


# ==========================================
# COMMAND PROCESSING
# ==========================================

def process_command(command):

    if not isinstance(command, dict):
        return

    request_id = command.get("request_id")
    action = command.get("action")

    if not request_id:
        return

    try:

        if action == "start":

            response = handle_start(command)

        elif action == "transfer":

            response = handle_transfer(command)

        elif action == "stop":

            response = handle_stop(command)

        else:

            response = make_response(
                request_id,
                str(action),
                "failed",
                message="Unknown command"
            )

    except Exception as error:

        response = make_response(
            request_id,
            str(action),
            "failed",
            message=str(error)
        )

    send_result(response)

    print(
        "GARBAGE DISPOSAL COMMAND:",
        action,
        "STATUS:",
        response.get("status"),
        "REQUEST:",
        request_id
    )


# ==========================================
# MAIN
# ==========================================

def main():

    print(
        "GARBAGE DISPOSAL CONTROLLER STARTED:",
        self.id
    )

    # Recover items left in the input buffer
    # before accepting new commands.
    recover_input_buffer()

    try:

        while True:

            received = comms.receive(
                COMMAND_CHANNEL
            )

            if received is None:

                sleep(POLL_INTERVAL)
                continue

            if get_value(received, "status") == "empty":

                sleep(POLL_INTERVAL)
                continue

            packet = get_value(
                received,
                "packet"
            )

            if packet is None:

                sleep(POLL_INTERVAL)
                continue

            command = get_value(
                packet,
                "value"
            )

            process_command(command)

    finally:

        if self.is_enabled():

            # Do not interrupt an active disposal process.
            if self.status() != "processing":
                self.set_enabled(False)

        print(
            "GARBAGE DISPOSAL CONTROLLER STOPPED:",
            self.id
        )


main()