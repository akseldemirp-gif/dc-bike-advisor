import pytest
from advisor import advice, options

good = dict(temperature=3, rain=40, wind=32, aqi=100, alerts=[])
rides = dict(pair=True, best=None)


@pytest.mark.parametrize(
    "key,value",
    [
        ("rain", 41),
        ("wind", 33),
        ("temperature", 2),
        ("aqi", 101),
        ("alerts", ["Flood warning"]),
    ],
)
def test_bad_weather_wins_even_without_route(key, value):
    assert advice({**good, key: value}, None, rides, [])[0] == "Don’t ride"


def test_limits_and_missing():
    assert advice(good, True, rides, [])[0] == "Ride"
    assert advice(dict(good, aqi=None), True, rides, [])[0] == "Unable to advise"
    assert advice(good, None, rides, [])[0] == "Unable to advise"


def test_options(monkeypatch):
    monkeypatch.setattr("advisor.distance", lambda a, b: b)
    station = dict(point=500, renting=True, returning=True, bikes=1, docks=1)
    vehicle = dict(point=400, reserved=False, disabled=False, range=6.5)
    result = options([station], [vehicle], None, None, 5)
    assert result["pair"] and result["best"]
    for change in [
        dict(point=401),
        dict(range=6.4),
        dict(range=None),
        dict(reserved=True),
        dict(disabled=True),
    ]:
        result = options(
            [dict(station, docks=0)], [{**vehicle, **change}], None, None, 5
        )
        assert not result["pair"] and not result["best"]
        assert advice(good, True, result, [])[0] == "No nearby option"
        assert advice(good, True, result, ["Lime"])[0] == "Unable to advise"
