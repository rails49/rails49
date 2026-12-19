import pytest

from bus.inventory import (
    ADDRESSED_TOPICS,
    AT,
    CV_TRACKS,
    DEVICE_PREFIX,
    DEVICE_TOPICS,
    INBOUND,
    TOPICS,
    WIDGET_TOPICS,
    device_topic,
    is_state_topic,
    leaf,
    split_addressed,
    split_device,
)

REQUEST_WANTED = "tc49/schedule/request_wanted"
REVERSAL_WANTED = "tc49/schedule/reversal_wanted"
LEADING_END_WANTED = "tc49/schedule/leading_end_wanted"
TIMETABLE_WANTED = "tc49/schedule/timetable_wanted"
TIMETABLE_RECORD_WANTED = "tc49/schedule/timetable_record_wanted"
TIMETABLE_RENAME_WANTED = "tc49/schedule/timetable_rename_wanted"
TIMETABLE_REPEAT_WANTED = "tc49/schedule/timetable_repeat_wanted"
ENTRY_WANTED = "tc49/schedule/entry_wanted"
TIMETABLE_START_WANTED = "tc49/schedule/timetable_start_wanted"
TIMETABLE_STOP_WANTED = "tc49/schedule/timetable_stop_wanted"
TIMETABLE_TO_START_WANTED = "tc49/schedule/timetable_to_start_wanted"
TIMETABLE = "tc49/schedule/state/timetable"
FACING = "tc49/schedule/state/facing"
RUN_WANTED = "tc49/dispatch/run_wanted"
RUN = "tc49/dispatch/state/run"
MOVING = "tc49/dispatch/state/moving"
PLACEMENT_WANTED = "tc49/dispatch/placement_wanted"
CANCEL_WANTED = "tc49/dispatch/cancel_wanted"
ARRIVAL_WANTED = "tc49/dispatch/arrival_wanted"
POINT_WANTED = "tc49/dispatch/point_wanted"
REORDER_WANTED = "tc49/dispatch/reorder_wanted"
ALLOCATION = "tc49/dispatch/state/allocation"
SPLIT_WANTED = "tc49/dispatch/split_wanted"
TRAIN_JOINED = "tc49/dispatch/train_joined"
REQUEST_SUBMITTED = "tc49/dispatch/request_submitted"
POINT = "tc49/layout/state/wanted/point"
TRACK = "tc49/layout/state/wanted/track"
SENSOR = "tc49/layout/sensor"
OBSERVED_POINT = "tc49/layout/state/device/point"
OBSERVED_TRACK = "tc49/layout/state/device/track"
LINK = "tc49/layout/state/device/link"
REFUSED = "tc49/layout/state/device/refused"
MODE_WANTED = "tc49/layout/mode_wanted"
THROTTLE_WANTED = "tc49/layout/throttle_wanted"
MODE = "tc49/layout/state/mode"
TAKE_WANTED = "tc49/layout/take_wanted"
THROTTLE_ALIVE = "tc49/layout/throttle_alive"
TAKEN = "tc49/layout/state/taken"
FUNCTION_WANTED = "tc49/layout/function_wanted"
FUNCTIONS = "tc49/layout/state/functions"
UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors"
OVERDUE = "tc49/layout/state/overdue"
FORCED_STOPS = "tc49/layout/state/forced_stops"
SET = "tc49/layout/state/set"
SPEEDS = "tc49/layout/state/speeds"
BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths"
SETTLED_SENSOR = "tc49/layout/state/settled/sensor"
DRIVING_WANTED = "tc49/layout/driving_wanted"
DRIVING = "tc49/layout/state/driving"
POWER_WANTED = "tc49/layout/power_wanted"
POWER = "tc49/layout/state/power"
RAILROAD_WANTED = "tc49/layout/railroad_wanted"
RAILROAD = "tc49/layout/state/railroad"
CLOCK = "tc49/layout/state/clock"
CLOCK_WANTED = "tc49/layout/clock_wanted"
SETTINGS = "tc49/layout/state/settings"
SETTINGS_WANTED = "tc49/layout/settings_wanted"
TEXT = "tc49/ui/state/text"
TOGGLE = "tc49/ui/state/toggle"
BUTTON = "tc49/ui/button"
CV_WANTED = "tc49/layout/cv_wanted"
CV_ASKED = "tc49/layout/cv_asked"
CV_ANSWERED = "tc49/layout/cv_answered"
DECODER_WANTED = "tc49/curves/decoder_wanted"
SETUP = "tc49/curves/state/setup"
MAKES_ROW = "tc49/curves/state/makes"
CURVE = "tc49/curves/state/curve"


