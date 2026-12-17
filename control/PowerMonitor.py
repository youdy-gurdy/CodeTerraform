# ==========================================
# POWER MONITOR v1.0
#
# DESIGN:
# - Monitor power generation, consumption, and storage by grid.
# - Track daily energy balance and five-day history.
# - Display battery charge history on a fixed 0-100% scale.
# - Sort connected outposts by numeric ID.
# - Arrange grids automatically in two columns.
# ==========================================

# ==========================================
# CONFIGURATION
# ==========================================

pc = get_component("power_control")
clock = get_component("clock")

SAMPLE_INTERVAL = 1.0
HISTORY_SIZE = 120
HISTORY_DAYS = 5

OUTPOST_ORDER = [
    "outpost_home",
    "outpost_9",
    "outpost_11",
]

COLUMN_COUNT = 2
COLUMN_WIDTH = 495
ROW_HEIGHT = 200

START_X = 12
START_Y = 15

DIVIDER_X = 480
DIVIDER_MARGIN = 12


# ==========================================
# OUTPOST SORTING
# ==========================================

def outpost_sort_key(outpost_id):
    if outpost_id == "outpost_home":
        return (0, 0)

    suffix = outpost_id.rsplit("_", 1)[-1]

    if suffix.isdigit():
        return (1, int(suffix))

    return (2, outpost_id)


# ==========================================
# INITIALIZATION
# ==========================================

current_day = clock.get_day()
prev_hours = clock.elapsed_game_hours()
last_save_hour = prev_hours

today = {}
prev_power = {}
battery_history = {}
last_sample = {}


# ==========================================
# LOAD SAVED DATA
# ==========================================

grids = pc.grids()

for g in grids:

    key = g.anchor_id
    prefix = "pm_" + key + "_"

    saved_day = panel.get_text(prefix + "day")

    if saved_day is not None and int(saved_day) == current_day:

        today[key] = {
            "generated": float(
                panel.get_text(prefix + "today_g") or "0"
            ),
            "consumed": float(
                panel.get_text(prefix + "today_c") or "0"
            )
        }

    else:

        if saved_day is not None:

            old_day = int(saved_day)

            old_g = float(
                panel.get_text(prefix + "today_g") or "0"
            )

            old_c = float(
                panel.get_text(prefix + "today_c") or "0"
            )

            panel.set_text(
                prefix + "d" + str(old_day) + "_g",
                str(old_g)
            )

            panel.set_text(
                prefix + "d" + str(old_day) + "_c",
                str(old_c)
            )

        today[key] = {
            "generated": 0.0,
            "consumed": 0.0
        }

        panel.set_text(prefix + "day", str(current_day))
        panel.set_text(prefix + "today_g", "0")
        panel.set_text(prefix + "today_c", "0")

    raw = panel.get_text(
        prefix + "battery_history_pct"
    ) or ""

    battery_history[key] = [
        float(x) for x in raw.split(",") if x
    ][-HISTORY_SIZE:]

    last_sample[key] = float(
        panel.get_text(prefix + "sample_hour_pct")
        or str(prev_hours)
    )

    prev_power[key] = {
        "generated": g.generated,
        "consumed": g.consumed
    }

    for old_day in range(1, current_day - HISTORY_DAYS):

        panel.forget(
            prefix + "d" + str(old_day) + "_g"
        )

        panel.forget(
            prefix + "d" + str(old_day) + "_c"
        )


# ==========================================
# MAIN LOOP
# ==========================================

