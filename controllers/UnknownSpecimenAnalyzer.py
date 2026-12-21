# ==========================================
# UNKNOWN SPECIMEN ANALYZER v1.0
#
# DESIGN:
# - Automatically detect the local Bio Collector.
# - Receive specimens from the local collector.
# - Analyze every received specimen.
# - Discard specimens after successful analysis.
# - Preserve cataloged fragment information in Journal.
# - Resume processing specimens left in the lab.
# ==========================================

POLL_INTERVAL = 5


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_bio_collector():

    outpost = self.outpost
    refs = outpost.buildings("bio_collector")

    if len(refs) == 0:
        print("BIO COLLECTOR NOT FOUND:", outpost.id)
        return None

    if len(refs) > 1:
        print("MULTIPLE BIO COLLECTORS FOUND:", outpost.id)

        for ref in refs:
            print("BIO COLLECTOR:", ref.id)

        return None

    collector = get_component(refs[0].id)

    if collector is None:
        print(
            "BIO COLLECTOR COMPONENT NOT FOUND:",
            refs[0].id
        )
        return None

    print("BIO COLLECTOR DETECTED:", collector.id)

    return collector


# ==========================================
# SPECIMEN ANALYSIS
# ==========================================

def analyze_specimen():

    specimen = self.specimen

    if specimen is None:
        return "empty"

    if specimen.stage == "analyzed":

        print("SPECIMEN ALREADY ANALYZED")

    elif specimen.stage == "collected":

        self.set_status("Analyzing specimen")

        while True:

            result = self.analyze()

            if result.status == "ok":

                print("SPECIMEN ANALYSIS COMPLETE")
                print("ANALYSIS INFO:", result.info)

                self.set_status("Specimen analysis complete")

                break

            if result.status == "busy":

                self.set_status("Bio Lab busy")
                sleep(POLL_INTERVAL)
                continue

            if result.status == "input_empty":

                print("SPECIMEN DISAPPEARED DURING ANALYSIS")
                return "empty"

            print(
                "SPECIMEN ANALYSIS FAILED:",
                result.status,
                result.message
            )

            self.set_status(
                "Analysis failed: " + str(result.status),
                "error"
            )

            return "error"

    else:

        print("UNKNOWN SPECIMEN STAGE:", specimen.stage)

        self.set_status("Unknown specimen stage", "error")

        return "error"

    # Analysis registration is stored in Journal.
    # The physical specimen is no longer needed.

    self.set_status("Discarding analyzed specimen")

    while True:

        result = self.discard()

        if result.status == "ok":

            print("ANALYZED SPECIMEN DISCARDED")

            self.set_status("Specimen processed")

            return "done"

        if result.status == "busy":

            sleep(POLL_INTERVAL)
            continue

        if result.status == "input_empty":

            return "done"

        print(
            "SPECIMEN DISCARD FAILED:",
            result.status,
            result.message
        )

        self.set_status(
            "Discard failed: " + str(result.status),
            "error"
        )

        return "error"


# ==========================================
# SPECIMEN HANDOFF
# ==========================================

def receive_specimen(collector):

    self.set_status("Receiving specimen from Bio Collector")

    while True:

        result = self.take_from(collector)

        if result.status == "ok":

            print("SPECIMEN RECEIVED:", collector.id)

            return "received"

        if result.status in ("busy", "source_busy"):

            sleep(POLL_INTERVAL)
            continue

        if result.status == "source_empty":

            return "empty"

        if result.status == "input_occupied":

            return "occupied"

        print(
            "SPECIMEN TRANSFER FAILED:",
            result.status,
            result.message
        )

        self.set_status(
            "Transfer failed: " + str(result.status),
            "error"
        )

        return "error"


# ==========================================
# MAIN
# ==========================================

def run():

    outpost = self.outpost

    self.set_status("Resolving local Bio Collector")

    collector = resolve_bio_collector()

    if collector is None:

        self.set_status(
            "Local Bio Collector resolution failed",
            "error"
        )

        return

    print("BIO LAB:", self.id)
    print("OUTPOST:", outpost.id)
    print("BIO COLLECTOR:", collector.id)

    while True:

        # First process any specimen already left in the lab.
        # This also handles script restarts.

        if self.specimen is not None:

            result = analyze_specimen()

            if result == "error":
                return

            continue

        # Receive the next specimen.

        result = receive_specimen(collector)

        if result == "received":
            continue

        if result == "occupied":
            continue

        if result == "empty":

            self.set_status("Waiting for Bio Collector")

            sleep(POLL_INTERVAL)

            continue

        return


run()
