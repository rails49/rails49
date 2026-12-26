"""What the figure of the speed profiles names: the numbers that act in each
panel, and the key in its header (`tc49.bench.speed_figure`)."""

import dataclasses
import itertools

import pytest
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.text import Text

from tc49.bench.speed_figure import figure_of, key, rate_name
from tc49.bench.speed_profiles import (
    EXPRESS,
    Line,
    blocks,
    clear_road,
    lever,
    profiles,
    shunting,
)


@pytest.fixture(scope="module")
def drawn() -> Figure:
    return figure_of(profiles())


def panels(figure: Figure, scenario: int) -> list[Axes]:
    """The panels of `scenario`: one against distance and one against time
    for 1 to 10, then one each for 11 and 12."""
    if scenario > 10:
        return [figure.axes[scenario + 9]]
    return figure.axes[2 * scenario - 2 : 2 * scenario]


def names(figure: Figure, scenario: int) -> list[str]:
    """Every text in the panels of `scenario`."""
    return [text.get_text() for axes in panels(figure, scenario) for text in axes.texts]


def in_bands(axes: Axes) -> list[Text]:
    """The text in the band of each block."""
    return [text for text in axes.texts if text.get_text().startswith("block ")]


def band_names(figure: Figure, scenario: int, panel: int = 0) -> list[str]:
    """What stands in the bands of the blocks, in the panel against distance
    or, with `panel` 1, against time."""
    return [text.get_text() for text in in_bands(panels(figure, scenario)[panel])]


@pytest.mark.daily
def test_the_distance_panels_of_1_to_8_share_one_x_axis(drawn: Figure) -> None:
    limits = {panels(drawn, scenario)[0].get_xlim() for scenario in range(1, 9)}
    ((left, right),) = limits
    assert left < 0 and right > 4 * 1200 + 3 * 600
    for scenario in (9, 10):
        assert panels(drawn, scenario)[0].get_xlim() not in limits


@pytest.mark.daily
def test_a_band_names_what_the_scenario_sets_for_its_block(drawn: Figure) -> None:
    plain = ["block a", "block b", "block c", "block d"]
    assert band_names(drawn, 1) == plain
    assert band_names(drawn, 8) == ["block a\npassing speed 20", *plain[1:]]
    for scenario, b, c in ((4, 40, 20), (5, 20, 40)):
        assert band_names(drawn, scenario) == [
            "block a",
            f"block b\npassing speed {b}",
            f"block c\npassing speed {c}",
            "block d",
        ]
    assert band_names(drawn, 6) == [
        *plain[:3],
        "block d\nstopping speed 40\ncentered",
    ]
    assert band_names(drawn, 10)[-1] == "block c\nlength 450 mm"


@pytest.mark.daily
def test_no_name_covers_another_or_runs_out_of_its_panel(drawn: Figure) -> None:
    """Each panel's note stands above it. A pixel over the edge of the panel is
    let through."""
    renderer = FigureCanvasAgg(drawn).get_renderer()
    for scenario in range(1, 13):
        for axes in panels(drawn, scenario):
            inside = axes.get_window_extent(renderer)
            boxes = {
                text: text.get_window_extent(renderer)
                for text in axes.texts
                if text.get_transform() != axes.transAxes
            }
            for text, box in boxes.items():
                where = f"{scenario}: {text.get_text()}"
                assert inside.x0 - 1 <= box.x0 and box.x1 <= inside.x1 + 1, where
                assert inside.y0 - 1 <= box.y0 and box.y1 <= inside.y1 + 1, where
            for (one, box), (other, its) in itertools.combinations(boxes.items(), 2):
                assert not box.overlaps(
                    its
                ), f"{scenario}: {one.get_text()} and {other.get_text()}"


@pytest.mark.daily
def test_the_name_of_a_band_is_no_wider_than_its_block(drawn: Figure) -> None:
    renderer = FigureCanvasAgg(drawn).get_renderer()
    block = 1200
    for scenario in range(1, 9):
        axes = panels(drawn, scenario)[0]
        begins, ends = axes.transData.transform([(0, 0), (block, 0)])[:, 0]
        for text in in_bands(axes):
            wide = text.get_window_extent(renderer).width
            assert wide < ends - begins, f"{scenario}: {text.get_text()}"


@pytest.mark.daily
def test_a_start_mid_block_has_its_block_in_the_panel_against_time(
    drawn: Figure,
) -> None:
    assert band_names(drawn, 8, panel=1)[0] == "block a\npassing speed 20"
    assert "block a" not in band_names(drawn, 1, panel=1)


