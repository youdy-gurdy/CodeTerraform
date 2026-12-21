# ==========================================
# DNA SEQUENCER
# GEOTHERMAL BIO EXCHANGE PROCESSING
# ==========================================

from bio_exchange.orders import get_remaining_requirements


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_exchange(sequencer):

    refs = sequencer.outpost.buildings(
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
# ACTIVE ORDER
# ==========================================

def get_active_order(sequencer, exchange):

    order = exchange.active_order()

    if order is None:
        return None

    if order.biome != "geothermal":
        return None

    return order


def get_target_genes(order, fragment_id):

    required_genes = getattr(
        order,
        "required_genes",
        None
    )

    if not isinstance(required_genes, dict):
        return None

    genes = required_genes.get(
        fragment_id
    )

    if not isinstance(genes, (list, tuple)):
        return None

    return list(genes)


# ==========================================
# OUTPUT TRANSFER
# ==========================================

def transfer_output_sample(sequencer, exchange):

    try:

        stacks = sequencer.output.stacks()

    except Exception as error:

        print(
            "DNA SEQUENCER OUTPUT READ FAILED:",
            str(error)
        )

        return "output_read_error"

    for stack in stacks:

        if stack.count <= 0:
            continue

        connection = sequencer.output.connect(
            exchange.id
        )

        print(
            "OUTPUT CONNECTION:",
            connection.status
        )

        if connection.status != "ok":
            return "connection_" + str(connection.status)

        connected_id = sequencer.output.connected_id()

        if connected_id != exchange.id:
            return "connection_mismatch"

        print("------------------------------------------")
        print("TRANSFERRING SPLICED FRAGMENT")
        print("FRAGMENT:", stack.id)
        print("PROPERTIES:", stack.properties)
        print("DESTINATION:", exchange.id)

        result = sequencer.output.send(
            stack.id,
            1,
            stack.properties,
            "exact"
        )

        print(
            "OUTPUT TRANSFER RESULT:",
            result.status
        )

        return result.status

    return "no_pending_output"


# ==========================================
# CHAMBER PROCESSING
# ==========================================

def process_chamber(sequencer, exchange):

    chamber = sequencer.chamber

    if chamber is None:
        return "chamber_empty"

    fragment_id = chamber.fragment_id

    order = get_active_order(
        sequencer,
        exchange
    )

    if order is None:
        return "no_active_order"

    remaining = get_remaining_requirements(
        order
    )

    if remaining.get(fragment_id, 0) <= 0:
        return "fragment_not_required"

    target_genes = get_target_genes(
        order,
        fragment_id
    )

    if target_genes is None:

        print(
            "REQUIRED GENES UNAVAILABLE:",
            fragment_id
        )

        return "required_genes_unavailable"

    current_genes = chamber.genes or []

    print("------------------------------------------")
    print("CHAMBER FRAGMENT:", fragment_id)
    print("CURRENT GENES:", current_genes)
    print("TARGET GENES:", target_genes)
    print("ALREADY SPLICED:", chamber.spliced)

    # --------------------------------------
    # Already matching the order.
    # --------------------------------------

    if set(current_genes) == set(target_genes):

        print(
            "GENE SET ALREADY MATCHES ORDER"
        )

        result = sequencer.discard()

        print(
            "DISCARD RESULT:",
            result.status
        )

        return result.status

    # --------------------------------------
    # A fragment can only be spliced once.
    # --------------------------------------

    if chamber.spliced:

        print(
            "ERROR: FRAGMENT ALREADY SPLICED"
        )

        return "already_spliced"

    # --------------------------------------
    # Validate target genes.
    # --------------------------------------

    catalog = sequencer.gene_catalog()

    for gene in target_genes:

        if gene not in catalog:

            print(
                "UNKNOWN TARGET GENE:",
                gene
            )

            return "unknown_target_gene"

    # --------------------------------------
    # Splice required gene set.
    # --------------------------------------

    print(
        "SPLICING FRAGMENT:",
        fragment_id
    )

    print(
        "REQUIRED GENES:",
        target_genes
    )

    result = sequencer.splice(
        target_genes
    )

    print(
        "SPLICE RESULT:",
        result.status
    )

    return result.status


# ==========================================
# INPUT SELECTION
# ==========================================

def get_input_stack(sequencer, exchange):

    order = get_active_order(
        sequencer,
        exchange
    )

    if order is None:
        return None

    remaining = get_remaining_requirements(
        order
    )

    try:

        stacks = sequencer.input.stacks()

    except Exception as error:

        print(
            "DNA SEQUENCER INPUT READ FAILED:",
            str(error)
        )

        return None

    for stack in stacks:

        if stack.count <= 0:
            continue

        if remaining.get(stack.id, 0) <= 0:
            continue

        target_genes = get_target_genes(
            order,
            stack.id
        )

        if target_genes is None:
            continue

        print("------------------------------------------")
        print("INPUT CANDIDATE:", stack.id)
        print("INPUT COUNT:", stack.count)
        print("TARGET GENES:", target_genes)

        return stack

    return None


# ==========================================
# INPUT LOADING
# ==========================================

def load_input_sample(sequencer, exchange):

    stack = get_input_stack(
        sequencer,
        exchange
    )

    if stack is None:
        return "input_empty"

    print("------------------------------------------")
    print("LOADING FRAGMENT:", stack.id)
    print("PROPERTIES:", stack.properties)

    result = sequencer.load(
        stack.id,
        stack.properties,
        "exact"
    )

    print(
        "LOAD RESULT:",
        result.status
    )

    return result.status


# ==========================================
# MAIN
# ==========================================

def run(sequencer, poll_interval=5):

    print("=== GEOTHERMAL DNA SEQUENCER v1.0 ===")
    print("DNA SEQUENCER:", sequencer.id)
    print("OUTPOST:", sequencer.outpost.id)
    print("BIOME:", sequencer.outpost.biome)

    if sequencer.outpost.biome != "geothermal":

        sequencer.set_status(
            "Geothermal outpost required",
            "error"
        )

        return

    exchange = resolve_exchange(
        sequencer
    )

    if exchange is None:

        sequencer.set_status(
            "Bio Exchange unavailable",
            "error"
        )

        return

    if exchange.outpost.id != sequencer.outpost.id:

        sequencer.set_status(
            "Bio Exchange outpost mismatch",
            "error"
        )

        return

    print("BIO EXCHANGE:", exchange.id)

    catalog = sequencer.gene_catalog()

    print(
        "GENE CATALOG:",
        catalog
    )

    # ======================================
    # MAIN LOOP
    # ======================================

    while True:

        # ----------------------------------
        # Transfer completed output.
        # ----------------------------------

        output_status = transfer_output_sample(
            sequencer,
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

            sequencer.set_status(
                "Output transfer: " + str(output_status),
                "warn"
            )

            sleep(poll_interval)
            continue

        # ----------------------------------
        # Process fragment in chamber.
        # ----------------------------------

        if sequencer.chamber is not None:

            status = process_chamber(
                sequencer,
                exchange
            )

            print(
                "DNA SEQUENCER PROCESS:",
                status
            )

            if status == "busy":

                sleep(poll_interval)
                continue

            if status == "output_full":

                sequencer.set_status(
                    "Waiting for OutputSlot capacity",
                    "warn"
                )

                sleep(poll_interval)
                continue

            if status == "ok":

                sequencer.set_status(
                    "Fragment splicing started"
                )

                sleep(poll_interval)
                continue

            if status == "already_spliced":

                sequencer.set_status(
                    "Fragment already spliced; manual review required",
                    "error"
                )

                sleep(poll_interval)
                continue

            if status == "fragment_not_required":

                sequencer.set_status(
                    "Fragment is not required by active order",
                    "warn"
                )

                sleep(poll_interval)
                continue

            if status == "no_active_order":

                sequencer.set_status(
                    "Waiting for active Bio Exchange order"
                )

                sleep(poll_interval)
                continue

            if status == "required_genes_unavailable":

                sequencer.set_status(
                    "Required genes unavailable",
                    "error"
                )

                sleep(poll_interval)
                continue

            if status == "unknown_target_gene":

                sequencer.set_status(
                    "Unknown target gene",
                    "error"
                )

                sleep(poll_interval)
                continue

            sequencer.set_status(
                "DNA Sequencer: " + str(status),
                "warn"
            )

            sleep(poll_interval)
            continue

        # ----------------------------------
        # Load next required fragment.
        # ----------------------------------

        status = load_input_sample(
            sequencer,
            exchange
        )

        if status == "ok":

            sequencer.set_status(
                "Fragment loaded; preparing gene splice"
            )

            continue

        if status == "busy":

            sleep(poll_interval)
            continue

        if status == "output_full":

            sequencer.set_status(
                "Waiting for OutputSlot capacity",
                "warn"
            )

        elif status == "input_empty":

            order = get_active_order(
                sequencer,
                exchange
            )

            if order is None:

                sequencer.set_status(
                    "Waiting for active Bio Exchange order"
                )

            else:

                sequencer.set_status(
                    "Waiting for required geothermal fragments"
                )

        else:

            sequencer.set_status(
                "DNA Sequencer load: " + str(status),
                "warn"
            )

        sleep(poll_interval)
