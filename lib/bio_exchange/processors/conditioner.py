# ==========================================
# BIO CONDITIONER
# DEEP BIO EXCHANGE PROCESSING
# ==========================================


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_exchange(conditioner):

    refs = conditioner.outpost.buildings(
        "bio_exchange"
    )

    if len(refs) != 1:

        print(
            "BIO EXCHANGE COUNT:",
            len(refs)
        )

        return None

    return get_component(
        refs[0].id
    )


# ==========================================
# RULEBOOK
# ==========================================

def should_accept(report, prop):

    glow = report.get("glow")
    gunk = report.get("gunk")
    cracks = report.get("cracks")

    if prop == "glow":

        return glow in (
            "blue",
            "green",
            "purple",
        )

    if prop == "brightness":

        brightness = report.get("brightness")

        if glow in ("blue", "green"):

            return (
                isinstance(brightness, (int, float))
                and 45 <= brightness <= 80
            )

        if glow == "purple":

            return (
                isinstance(brightness, (int, float))
                and 20 <= brightness <= 50
            )

        return False

    if prop == "smell":

        return report.get("smell") in (
            "salty",
            "fishy",
        )

    if prop == "gunk":

        return (
            isinstance(gunk, (int, float))
            and 70 <= gunk <= 85
        )

    if prop == "cracks":

        return cracks in (
            "none",
            "small",
        )

    if prop == "feel":

        return report.get("feel") == "hard"

    if prop == "twitch":

        return report.get("twitch") in (
            "weak",
            "still",
        )

    if prop == "bugs":

        bugs = report.get("bugs")

        return (
            isinstance(bugs, (int, float))
            and 1 <= bugs <= 3
        )

    if prop == "weight":

        weight = report.get("weight")

        if not isinstance(weight, (int, float)):
            return False

        maximum = 300 if (
            isinstance(gunk, (int, float))
            and gunk >= 70
        ) else 260

        return 180 <= weight <= maximum

    if prop == "sound":

        sound = report.get("sound")

        if sound == "ding":
            return True

        if sound == "thud":

            return cracks in (
                "none",
                "small",
            )

        return False

    return False


# ==========================================
# OUTPUT TRANSFER
# ==========================================

def transfer_output(conditioner, exchange):

    try:

        stacks = conditioner.output.stacks()

    except Exception as error:

        print(
            "CONDITIONER OUTPUT READ FAILED:",
            str(error)
        )

        return "output_read_error"

    for stack in stacks:

        if stack.count <= 0:
            continue

        connection = conditioner.output.connect(
            exchange.id
        )

        if connection.status != "ok":
            return "connection_" + str(connection.status)

        if conditioner.output.connected_id() != exchange.id:
            return "connection_mismatch"

        result = conditioner.output.send(
            stack.id,
            1,
            stack.properties,
            "exact"
        )

        print("------------------------------------------")
        print("CONDITIONED FRAGMENT:", stack.id)
        print("DESTINATION:", exchange.id)
        print("TRANSFER RESULT:", result.status)

        return result.status

    return "no_pending_output"


# ==========================================
# INPUT LOADING
# ==========================================

def load_fragment(conditioner):

    try:

        stacks = conditioner.input.stacks()

    except Exception as error:

        print(
            "CONDITIONER INPUT READ FAILED:",
            str(error)
        )

        return "input_read_error"

    for stack in stacks:

        if stack.count <= 0:
            continue

        print("------------------------------------------")
        print("INPUT FRAGMENT:", stack.id)
        print("INPUT PROPERTIES:", stack.properties)

        result = conditioner.load(
            stack.id,
            stack.properties,
            "exact"
        )

        print(
            "CONDITIONER LOAD RESULT:",
            result.status
        )

        return result.status

    return "input_empty"


# ==========================================
# QUALITY CONTROL
# ==========================================

