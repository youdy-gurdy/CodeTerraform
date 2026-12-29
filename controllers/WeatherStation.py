# ==========================================
# WEATHER STATION v1.1
#
# RECORD LOCAL STORM OBSERVATIONS
# SKIP COMPLETED STORM EVENTS
# ==========================================

STATE_KEY = "weather.storm.events"

POLL_INTERVAL = 30
ARCHIVE_RETRY_INTERVAL = 1

MAX_STORM_OBSERVATIONS = 500
MAX_COMPLETED_EVENT_IDS = 20

print("=== WEATHER STATION v1.1 ===")
print("STATION:", self.id)
print("ARCHIVE KEY:", STATE_KEY)

notebook = get_component("notebook")
clock = get_component("clock")

if notebook is None:
    raise RuntimeError("Data Archive unavailable")

if clock is None:
    raise RuntimeError("Game clock unavailable")


# ==========================================
# VALUE ACCESS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


# ==========================================
# ARCHIVE
# ==========================================

def create_initial_state():

    return {
        "events": {},
        "storm_observations": {},
        "completed_event_ids": [],
    }


def validate_state(state):

    return (
        isinstance(state, dict)
        and isinstance(state.get("events"), dict)
        and isinstance(state.get("storm_observations"), dict)
    )


def trim_observations(state):

    observations = state.get("storm_observations")

    if not isinstance(observations, dict):
        state["storm_observations"] = {}
        return state

    completed_ids = state.get("completed_event_ids")

    if not isinstance(completed_ids, list):
        completed_ids = []

    # Remove observations for events already completed,
    # expired, empty, or rejected by the event manager.

    for storm_id in list(observations.keys()):

        if storm_id in completed_ids:
            observations.pop(storm_id, None)

    records = []

    for storm_id, station_records in observations.items():

        if not isinstance(station_records, dict):
            continue

        for station_id, record in station_records.items():

            if not isinstance(record, dict):
                continue

            observed_at = record.get("observed_at_gh")

            if (
                isinstance(observed_at, (int, float))
                and not isinstance(observed_at, bool)
            ):
                records.append((
                    observed_at,
                    storm_id,
                    station_id
                ))

    excess = len(records) - MAX_STORM_OBSERVATIONS

    if excess > 0:

        records.sort(key=lambda item: item[0])

        for observed_at, storm_id, station_id in records[:excess]:

            station_records = observations.get(storm_id)

            if isinstance(station_records, dict):

                station_records.pop(station_id, None)

                if not station_records:
                    observations.pop(storm_id, None)

    return state


def attach_event_observation(state, storm_id):

    events = state.get("events")
    observations = state.get("storm_observations")

    if (
        not isinstance(events, dict)
        or not isinstance(observations, dict)
    ):
        return

    event = events.get(storm_id)

    if (
        not isinstance(event, dict)
        or event.get("status") != "ready"
    ):
        return

    station_records = observations.get(storm_id)

    if not isinstance(station_records, dict):
        return

    latest_estimate = None
    observation_count = 0
    storm_kinds = set()

    for record in station_records.values():

        if not isinstance(record, dict):
            continue

        storm_kind = record.get("storm_kind")

        if storm_kind in ("dust", "thunderstorm"):
            storm_kinds.add(storm_kind)

        estimate = record.get("estimated_dissipation_gh")

        if (
            not isinstance(estimate, (int, float))
            or isinstance(estimate, bool)
        ):
            continue

        observation_count += 1

        if (
            latest_estimate is None
            or estimate > latest_estimate
        ):
            latest_estimate = estimate

    if latest_estimate is not None:

        event["storm_dissipates_at_gh"] = latest_estimate
        event["storm_observation_count"] = observation_count

    if len(storm_kinds) == 1:
        event["storm_kind"] = next(iter(storm_kinds))


def initialize_archive():

    def initialize(current):

        if current is None:
            return create_initial_state()

        if not validate_state(current):
            return current

        if not isinstance(
            current.get("completed_event_ids"),
            list
        ):
            current["completed_event_ids"] = []

        return trim_observations(current)

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            initialize
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Weather archive initialization failed: "
                + str(status)
            )

        break

    state = notebook.get(STATE_KEY, None)

    if not validate_state(state):
        raise RuntimeError("Invalid weather archive state")


# ==========================================
# SAVE OBSERVATION
# ==========================================

