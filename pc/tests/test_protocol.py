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


def test_format_set_command_torque():
    assert protocol.format_set_command("T", 25.0, True) == "SET T 10.0 1"


def test_format_set_command_speed_stop():
    assert protocol.format_set_command("S", 1500, False) == "SET S 1500 0"


def test_format_set_command_clamps_current():
    assert protocol.format_set_command("T", 50.0, True) == "SET T 10.0 1"


def test_format_set_command_clamps_negative_current():
    assert protocol.format_set_command("T", -50.0, True) == "SET T -10.0 1"


def test_parse_t1_line():
    line = "T1 48.0 -5.0 -4.8 1200"
    assert protocol.parse_telemetry(line) == {
        "type": "T1",
        "bus_voltage": 48.0,
        "bus_current": -5.0,
        "phase_current": -4.8,
        "speed": 1200,
    }


def test_parse_t2_line():
    # status=0x01(RUNNING), err_b3=0x10 -> bit4 = Overheat_Controller
    line = "T2 35 60 01 10 00 00"
    result = protocol.parse_telemetry(line)
    assert result["type"] == "T2"
    assert result["ctrl_temp"] == 35
    assert result["motor_temp"] == 60
    assert result["running"] is True
    assert result["speed_mode"] is False
    assert result["errors"]["Overheat_Controller"] is True
    assert result["errors"]["Overcurrent"] is False


def test_parse_comment_line():
    assert protocol.parse_telemetry("# handshake waiting")["type"] == "log"


def test_parse_garbage_returns_none():
    assert protocol.parse_telemetry("xyz random") is None


def test_all_error_names_order():
    names = protocol.all_error_names()
    assert names[0] == "Overcurrent"
    assert "CAN" in names
    assert len(names) == 22  # 8 + 8 + 6