@pytest.mark.daily
def test_the_limit_is_named_where_one_number_gives_it(drawn: Figure) -> None:
    assert "maximum speed 80" in names(drawn, 1)
    assert "passing speed 20" in names(drawn, 3)
    assert "stopping speed 40" in names(drawn, 6)


@pytest.mark.daily
def test_a_far_stop_shows_the_creep_speed_and_the_creep_point(drawn: Figure) -> None:
    for scenario in (1, 2, 3, 4, 5, 7, 8, 9, 10):
        assert "creep speed 10" in names(drawn, scenario), scenario
        assert "creep point" in names(drawn, scenario), scenario
    centered = names(drawn, 6)
    assert "creep speed 10" not in centered and "creep point" not in centered


def test_a_changed_creep_speed_moves_its_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tc49.layout.momentum.CREEP_SPEED_KMH", 5.0)
    assert "creep speed 5" in names(figure_of([clear_road()]), 1)
    assert "creep speed 5, " in key()[3][1]


@pytest.mark.daily
def test_the_full_power_speed_is_marked_where_the_train_gains_speed_through_it(
    drawn: Figure,
) -> None:
    assert names(drawn, 1).count("full-power speed 26.4") == 2
    assert names(drawn, 12).count("full-power speed 26.4") == 1


def test_the_full_power_mark_follows_the_scenario_train() -> None:
    line = Line(
        "A train with a full-power speed of its own",
        "",
        blocks("abc"),
        {EXPRESS: "a"},
        stock={EXPRESS: {"full_power": 50.0}},
    )
    line.requests(EXPRESS, "b.A")
    assert "full-power speed 40" in names(figure_of([line.runs(30)]), 1)


def test_a_changed_shunting_speed_moves_the_lever_and_its_mark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tc49.layout.momentum.SHUNTING_SPEED_KMH", 25.0)
    run = shunting()
    assert max(sample.lever for sample in run.samples) == 25.0
    (panel,) = figure_of([run]).axes
    assert "shunting speed 25" in [text.get_text() for text in panel.texts]


@pytest.mark.daily
def test_only_the_shunting_scenario_shows_the_shunting_speed(drawn: Figure) -> None:
    assert "shunting speed 30" in names(drawn, 12)
    for scenario in range(1, 12):
        assert "shunting speed 30" not in names(drawn, scenario), scenario


@pytest.mark.daily
def test_a_steady_rate_is_named_where_one_number_gives_it(drawn: Figure) -> None:
    assert "+20 acceleration" in names(drawn, 1)
    assert {"\u221235 deceleration", "\u22125 coasting"} <= set(names(drawn, 11))
    assert {"+30 shunting", "\u221245 shunting"} <= set(names(drawn, 12))


@pytest.mark.daily
def test_the_rate_of_a_far_stop_has_no_name(drawn: Figure) -> None:
    """Scenario 10 slows once, for its far stop."""
    slowing = [name for name in names(drawn, 10) if name.startswith("\u2212")]
    assert len(slowing) == 1
    assert " " not in slowing[0]


def test_a_rate_that_two_numbers_give_has_no_name() -> None:
    """Shunting's deceleration is 45."""
    throttle = dataclasses.replace(lever(), deceleration=45.0)
    assert rate_name(-45.0, throttle) == "\u221245"
    assert rate_name(-45.0, dataclasses.replace(throttle, throttle=False)) == (
        "\u221245 deceleration"
    )


def test_the_key_lists_each_number_under_where_it_is_set() -> None:
    assert key() == [
        (
            "a block's properties",
            (
                "passing speed none, stopping speed 30, stop position far, unless"
                " the scenario says"
            ),
        ),
        (
            "the Stock view",
            "acceleration 20, deceleration 35, maximum speed 80, full power 33 %",
        ),
        ("settings", "scale N"),
        (
            "fixed",
            (
                "creep speed 10, creep point 30 mm and 5 % of the block before"
                " the far sensor, coasting rate 5, shunting speed 30, shunting's"
                " acceleration 30 and deceleration 45"
            ),
        ),
        (
            "the example",
            (
                "blocks 1200 mm and transits 600 mm unless the scenario says,"
                " train 400 mm"
            ),
        ),
    ]


@pytest.mark.daily
def test_the_key_is_in_the_header(drawn: Figure) -> None:
    header = "\n".join(text.get_text() for text in drawn.texts)
    for set_in, numbers in key():
        assert set_in in header and numbers in header


@pytest.mark.daily
def test_the_header_says_which_speed_does_not_limit_the_train(drawn: Figure) -> None:
    header = [text.get_text() for text in drawn.texts]
    assert (
        "Inside a block, its passing speed does not limit a train that stops in"
        " it. Its stopping speed does not limit a train that passes it, or one"
        " that comes in above it for a far stop."
    ) in header
