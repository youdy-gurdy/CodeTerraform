# ==========================================
# BIOMASS MIXER CONTROLLER v1.0
#
# DESIGN:
# - Keep the biomass mixer controller running.
# - Monitor biomass production and phase progress.
# - Report missing essence supply or stalled state.
# - Biomass production is handled automatically by the mixer.
# ==========================================

POLL_INTERVAL = 10


# ==========================================
# CONTROL LOOP
# ==========================================

while True:

    phase = self.phase()
    required = self.required_essences()
    active = self.active_essences()
    mixing = self.mixing_essences()
    rate = self.biomass_rate()
    stalled = self.is_stalled()
    tier = self.tier()

    if stalled:

        self.set_status(
            "Biomass stalled"
            + " | Phase: " + str(phase)
            + " | Essence: " + str(active)
            + "/" + str(required),
            "warn"
        )

    elif active < required:

        self.set_status(
            "Waiting for essence supply"
            + " | Phase: " + str(phase)
            + " | Essence: " + str(active)
            + "/" + str(required),
            "warn"
        )

    else:

        self.set_status(
            "Biomass production active"
            + " | Rate: " + str(round(rate, 2)) + " t/h"
            + " | Mixing: " + str(mixing)
            + "/" + str(active)
            + " | Phase: " + str(phase)
            + " | Mk " + str(tier),
            "info"
        )

    sleep(POLL_INTERVAL)
