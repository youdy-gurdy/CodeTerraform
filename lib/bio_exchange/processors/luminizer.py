# ==========================================
# LUMINIZER
# COASTAL BIO EXCHANGE PROCESSING
# ==========================================


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_exchange(luminizer):

    refs = luminizer.outpost.buildings(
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
# LAMP SIGNATURE
# ==========================================

def get_lamp_matrix(luminizer):

    channels = (
        "red",
        "green",
        "blue",
    )

    signatures = []

    for channel in channels:

        signature = luminizer.lamp_signature(
            channel
        )

        if signature is None:
            return None

        if len(signature) != 3:
            return None

        signatures.append(signature)

    # Each column represents one lamp.
    # Each row represents an RGB output channel.
    matrix = [
        [
            signatures[0][0],
            signatures[1][0],
            signatures[2][0],
        ],
        [
            signatures[0][1],
            signatures[1][1],
            signatures[2][1],
        ],
        [
            signatures[0][2],
            signatures[1][2],
            signatures[2][2],
        ],
    ]

    return matrix


# ==========================================
# LINEAR EQUATION SOLVER
# ==========================================

def solve_linear_3x3(matrix, target):

    rows = []

    for index in range(3):

        rows.append([
            float(matrix[index][0]),
            float(matrix[index][1]),
            float(matrix[index][2]),
            float(target[index]),
        ])

    # Gaussian elimination with pivoting.
    for column in range(3):

        pivot = column

        for row in range(column + 1, 3):

            if abs(rows[row][column]) > abs(rows[pivot][column]):
                pivot = row

        if abs(rows[pivot][column]) < 0.000001:
            return None

        if pivot != column:

            rows[column], rows[pivot] = (
                rows[pivot],
                rows[column]
            )

        divisor = rows[column][column]

        for index in range(column, 4):

            rows[column][index] /= divisor

        for row in range(3):

            if row == column:
                continue

            factor = rows[row][column]

            for index in range(column, 4):

                rows[row][index] -= (
                    factor * rows[column][index]
                )

    return [
        rows[0][3],
        rows[1][3],
        rows[2][3],
    ]


# ==========================================
# LAMP CALCULATION
# ==========================================

def calculate_lamps(matrix, target):

    if not isinstance(target, (list, tuple)):
        return None

    if len(target) != 3:
        return None

    values = solve_linear_3x3(
        matrix,
        target
    )

    if values is None:
        return None

    lamps = []

    for value in values:

        rounded = round(value)

        # The required lamp values must be integers.
        if abs(value - rounded) > 0.000001:
            return None

        if rounded < 0 or rounded > 40:
            return None

        lamps.append(
            int(rounded)
        )

    return lamps


# ==========================================
# ACTIVE ORDER
# ==========================================

def get_target_glow(exchange):

    order = exchange.active_order()

    if order is None:
        return None

    target = getattr(
        order,
        "target_glow",
        None
    )

    if target is None:
        return None

    return target


# ==========================================
# INPUT SELECTION
# ==========================================

def get_input_stack(luminizer):

    try:
        stacks = luminizer.input.stacks()

    except Exception as error:

        print(
            "LUMINIZER INPUT READ FAILED:",
            str(error)
        )

        return None

    for stack in stacks:

        if stack.count > 0:
            return stack

    return None


# ==========================================
# OUTPUT TRANSFER
# ==========================================

def transfer_output_sample(luminizer, exchange):

    try:
        stacks = luminizer.output.stacks()

    except Exception as error:

        print(
            "LUMINIZER OUTPUT READ FAILED:",
            str(error)
        )

        return "output_read_error"

    for stack in stacks:

        if stack.count <= 0:
            continue

        connection = luminizer.output.connect(
            exchange.id
        )

        print(
            "OUTPUT CONNECTION:",
            connection.status
        )

        if connection.status != "ok":
            return "connection_" + str(connection.status)

        connected_id = luminizer.output.connected_id()

        print(
            "OUTPUT CONNECTED ID:",
            connected_id
        )

        if connected_id != exchange.id:
            return "connection_mismatch"

        print("------------------------------------------")
        print("TRANSFERRING LUMINIZER OUTPUT")
        print("ITEM:", stack.id)
        print("PROPERTIES:", stack.properties)
        print("DESTINATION:", exchange.id)
        print("QUANTITY: 1")

        result = luminizer.output.send(
            stack.id,
            1,
            stack.properties,
            "exact"
        )

        print(
            "OUTPUT TRANSFER RESULT:",
            result.status
        )

        if result.status == "ok":

            print(
                "SAMPLE SENT TO BIO EXCHANGE:",
                stack.id
            )

        return result.status

    return "no_pending_output"


# ==========================================
# CHAMBER PROCESSING
# ==========================================

def process_chamber(luminizer, exchange, lamp_matrix):

    chamber = luminizer.chamber

    if chamber is None:
        return "chamber_empty"

    target_glow = get_target_glow(
        exchange
    )

    if target_glow is None:
        return "order_has_no_target_glow"

    # Calculate the required Glow increase.
    current_glow = chamber.glow

    required_glow = [
        target_glow[0] - current_glow[0],
        target_glow[1] - current_glow[1],
        target_glow[2] - current_glow[2],
    ]

    lamps = calculate_lamps(
        lamp_matrix,
        required_glow
    )

    if lamps is None:

        print(
            "TARGET GLOW CANNOT BE REPRESENTED:",
            target_glow
        )

        print(
            "CURRENT GLOW:",
            current_glow
        )

        print(
            "REQUIRED GLOW INCREASE:",
            required_glow
        )

        return "invalid_target_glow"

    print("------------------------------------------")
    print("CHAMBER FRAGMENT:", chamber.fragment_id)
    print("CURRENT SAMPLE GLOW:", current_glow)
    print("TARGET GLOW:", target_glow)
    print("REQUIRED GLOW INCREASE:", required_glow)
    print("LAMP SETTINGS:", lamps)

    # --------------------------------------
    # Set lamps
    # --------------------------------------

    result = luminizer.set_lamps(
        lamps[0],
        lamps[1],
        lamps[2]
    )

    print(
        "SET LAMPS RESULT:",
        result.status
    )

    if result.status != "ok":
        return result.status

    # --------------------------------------
    # Verify actual Glow
    # --------------------------------------

    actual_glow = luminizer.glow()

    print(
        "VERIFIED GLOW:",
        actual_glow
    )

    if actual_glow != list(target_glow):

        print(
            "GLOW MISMATCH:",
            "EXPECTED:",
            target_glow,
            "ACTUAL:",
            actual_glow
        )

        luminizer.set_lamps(0, 0, 0)

        return "glow_mismatch"

    # --------------------------------------
    # Infuse
    # --------------------------------------

    result = luminizer.infuse()

    print(
        "INFUSE RESULT:",
        result.status
    )

    if result.status == "ok":

        print(
            "LUMINIZER OUTPUT READY:",
            chamber.fragment_id
        )

        return "infused"

    if result.status == "output_full":
        return "output_full"

    return result.status


# ==========================================
# INPUT LOADING
# ==========================================

def load_input_sample(luminizer, exchange):

    target_glow = get_target_glow(
        exchange
    )

    if target_glow is None:
        return "order_has_no_target_glow"

    stack = get_input_stack(
        luminizer
    )

    if stack is None:
        return "input_empty"

    print("------------------------------------------")
    print("INPUT FRAGMENT:", stack.id)
    print("INPUT COUNT:", stack.count)
    print("INPUT PROPERTIES:", stack.properties)

    result = luminizer.load(
        stack.id,
        stack.properties,
        "exact"
    )

    print(
        "LOAD RESULT:",
        result.status
    )

    if result.status != "ok":
        return result.status

    return "loaded"


# ==========================================
# MAIN
# ==========================================

def run(luminizer, poll_interval):

    print("=== COASTAL BIO LUMINIZER v1.4 ===")
    print("LUMINIZER:", luminizer.id)
    print("OUTPOST:", luminizer.outpost.id)

    if luminizer.outpost.biome != "coastal":

        luminizer.set_status(
            "Coastal outpost required",
            "error"
        )

        return

    # --------------------------------------
    # Read hardware lamp signatures once.
    # --------------------------------------

    lamp_matrix = get_lamp_matrix(
        luminizer
    )

    if lamp_matrix is None:

        luminizer.set_status(
            "Unable to read lamp signatures",
            "error"
        )

        return

    print("LAMP MATRIX:", lamp_matrix)

    # --------------------------------------
    # Resolve Bio Exchange.
    # --------------------------------------

    exchange = resolve_exchange(
        luminizer
    )

    if exchange is None:

        luminizer.set_status(
            "Bio Exchange unavailable",
            "error"
        )

        return

    if exchange.outpost.id != luminizer.outpost.id:

        luminizer.set_status(
            "Bio Exchange outpost mismatch",
            "error"
        )

        return

    print("BIO EXCHANGE:", exchange.id)

    # ======================================
    # MAIN LOOP
    # ======================================

    while True:

        # ----------------------------------
        # Transfer completed samples.
        # ----------------------------------

        output_status = transfer_output_sample(
            luminizer,
            exchange
        )

        if output_status not in (
            "no_pending_output",
            "ok",
        ):

            print(
                "LUMINIZER OUTPUT TRANSFER:",
                output_status
            )

        # ----------------------------------
        # Process a sample already in chamber.
        # ----------------------------------

        if luminizer.chamber is not None:

            status = process_chamber(
                luminizer,
                exchange,
                lamp_matrix
            )

            print(
                "LUMINIZER PROCESS:",
                status
            )

            if status == "output_full":

                luminizer.set_status(
                    "Waiting for OutputSlot capacity",
                    "warn"
                )

            elif status == "infused":

                luminizer.set_status(
                    "Luminous sample ready for Bio Exchange"
                )

            else:

                luminizer.set_status(
                    "Luminizer: " + str(status),
                    "warn"
                )

            sleep(poll_interval)

            continue

        # ----------------------------------
        # Load the next input sample.
        # ----------------------------------

        status = load_input_sample(
            luminizer,
            exchange
        )

        if status == "loaded":

            luminizer.set_status(
                "Sample loaded; preparing infusion"
            )

            continue

        if status == "input_empty":

            luminizer.set_status(
                "Waiting for Bio Lab sample"
            )

        elif status == "order_has_no_target_glow":

            luminizer.set_status(
                "Active order does not require Luminizer"
            )

        else:

            luminizer.set_status(
                "Luminizer load: " + str(status),
                "warn"
            )

        sleep(poll_interval)