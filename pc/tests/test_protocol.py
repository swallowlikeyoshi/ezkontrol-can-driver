from canmotor import protocol


def test_encode_target_current_positive():
    assert protocol.encode_target_current(25.0) == 32250


def test_encode_target_current_negative_regen():
    assert protocol.encode_target_current(-5.0) == 31950


def test_encode_target_current_zero():
    assert protocol.encode_target_current(0.0) == 32000


def test_encode_target_speed():
    assert protocol.encode_target_speed(1500) == 33500


def test_encode_target_speed_negative():
    assert protocol.encode_target_speed(-1000) == 31000


def test_decode_current_negative():
    assert protocol.decode_current(31950) == -5.0


def test_decode_voltage():
    assert protocol.decode_voltage(480) == 48.0


def test_decode_speed_negative():
    assert protocol.decode_speed(31000) == -1000


def test_decode_temp():
    assert protocol.decode_temp(65) == 25