def process_stage(conditioner):

    if not conditioner.is_running():
        return "not_running"

    prop = conditioner.current()

    if prop is None:
        return "no_current_property"

    report = conditioner.report()

    if not report:

        print("CONDITIONER REPORT EMPTY")

        return "report_empty"

    if prop not in report:

        print(
            "UNKNOWN PROPERTY:",
            prop
        )

        return "property_missing"

    value = report.get(prop)

    correct = should_accept(
        report,
        prop
    )

    print("------------------------------------------")
    print("QC STAGE:", conditioner.stage())
    print("PROPERTY:", prop)
    print("VALUE:", value)
    print("DECISION:", "ACCEPT" if correct else "REJECT")

    if correct:

        result = conditioner.accept()

    else:

        result = conditioner.reject()

    print(
        "QC RESULT:",
        result.status
    )

    if result.status == "burned":

        print(
            "ERROR: FRAGMENT BURNED"
        )

        return "burned"

    if result.status == "conditioned":

        print(
            "FRAGMENT CONDITIONED:",
            conditioner.fragment()
        )

        return "conditioned"

    return result.status


# ==========================================
# MAIN
# ==========================================

def run(conditioner, poll_interval=5):

    print("=== DEEP BIO CONDITIONER v1.0 ===")
    print("CONDITIONER:", conditioner.id)
    print("OUTPOST:", conditioner.outpost.id)
    print("BIOME:", conditioner.outpost.biome)

    if conditioner.outpost.biome != "deep":

        conditioner.set_status(
            "Deep outpost required",
            "error"
        )

        return

    exchange = resolve_exchange(
        conditioner
    )

    if exchange is None:

        conditioner.set_status(
            "Bio Exchange unavailable",
            "error"
        )

        return

    if exchange.outpost.id != conditioner.outpost.id:

        conditioner.set_status(
            "Bio Exchange outpost mismatch",
            "error"
        )

        return

    print("BIO EXCHANGE:", exchange.id)

    while True:

        # ----------------------------------
        # Transfer conditioned output.
        # ----------------------------------

        output_status = transfer_output(
            conditioner,
            exchange
        )

        if output_status not in (
            "no_pending_output",
            "ok",
        ):

            print(
                "OUTPUT TRANSFER:",
                output_status
            )

            conditioner.set_status(
                "Output transfer: " + str(output_status),
                "warn"
            )

            sleep(poll_interval)
            continue

        # ----------------------------------
        # Process active QC run.
        # ----------------------------------

        if conditioner.is_running():

            status = process_stage(
                conditioner
            )

            if status == "busy":

                sleep(poll_interval)
                continue

            if status == "output_full":

                conditioner.set_status(
                    "Waiting for OutputSlot capacity",
                    "warn"
                )

                sleep(poll_interval)
                continue

            if status == "conditioned":

                conditioner.set_status(
                    "Fragment conditioned; delivering"
                )

                continue

            if status == "burned":

                conditioner.set_status(
                    "Fragment burned",
                    "error"
                )

                continue

            if status not in (
                "ok",
                "not_running",
            ):

                conditioner.set_status(
                    "QC processing: " + str(status),
                    "warn"
                )

                sleep(poll_interval)
                continue

            conditioner.set_status(
                "QC stage completed: "
                + str(conditioner.stage())
            )

            continue

        # ----------------------------------
        # Load next fragment.
        # ----------------------------------

        status = load_fragment(
            conditioner
        )

        if status == "ok":

            conditioner.set_status(
                "Fragment loaded; starting QC"
            )

            continue

        if status == "busy":

            sleep(poll_interval)
            continue

        if status == "output_full":

            conditioner.set_status(
                "Waiting for OutputSlot capacity",
                "warn"
            )

        elif status == "input_empty":

            conditioner.set_status(
                "Waiting for Deep fragment"
            )

        else:

            conditioner.set_status(
                "Conditioner load: " + str(status),
                "warn"
            )

        sleep(poll_interval)