def test_an_addressed_device_topic_is_a_state_topic() -> None:
    assert is_state_topic("tc49/layout/state/wanted/point/5")


def test_a_command_is_not_a_state_topic() -> None:
    assert not is_state_topic("tc49/layout/move")
    assert not is_state_topic("tc49/layout/state")


def test_a_device_address_round_trips() -> None:
    assert split_device(device_topic(POINT, "5")) == (POINT, "5")


def test_an_address_of_several_levels_still_round_trips() -> None:
    function = "tc49/layout/state/wanted/function"
    assert split_device(device_topic(function, "460", "2")) == (function, "460/2")


def test_the_track_rows_carry_no_address() -> None:
    for track in (TRACK, OBSERVED_TRACK):
        assert device_topic(track) == track
        assert split_device(track) == (track, "")


def test_a_settled_sensor_is_a_state_row_addressed_by_the_block_end() -> None:
    topic = f"{SETTLED_SENSOR}/up_w.A"
    assert split_device(topic) == (SETTLED_SENSOR, "up_w.A")
    assert is_state_topic(topic)
    assert DEVICE_TOPICS[SETTLED_SENSOR].fields == (AT, "addr", "occupancy")


def test_an_addressed_row_naming_no_device_is_not_a_device_topic() -> None:
    assert split_device(POINT) is None


def test_a_topic_outside_the_vocabulary_does_not_split() -> None:
    assert split_device("tc49/layout/state/power") is None
    assert split_device("tc49/dispatch/state/aspects") is None


def test_every_device_row_repeats_the_address_it_names() -> None:
    for key, row in DEVICE_TOPICS.items():
        assert key.startswith(DEVICE_PREFIX)
        if row.address:
            assert row.fields[1:2] == (row.address,), key
        else:
            assert key in (TRACK, OBSERVED_TRACK)


def test_turning_a_throttle_is_a_pages_to_write() -> None:
    assert THROTTLE_WANTED in INBOUND
    assert TOPICS[THROTTLE_WANTED].fields == (
        "train",
        "speed",
        "throttle",
        "at_once",
        "braking",
        "shunting",
    )


@pytest.mark.parametrize("topic", [RUN_WANTED, RUN, MODE_WANTED, MODE])
def test_the_run_and_a_trains_mode_have_left_the_contract(topic: str) -> None:
    """The contract has no run, and no mode of one train (control's ADR-0078,
    control's ADR-0079)."""
    assert topic not in TOPICS


def test_a_move_names_the_train_the_transit_and_the_block_and_no_speed() -> None:
    assert TOPICS["tc49/layout/move"].fields == (
        "train",
        "connection",
        "transit",
        "into",
        "last",
        "join",
    )


def test_the_driver_says_nothing_alive() -> None:
    """There is no driver app: `layout` works out every speed."""
    assert "tc49/drive/driver_alive_confirmed" not in TOPICS
    assert not [topic for topic in TOPICS if topic.startswith("tc49/drive/")]


def test_one_throttle_holds_a_train_and_layout_states_which() -> None:
    assert {TAKE_WANTED, THROTTLE_ALIVE} <= INBOUND
    assert TOPICS[TAKE_WANTED].fields == ("train", "throttle")
    assert TOPICS[THROTTLE_ALIVE].fields == ("throttle",)
    assert TOPICS[TAKEN].fields == (AT, "taken")
    assert TAKEN not in INBOUND


def test_a_throttle_switches_a_function_and_layout_states_which_are_on() -> None:
    assert FUNCTION_WANTED in INBOUND
    assert TOPICS[FUNCTION_WANTED].fields == ("train", "throttle", "function", "on")
    assert is_state_topic(FUNCTIONS)
    assert FUNCTIONS.startswith("tc49/layout/")
    assert TOPICS[FUNCTIONS].fields == (AT, "functions")
    assert FUNCTIONS not in INBOUND


