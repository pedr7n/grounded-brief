from brief.format import money, percent, points


def test_money_uses_brazilian_separators():
    assert money(47200000) == "R$ 47.200.000,00"


def test_money_negative():
    assert money(-500.5) == "-R$ 500,50"


def test_percent_is_signed_by_default():
    assert percent(2.85) == "+2,85%"
    assert percent(-1.1) == "-1,10%"


def test_percent_zero_has_no_sign():
    assert percent(0) == "0,00%"
    assert percent(0.001) == "0,00%"


def test_percent_unsigned_share():
    assert percent(45, places=1, signed=False) == "45,0%"


def test_points():
    assert points(1.44) == "+1,44 p.p."
    assert points(-0.12) == "-0,12 p.p."


def test_rounding_is_half_up():
    # As a binary float 0.125 rounds to 0.12 with Python's round(); a report should say 0,13.
    assert percent(0.125) == "+0,13%"
    assert money(2.675) == "R$ 2,68"