def save_storm_observation(
    storm_id,
    storm_kind,
    station_id,
    report_id,
    observed_at_gh,
    expires_in,
    estimated_dissipation_gh
):

    record = {
        "storm_id": storm_id,
        "storm_kind": storm_kind,
        "station_id": station_id,
        "report_id": report_id,
        "observed_at_gh": observed_at_gh,
        "expires_in": expires_in,
        "estimated_dissipation_gh": estimated_dissipation_gh,
    }

    outcome = {
        "saved": False,
        "duplicate": False,
    }

    def updater(current):

        if not validate_state(current):
            return current

        state = current

        completed_ids = state.get("completed_event_ids", [])

        if not isinstance(completed_ids, list):
            completed_ids = []

        # A completed event must never be recreated by a
        # later weather station observation.

        if storm_id in completed_ids:
            outcome["duplicate"] = True
            return state

        observations = state["storm_observations"]
        station_records = observations.get(storm_id)

        if not isinstance(station_records, dict):
            station_records = {}
            observations[storm_id] = station_records

        existing = station_records.get(station_id)

        if (
            isinstance(existing, dict)
            and existing.get("report_id") == report_id
        ):
            outcome["duplicate"] = True
            return state

        station_records[station_id] = record

        trim_observations(state)

        attach_event_observation(
            state,
            storm_id
        )

        outcome["saved"] = True

        return state

    while True:

        result = notebook.transaction(
            STATE_KEY,
            create_initial_state(),
            updater
        )

        status = get_value(result, "status")

        if status == "busy":
            sleep(ARCHIVE_RETRY_INTERVAL)
            continue

        if status != "ok":
            raise RuntimeError(
                "Storm observation save failed: "
                + str(status)
            )

        break

    return outcome


# ==========================================
# OBSERVE
# ==========================================

last_processed_report_id = None
last_observe_error = None
last_report_error = None


def observe_local_storms():

    global last_processed_report_id
    global last_observe_error
    global last_report_error

    source = "observe"

    try:
        report = self.observe()

        if last_observe_error is not None:
            print("WEATHER OBSERVE RECOVERED:", self.id)
            last_observe_error = None

    except Exception as error:

        error_text = str(error)

        if error_text != last_observe_error:
            print(
                "WEATHER OBSERVE FAILED:",
                self.id,
                error_text
            )

        last_observe_error = error_text
        source = "last_report"

        try:
            report = self.last_report()

            if last_report_error is not None:
                print("WEATHER LAST REPORT RECOVERED:", self.id)
                last_report_error = None

        except Exception as report_error:

            report_error_text = str(report_error)

            if report_error_text != last_report_error:
                print(
                    "WEATHER LAST REPORT FAILED:",
                    self.id,
                    report_error_text
                )

            last_report_error = report_error_text
            return

    if report is None:
        return

    report_id = get_value(report, "id")
    observed_at_gh = get_value(report, "observed_at_gh")

    if not isinstance(report_id, str) or not report_id:
        print(
            "WEATHER REPORT INVALID ID:",
            self.id
        )
        return

    if report_id == last_processed_report_id:
        return

    if (
        not isinstance(observed_at_gh, (int, float))
        or isinstance(observed_at_gh, bool)
    ):
        print(
            "WEATHER REPORT INVALID TIMESTAMP:",
            self.id,
            report_id
        )
        return

    try:
        storms = report.active()

    except Exception as error:

        print(
            "WEATHER REPORT READ FAILED:",
            self.id,
            report_id,
            str(error)
        )
        return

    now_game_hour = clock.elapsed_game_hours()
    tracked_storms = []

    for storm in storms:

        try:
            storm_kind = storm.kind()

            if storm_kind in ("dust", "thunderstorm"):
                tracked_storms.append((storm, storm_kind))

        except Exception as error:
            print(
                "WEATHER STORM TYPE ERROR:",
                self.id,
                report_id,
                str(error)
            )

    print(
        "WEATHER REPORT:",
        self.id,
        report_id,
        "SOURCE:",
        source,
        "TRACKED STORMS:",
        len(tracked_storms)
    )

    saved_count = 0
    processing_failed = False

    for storm, storm_kind in tracked_storms:

        try:

            storm_id = get_value(storm, "id")

            if not isinstance(storm_id, str) or not storm_id:
                print(
                    "WEATHER STORM INVALID ID:",
                    self.id,
                    report_id
                )
                continue

            expires_in = storm.expires_in()

            if (
                not isinstance(expires_in, (int, float))
                or isinstance(expires_in, bool)
                or expires_in < 0
            ):
                print(
                    "WEATHER STORM INVALID EXPIRY:",
                    self.id,
                    storm_id,
                    expires_in
                )
                continue

            estimated_dissipation_gh = (
                now_game_hour + expires_in
            )

            outcome = save_storm_observation(
                storm_id,
                storm_kind,
                self.id,
                report_id,
                observed_at_gh,
                expires_in,
                estimated_dissipation_gh
            )

            if outcome["saved"]:
                saved_count += 1

                print(
                    "STORM OBSERVATION SAVED:",
                    self.id,
                    storm_id,
                    "REPORT:",
                    report_id,
                    "DISSIPATES AT:",
                    estimated_dissipation_gh
                )

        except Exception as error:

            processing_failed = True

            print(
                "STORM OBSERVATION ERROR:",
                self.id,
                str(error)
            )

    if not processing_failed:
        last_processed_report_id = report_id

    if saved_count > 0:
        print(
            "STORM OBSERVATIONS SAVED:",
            self.id,
            saved_count
        )


# ==========================================
# MAIN
# ==========================================

initialize_archive()

print("WEATHER ARCHIVE: READY")

while True:

    observe_local_storms()

    sleep(POLL_INTERVAL)