def test_the_sensors_not_reporting_are_state_no_page_writes() -> None:
    assert is_state_topic(UNKNOWN_SENSORS)
    assert TOPICS[UNKNOWN_SENSORS].fields == (AT, "sensors")
    assert UNKNOWN_SENSORS not in INBOUND


def test_the_trains_layout_stopped_for_not_arriving_are_state_no_page_writes() -> None:
    assert is_state_topic(OVERDUE)
    assert TOPICS[OVERDUE].fields == (AT, "trains")
    assert OVERDUE not in INBOUND


def test_the_trains_stopped_under_a_throttle_are_state_no_page_writes() -> None:
    assert is_state_topic(FORCED_STOPS)
    assert TOPICS[FORCED_STOPS].fields == (AT, "trains")
    assert FORCED_STOPS not in INBOUND


def test_the_transits_whose_points_are_set_are_state_no_page_writes() -> None:
    assert is_state_topic(SET)
    assert TOPICS[SET].fields == (AT, "transits")
    assert SET not in INBOUND


def test_each_blocks_measured_length_is_state_no_page_writes() -> None:
    assert is_state_topic(BLOCK_LENGTHS)
    assert TOPICS[BLOCK_LENGTHS].fields == (AT, "lengths")
    assert BLOCK_LENGTHS not in INBOUND


def test_each_trains_speed_now_is_state_no_page_writes() -> None:
    assert is_state_topic(SPEEDS)
    assert TOPICS[SPEEDS].fields == (AT, "speeds")
    assert SPEEDS not in INBOUND


def test_the_facing_row_states_each_trains_leading_end_and_no_page_writes_it() -> None:
    assert is_state_topic(FACING)
    assert TOPICS[FACING].fields == (AT, "facing", "leading")
    assert FACING not in INBOUND


def test_a_page_changes_a_trains_leading_end_by_naming_the_train() -> None:
    assert not is_state_topic(LEADING_END_WANTED)
    assert TOPICS[LEADING_END_WANTED].fields == ("train",)
    assert LEADING_END_WANTED in INBOUND


def test_the_panel_commands_power_on_a_row_of_its_own() -> None:
    assert POWER_WANTED in INBOUND
    assert TOPICS[POWER_WANTED].fields == ("power",)
    assert TOPICS[POWER].fields == (AT, "power")
    assert POWER not in INBOUND


def test_the_driving_mode_is_a_gesture_and_layouts_state() -> None:
    assert DRIVING_WANTED in INBOUND
    assert TOPICS[DRIVING_WANTED].fields == ("driving",)
    assert TOPICS[DRIVING].fields == (AT, "driving")
    assert DRIVING not in INBOUND


def test_whether_anything_is_moving_is_the_dispatchers_state() -> None:
    assert TOPICS[MOVING].fields == (AT, "moving")
    assert is_state_topic(MOVING)
    assert MOVING not in INBOUND


def test_the_railroad_a_person_loads_is_a_gesture_of_its_own() -> None:
    assert RAILROAD_WANTED in INBOUND
    assert TOPICS[RAILROAD_WANTED].fields == ("railroad",)
    assert TOPICS[RAILROAD].fields == (AT, "name", "built")
    assert RAILROAD not in INBOUND


def test_a_person_cancels_and_reorders_one_request_by_id() -> None:
    assert {CANCEL_WANTED, REORDER_WANTED} <= INBOUND
    assert TOPICS[CANCEL_WANTED].fields == ("id",)
    assert TOPICS[REORDER_WANTED].fields == ("id", "before")
    assert ALLOCATION not in INBOUND


def test_a_person_marks_a_train_split_and_the_allocation_lists_the_marks() -> None:
    assert SPLIT_WANTED in INBOUND
    assert TOPICS[SPLIT_WANTED].fields == ("train", "split")
    assert TOPICS[ALLOCATION].fields == (
        AT,
        "trains",
        "crossing",
        "locks",
        "occupied",
        "requests",
        "split",
    )


def test_a_person_says_a_request_has_arrived_by_its_id() -> None:
    assert ARRIVAL_WANTED in INBOUND
    assert TOPICS[ARRIVAL_WANTED].fields == ("id",)


def test_the_dispatcher_says_which_train_a_join_took_into_which_block() -> None:
    assert TRAIN_JOINED not in INBOUND
    assert TOPICS[TRAIN_JOINED].fields == ("train", "joined", "block")


