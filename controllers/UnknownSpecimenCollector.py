# ==========================================
# UNKNOWN SPECIMEN COLLECTOR v1.0
#
# DESIGN:
# - Automatically detect the local Bio Lab.
# - Scan all fragments in the local biome.
# - Collect only fragments that are not cataloged.
# - Wait until the Bio Lab takes the specimen.
# - Rescan after every successful collection.
# - Wait and retry when no unregistered fragments remain.
# ==========================================

POLL_INTERVAL = 5
RESCAN_INTERVAL = 30


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_bio_lab():

    outpost = self.outpost
    refs = outpost.buildings("bio_lab")

    if len(refs) == 0:
        print("BIO LAB NOT FOUND:", outpost.id)
        return None

    if len(refs) > 1:
        print("MULTIPLE BIO LABS FOUND:", outpost.id)

        for ref in refs:
            print("BIO LAB:", ref.id)

        return None

    lab = get_component(refs[0].id)

    if lab is None:
        print("BIO LAB COMPONENT NOT FOUND:", refs[0].id)
        return None

    print("BIO LAB DETECTED:", lab.id)

    return lab


# ==========================================
# CARGO HANDOFF
# ==========================================

def wait_for_cargo_empty():

    while self.cargo is not None:

        self.set_status("Waiting for Bio Lab to receive specimen")

        sleep(POLL_INTERVAL)

    self.set_status("Specimen transferred to Bio Lab")

    return True


# ==========================================
# COLLECTION
# ==========================================

def collect_fragment(location):

    coords = location.coords

    self.set_status(
        "Collecting unregistered fragment: "
        + str(coords)
    )

    while True:

        if self.cargo is not None:
            wait_for_cargo_empty()
            return True

        result = self.collect(coords)

        if result.status == "ok":

            self.set_status("Fragment collected")

            wait_for_cargo_empty()

            return True

        if result.status == "busy":

            self.set_status("Collector busy")
            sleep(POLL_INTERVAL)
            continue

        if result.status == "cargo_occupied":

            wait_for_cargo_empty()
            return True

        if result.status == "no_fragment":

            print("FRAGMENT NO LONGER AVAILABLE:", coords)
            return False

        if result.status == "invalid_coords":

            print("INVALID FRAGMENT COORDINATES:", coords)
            return False

        print(
            "COLLECTION FAILED:",
            result.status,
            result.message
        )

        self.set_status(
            "Collection failed: " + str(result.status),
            "error"
        )

        return False


# ==========================================
# MAIN
# ==========================================

def run():

    outpost = self.outpost

    self.set_status("Resolving local Bio Lab")

    lab = resolve_bio_lab()

    if lab is None:

        self.set_status("Local Bio Lab resolution failed", "error")
        return

    print("BIO COLLECTOR:", self.id)
    print("OUTPOST:", outpost.id)
    print("BIO LAB:", lab.id)

    while True:

        # Do not collect another specimen while
        # the previous specimen is still in cargo.

        if self.cargo is not None:

            wait_for_cargo_empty()
            continue

        self.set_status("Scanning for unregistered fragments")

        locations = self.scan()

        found = False

        for location in locations:

            if location.cataloged:
                continue

            found = True

            if collect_fragment(location):
                break

            # Rescan after a failed collection.
            break

        if not found:

            self.set_status("No unregistered fragments; waiting")

            sleep(RESCAN_INTERVAL)

            continue


run()