while True:

    now_day = clock.get_day()
    now_hours = clock.elapsed_game_hours()
    grids = pc.grids()

    # ======================================
    # DAY ROLLOVER
    # ======================================

    if now_day != current_day:

        for g in grids:

            key = g.anchor_id
            prefix = "pm_" + key + "_"

            value = today.get(key, {
                "generated": 0.0,
                "consumed": 0.0
            })

            panel.set_text(
                prefix + "d" + str(current_day) + "_g",
                str(value["generated"])
            )

            panel.set_text(
                prefix + "d" + str(current_day) + "_c",
                str(value["consumed"])
            )

            today[key] = {
                "generated": 0.0,
                "consumed": 0.0
            }

            panel.set_text(prefix + "today_g", "0")
            panel.set_text(prefix + "today_c", "0")
            panel.set_text(prefix + "day", str(now_day))

            prev_power[key] = {
                "generated": g.generated,
                "consumed": g.consumed
            }

            last_sample[key] = now_hours

            for old_day in range(1, now_day - HISTORY_DAYS):

                panel.forget(
                    prefix + "d" + str(old_day) + "_g"
                )

                panel.forget(
                    prefix + "d" + str(old_day) + "_c"
                )

        current_day = now_day
        prev_hours = now_hours
        last_save_hour = now_hours

    else:

        # ==================================
        # ENERGY ACCUMULATION
        # ==================================

        dt = now_hours - prev_hours

        if dt > 0:

            for g in grids:

                key = g.anchor_id

                if key not in today:

                    today[key] = {
                        "generated": 0.0,
                        "consumed": 0.0
                    }

                if key not in prev_power:

                    prev_power[key] = {
                        "generated": g.generated,
                        "consumed": g.consumed
                    }

                    continue

                today[key]["generated"] += (
                    (prev_power[key]["generated"] + g.generated) / 2
                ) * dt

                today[key]["consumed"] += (
                    (prev_power[key]["consumed"] + g.consumed) / 2
                ) * dt

                prev_power[key] = {
                    "generated": g.generated,
                    "consumed": g.consumed
                }

        prev_hours = now_hours

    # ======================================
    # BATTERY HISTORY
    # ======================================

    for g in grids:

        key = g.anchor_id
        prefix = "pm_" + key + "_"

        if key not in battery_history:

            battery_history[key] = []
            last_sample[key] = now_hours

        if now_hours - last_sample[key] >= SAMPLE_INTERVAL:

            battery_pct = (
                g.stored / g.capacity * 100
                if g.capacity > 0 else 0
            )

            battery_pct = max(
                0, min(100, battery_pct)
            )

            battery_history[key].append(battery_pct)

            battery_history[key] = (
                battery_history[key][-HISTORY_SIZE:]
            )

            last_sample[key] = now_hours

            panel.set_text(
                prefix + "battery_history_pct",
                ",".join(
                    str(x) for x in battery_history[key]
                )
            )

            panel.set_text(
                prefix + "sample_hour_pct",
                str(now_hours)
            )

    # ======================================
    # SAVE DAILY TOTALS
    # ======================================

    if now_hours - last_save_hour >= 1.0:

        for g in grids:

            key = g.anchor_id
            prefix = "pm_" + key + "_"

            value = today.get(key, {
                "generated": 0.0,
                "consumed": 0.0
            })

            panel.set_text(
                prefix + "today_g",
                str(value["generated"])
            )

            panel.set_text(
                prefix + "today_c",
                str(value["consumed"])
            )

        last_save_hour = now_hours

    # ======================================
    # GRID ORDERING
    # ======================================

    ordered_grids = []
    added_ids = set()

    for outpost_id in OUTPOST_ORDER:

        for g in grids:

            if (
                outpost_id in g.outpost_ids
                and g.anchor_id not in added_ids
            ):

                ordered_grids.append(g)
                added_ids.add(g.anchor_id)

    for g in grids:

        if g.anchor_id not in added_ids:

            ordered_grids.append(g)
            added_ids.add(g.anchor_id)

    # ======================================
    # LAYOUT
    # ======================================

    outpost_count = len(ordered_grids)

    row_count = (
        (outpost_count + COLUMN_COUNT - 1)
        // COLUMN_COUNT
    )

    # ======================================
    # PANEL DRAWING
    # ======================================

    panel.clear()

    panel.draw_line(
        DIVIDER_X, START_Y,
        DIVIDER_X, max(500, row_count * ROW_HEIGHT),
        "border", 1
    )

    for row in range(1, row_count):

        divider_y = START_Y + row * ROW_HEIGHT - 15

        panel.draw_line(
            DIVIDER_MARGIN, divider_y,
            990, divider_y,
            "border", 1
        )

    # ======================================
    # GRID STATUS
    # ======================================

    for i, g in enumerate(ordered_grids):

        key = g.anchor_id
        prefix = "pm_" + key + "_"

        outpost_names = []

        for outpost_id in sorted(
            g.outpost_ids,
            key=outpost_sort_key
        ):

            outpost = get_component(outpost_id)

            if outpost is not None:
                outpost_names.append(outpost.name())

        if outpost_names:
            outpost_name = " / ".join(outpost_names)
        else:
            outpost_name = "Field Grid"

        col = i % COLUMN_COUNT
        row = i // COLUMN_COUNT

        x = START_X + col * COLUMN_WIDTH
        y = START_Y + row * ROW_HEIGHT

        rate = (
            g.stored / g.capacity
            if g.capacity > 0 else 0
        )

        rate = max(0, min(1, rate))

        # ==================================
        # OUTPOST NAME
        # ==================================

        panel.label(
            x, y,
            outpost_name,
            "caption"
        )

        # ==================================
        # BATTERY STATUS
        # ==================================

        panel.draw_text(
            x, y + 20,
            f"Battery {g.stored:.0f}/{g.capacity:.0f} Wh ({rate:.1%})",
            11
        )

        panel.progress_bar(
            x + 200, y + 15,
            220, 7,
            rate,
            "good-high"
        )

        # ==================================
        # POWER STATUS
        # ==================================

        panel.draw_text(
            x, y + 48,
            f"Generation {g.generated:.1f} W",
            10
        )

        panel.draw_text(
            x + 155, y + 48,
            f"Consumption {g.consumed:.1f} W",
            10
        )

        panel.draw_text(
            x + 315, y + 48,
            f"Net {g.net:+.1f} W",
            10
        )

        # ==================================
        # BATTERY HISTORY GRAPH
        # ==================================

        panel.draw_text(
            x, y + 68,
            "Battery Charge History (Last 5 Days, %)",
            8
        )

        graph_x = x + 35
        graph_y = y + 83
        graph_w = 420
        graph_h = 38

        panel.draw_text(
            x, graph_y,
            "100",
            8
        )

        panel.draw_text(
            x, graph_y + graph_h / 2,
            "50",
            8
        )

        panel.draw_text(
            x, graph_y + graph_h,
            "0",
            8
        )

        panel.draw_line(
            graph_x, graph_y,
            graph_x + graph_w, graph_y,
            "border", 1
        )

        panel.draw_line(
            graph_x, graph_y + graph_h / 2,
            graph_x + graph_w, graph_y + graph_h / 2,
            "border", 1
        )

        panel.draw_line(
            graph_x, graph_y + graph_h,
            graph_x + graph_w, graph_y + graph_h,
            "border", 1
        )

        values = battery_history.get(key, [])

        if len(values) >= 2:

            points = []
            count = len(values)

            for j, value in enumerate(values):

                value = max(0, min(100, value))

                px = (
                    graph_x
                    + graph_w * j / (count - 1)
                )

                py = (
                    graph_y
                    + graph_h * (100 - value) / 100
                )

                points.extend([px, py])

            panel.polyline(
                points,
                "accent",
                2
            )

        elif len(values) == 1:

            value = max(0, min(100, values[0]))

            py = (
                graph_y
                + graph_h * (100 - value) / 100
            )

            panel.draw_circle(
                graph_x + graph_w,
                py,
                3,
                "accent"
            )

        # ==================================
        # FIVE-DAY ENERGY BALANCE
        # ==================================

        panel.draw_text(
            x, y + 135,
            "Power Balance (Last 5 Days, kWh)",
            8
        )

        cell_width = 92

        for j in range(HISTORY_DAYS):

            days_ago = HISTORY_DAYS - j
            target_day = current_day - days_ago
            cell_x = x + j * cell_width

            panel.draw_text(
                cell_x, y + 153,
                str(days_ago) + " Days Ago",
                8
            )

            dg = panel.get_text(
                prefix + "d" + str(target_day) + "_g"
            )

            dc = panel.get_text(
                prefix + "d" + str(target_day) + "_c"
            )

            if dg is not None and dc is not None:

                generated = float(dg) / 1000
                consumed = float(dc) / 1000

                net = generated - consumed

                value_text = f"{net:+.2f}"

            else:

                value_text = "--"

            panel.draw_text(
                cell_x, y + 170,
                value_text,
                9
            )