def test_a_request_may_name_vias_follow_an_earlier_one_and_name_a_train_to_join() -> (
    None
):
    assert TOPICS[REQUEST_SUBMITTED].fields == (
        "id",
        "train",
        "depart",
        "dest",
        "via",
        "after",
        "join",
    )
    assert REQUEST_SUBMITTED not in INBOUND


def test_a_wanted_request_may_name_vias_and_a_train_to_join() -> None:
    assert TOPICS[REQUEST_WANTED].fields == ("train", "dest", "via", "join")
    assert REQUEST_WANTED in INBOUND


def test_an_admitted_request_carries_its_vias() -> None:
    assert TOPICS["tc49/dispatch/request_admitted"].fields == (
        "id",
        "dest",
        "via",
        "pruned",
    )


def test_the_inbound_topics_are_the_inventorys_marked_rows() -> None:
    """Any page may write a marked row, so a new mark must fail here until it is
    added on purpose. Do not relax this to a subset check."""
    assert INBOUND == {
        REQUEST_WANTED,
        REVERSAL_WANTED,
        LEADING_END_WANTED,
        TIMETABLE_WANTED,
        TIMETABLE_RECORD_WANTED,
        TIMETABLE_RENAME_WANTED,
        TIMETABLE_REPEAT_WANTED,
        ENTRY_WANTED,
        TIMETABLE_START_WANTED,
        TIMETABLE_STOP_WANTED,
        TIMETABLE_TO_START_WANTED,
        PLACEMENT_WANTED,
        CANCEL_WANTED,
        ARRIVAL_WANTED,
        SPLIT_WANTED,
        REORDER_WANTED,
        POINT_WANTED,
        THROTTLE_WANTED,
        POWER_WANTED,
        RAILROAD_WANTED,
        DRIVING_WANTED,
        CLOCK_WANTED,
        TAKE_WANTED,
        THROTTLE_ALIVE,
        FUNCTION_WANTED,
        SETTINGS_WANTED,
        CV_WANTED,
        DECODER_WANTED,
    }
    assert not any(is_state_topic(topic) for topic in INBOUND)


def test_layout_states_the_fast_clock() -> None:
    assert TOPICS[CLOCK].fields == (AT, "time", "speed_up")
    assert CLOCK not in INBOUND


def test_a_person_sets_the_fast_clock_from_any_page() -> None:
    assert TOPICS[CLOCK_WANTED].fields == ("time", "speed_up")
    assert CLOCK_WANTED in INBOUND


def test_the_settings_row_says_the_gap_and_the_silences() -> None:
    assert TOPICS[SETTINGS].fields == (
        AT,
        "point_gap",
        "short_blocks",
        "throttle_silence",
        "sensor_silence",
        "arrival_allowance",
        "confirm_time",
        "clear_hold",
        "scale",
    )
    assert SETTINGS not in INBOUND


def test_a_person_sets_the_railroads_settings_from_any_page() -> None:
    assert TOPICS[SETTINGS_WANTED].fields == (
        "point_gap",
        "short_blocks",
        "throttle_silence",
        "sensor_silence",
        "arrival_allowance",
        "confirm_time",
        "clear_hold",
        "scale",
    )
    assert SETTINGS_WANTED in INBOUND


def test_no_state_row_is_browser_writable() -> None:
    """Two pages are two writers, and a state topic keeps only the last value
    (control's ADR-0035)."""
    assert not [
        topic for topic, row in TOPICS.items() if row.browser and is_state_topic(topic)
    ]


def test_the_observed_rows_state_their_fields_in_order() -> None:
    assert DEVICE_TOPICS[OBSERVED_POINT].fields == (AT, "addr", "position")
    assert DEVICE_TOPICS[OBSERVED_TRACK].fields == (AT, "power", "reason")
    assert DEVICE_TOPICS[LINK].fields == (AT, "id", "link", "detail")
    assert DEVICE_TOPICS[REFUSED].fields == (AT, "id", "addr", "detail")


def test_a_sensor_report_is_an_event_naming_its_sensor_in_the_payload() -> None:
    """An event, so that no old report waits on the broker after a restart."""
    assert not is_state_topic(SENSOR)
    assert SENSOR not in DEVICE_TOPICS
    assert split_device(SENSOR) is None
    assert TOPICS[SENSOR].fields == ("addr", "occupancy", "reason")
    assert not TOPICS[SENSOR].browser


