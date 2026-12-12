from datetime import datetime
import pytest
import utils

SPEC = "mon-fri 08:00-17:00;sat 08:00-13:00"


def at(day, hhmm):
    # 2026-12-07 is a Monday
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 12, 7 + day, h, m)


@pytest.mark.parametrize(
    "day,hhmm,expected",
    [
        (0, "08:00", True),  # Monday start is inclusive
        (0, "07:59", False),
        (0, "16:59", True),
        (0, "17:00", False),  # end is exclusive
        (4, "12:00", True),  # Friday
        (5, "12:59", True),  # Saturday
        (5, "13:00", False),
        (6, "10:00", False),  # Sunday
    ],
)
def test_window(day, hhmm, expected):
    assert utils.in_send_window(at(day, hhmm), SPEC) is expected


def test_always():
    assert utils.in_send_window(at(6, "03:00"), "always") is True
    assert utils.in_send_window(at(6, "03:00"), None) is True


def test_day_list_and_wrap():
    assert utils.in_send_window(at(6, "10:00"), "sat,sun 09:00-12:00")
    assert utils.in_send_window(at(0, "10:00"), "sat-mon 09:00-12:00")
    assert not utils.in_send_window(at(1, "10:00"), "sat-mon 09:00-12:00")


@pytest.mark.parametrize("spec", ["weekdays 8-5", "xyz 08:00-17:00", "mon 0800-1700"])
def test_invalid_spec(spec):
    with pytest.raises(ValueError):
        utils.parse_send_window(spec)


def test_local_time_is_timezone_aware():
    now = utils.current_local_time("Africa/Johannesburg")
    assert now.utcoffset().total_seconds() == 2 * 3600
