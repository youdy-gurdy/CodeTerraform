# ============================================================
# HARVESTER AMPLIFIER v1.0
#
# DESIGN:
# - Maintain the field-wide yield amplifier.
# - Activate when 1 hour or less remains.
# - Extend the effect by 24 hours per activation.
# - Perform no other Harvester operations.
# ============================================================
AMPLIFIER_THRESHOLD = 1.0
POLL_INTERVAL = 30


def log(message):
    print("[HARVESTER AMPLIFIER] " + str(message))


def main():
    log("Started.")

    while True:
        remaining = self.amplifier_remaining()

        if remaining <= AMPLIFIER_THRESHOLD:
            result = self.amplify()

            if result is None:
                log("ERROR: Amplifier returned no result.")

            elif result.status == "ok":
                log("Amplifier activated. +24 hours.")

            elif result.status == "no_dose":
                log("No yield amplifier available.")

            else:
                log("Amplifier retry required: " + str(result.status))

        sleep(POLL_INTERVAL)


main()