def test_a_link_is_keyed_by_whatever_the_publisher_calls_itself() -> None:
    assert split_device(device_topic(LINK, "the shed")) == (LINK, "the shed")
    assert DEVICE_TOPICS[LINK].address == "id"


def test_a_refusal_is_keyed_by_the_publisher_and_not_by_the_device() -> None:
    assert split_device(device_topic(REFUSED, "the shed")) == (REFUSED, "the shed")
    assert DEVICE_TOPICS[REFUSED].address == "id"


def test_the_two_halves_of_the_vocabulary_are_named_apart() -> None:
    assert DEVICE_TOPICS[POINT].fields == DEVICE_TOPICS[OBSERVED_POINT].fields
    assert POINT != OBSERVED_POINT
    assert split_device(device_topic(OBSERVED_POINT, "5")) == (OBSERVED_POINT, "5")


def test_no_device_row_is_browser_writable() -> None:
    assert all(is_state_topic(key) for key in DEVICE_TOPICS)
    assert not any(row.browser for row in DEVICE_TOPICS.values())


def test_names_are_unique_across_the_four_mappings() -> None:
    """The trace records a row by its name alone."""
    names = (
        [leaf(topic) for topic in TOPICS]
        + [key.removeprefix(DEVICE_PREFIX) for key in DEVICE_TOPICS]
        + [key.removeprefix("tc49/ui/") for key in WIDGET_TOPICS]
        + [leaf(key) for key in ADDRESSED_TOPICS]
    )
    assert len(names) == len(set(names))


def test_a_text_widgets_row_is_state_any_writer_with_no_fields() -> None:
    assert WIDGET_TOPICS[TEXT].fields == ()
    assert not WIDGET_TOPICS[TEXT].browser
    assert is_state_topic(TEXT)


def test_a_text_widgets_topic_ends_in_its_name() -> None:
    assert is_state_topic(TEXT + "/current")


def test_a_toggles_row_is_state_browser_writable_with_no_fields() -> None:
    """The one state row a page writes: its payload is always the whole value
    (control's ADR-0087 decision 3)."""
    assert WIDGET_TOPICS[TOGGLE].fields == ()
    assert WIDGET_TOPICS[TOGGLE].browser
    assert is_state_topic(TOGGLE + "/lights")


def test_the_toggle_row_stays_out_of_inbound() -> None:
    """The toggle and button rows are patterns, so a page reads their marks off
    `WIDGET_TOPICS`."""
    assert not [topic for topic in INBOUND if topic.startswith("tc49/ui/")]


def test_a_buttons_row_is_an_event_browser_writable_with_no_fields() -> None:
    assert WIDGET_TOPICS[BUTTON].fields == ()
    assert WIDGET_TOPICS[BUTTON].browser
    assert not is_state_topic(BUTTON + "/horn")


def test_every_state_row_leads_with_the_stamp_and_no_event_row_carries_one() -> None:
    """The widget rows are left out: their payload is raw."""
    for topic, row in {**TOPICS, **DEVICE_TOPICS, **ADDRESSED_TOPICS}.items():
        if is_state_topic(topic):
            assert row.fields[0] == AT, topic
        else:
            assert AT not in row.fields, topic


def test_layout_is_asked_to_take_a_move_back_and_says_when_it_has() -> None:
    for topic in ("tc49/layout/withdraw_wanted", "tc49/layout/move_withdrawn"):
        assert TOPICS[topic].fields == ("train", "transit", "into")
        assert topic not in INBOUND
        assert not is_state_topic(topic)


def test_layout_says_a_pass_it_timed_as_an_event_no_page_writes() -> None:
    topic = "tc49/layout/pass_timed"
    assert TOPICS[topic].fields == (
        "train",
        "block",
        "entry",
        "seconds",
        "length",
        "cars",
        "addr",
        "fraction",
    )
    assert topic not in INBOUND
    assert not is_state_topic(topic)


def test_a_page_asks_for_a_cv_and_layout_asks_the_hardware() -> None:
    request = ("id", "track", "addr", "cv", "value")
    assert TOPICS[CV_WANTED].fields == request
    assert TOPICS[CV_ASKED].fields == request
    assert TOPICS[CV_ANSWERED].fields == ("id", "cv", "value", "failed")
    assert CV_WANTED in INBOUND
    assert CV_ASKED not in INBOUND
    assert CV_ANSWERED not in INBOUND
    assert not any(is_state_topic(t) for t in (CV_WANTED, CV_ASKED, CV_ANSWERED))
    assert CV_TRACKS == ("main", "programming")


def test_the_loaded_timetable_is_the_schedulers_state_and_two_gestures_ask() -> None:
    assert TOPICS[TIMETABLE_WANTED].fields == ("timetable", "new")
    assert TOPICS[TIMETABLE_RECORD_WANTED].fields == ("record",)
    assert {TIMETABLE_WANTED, TIMETABLE_RECORD_WANTED} <= INBOUND
    assert TOPICS[TIMETABLE].fields == (
        AT,
        "timetable",
        "phase",
        "record",
        "start",
        "repeat",
        "trains",
        "entries",
        "stop",
    )
    assert is_state_topic(TIMETABLE)
    assert TIMETABLE not in INBOUND


def test_a_page_changes_an_entry_and_renames_the_loaded_timetable() -> None:
    assert TOPICS[ENTRY_WANTED].fields == ("was", "now")
    assert TOPICS[TIMETABLE_RENAME_WANTED].fields == ("to",)
    assert {ENTRY_WANTED, TIMETABLE_RENAME_WANTED} <= INBOUND


def test_a_page_sets_the_loaded_timetables_repeat() -> None:
    assert TOPICS[TIMETABLE_REPEAT_WANTED].fields == ("repeat",)
    assert TIMETABLE_REPEAT_WANTED in INBOUND
    assert not is_state_topic(TIMETABLE_REPEAT_WANTED)


def test_a_person_starts_a_loaded_timetable_from_any_page() -> None:
    assert TOPICS[TIMETABLE_START_WANTED].fields == ()
    assert TIMETABLE_START_WANTED in INBOUND


def test_a_person_stops_a_running_timetable_from_any_page() -> None:
    assert TOPICS[TIMETABLE_STOP_WANTED].fields == ()
    assert TIMETABLE_STOP_WANTED in INBOUND
    assert not is_state_topic(TIMETABLE_STOP_WANTED)


def test_a_person_sends_the_trains_to_their_start_blocks_from_any_page() -> None:
    assert TOPICS[TIMETABLE_TO_START_WANTED].fields == ()
    assert TIMETABLE_TO_START_WANTED in INBOUND
    assert not is_state_topic(TIMETABLE_TO_START_WANTED)


def test_a_speed_curve_is_a_state_row_addressed_by_the_decoder() -> None:
    topic = f"{CURVE}/11"
    assert is_state_topic(topic)
    assert split_addressed(topic) == (CURVE, "11")
    assert split_device(topic) is None


def test_a_bare_addressed_key_names_no_row() -> None:
    assert split_addressed(CURVE) is None
    assert split_addressed("tc49/layout/state/power") is None


def test_every_addressed_row_repeats_the_address_after_the_stamp() -> None:
    for key, row in ADDRESSED_TOPICS.items():
        assert row.address, key
        assert row.fields[1:2] == (row.address,), key
    assert ADDRESSED_TOPICS[CURVE].fields == (
        AT,
        "addr",
        "points",
        "measured",
        "measurements",
        "top",
        "estimated",
    )
    assert ADDRESSED_TOPICS[SETUP].fields == (
        AT,
        "addr",
        "action",
        "state",
        "detail",
    )


def test_a_page_asks_curves_for_an_action_on_a_decoder() -> None:
    assert DECODER_WANTED in INBOUND
    assert not is_state_topic(DECODER_WANTED)
    assert TOPICS[DECODER_WANTED].fields == ("addr", "action", "make")


def test_the_decoder_makes_are_state_no_page_writes() -> None:
    assert is_state_topic(MAKES_ROW)
    assert MAKES_ROW not in INBOUND
    assert TOPICS[MAKES_ROW].fields == (AT, "makes")


def test_a_setup_row_is_a_state_row_addressed_by_the_decoder() -> None:
    topic = f"{SETUP}/11"
    assert is_state_topic(topic)
    assert split_addressed(topic) == (SETUP, "11")
    assert split_device(topic) is None
    assert split_addressed(SETUP) is None
