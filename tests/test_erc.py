from bonkbuild import erc


def wired(db, gear, fc="micoair743v2_aio_35a"):
    parts = [db[g] for g in gear]
    radios = [p for p in parts if p.category == "radio"]
    return erc.wire(db[fc], [db[fc], *radios], parts, db[fc].i2c)


def ids(w):
    return [i for i, _ in w.problems]


def test_a_good_set_has_no_problems_and_no_shared_port(db):
    w = wired(db, ["micoair_mtf_02p", "pololu_lis3mdl", "seeed_xiao_esp32c3", "radiomaster_ep1"])
    assert w.problems == []
    ports = [u.name for u in w.uarts.values()]
    assert len(set(ports)) == 3 and w.uarts["radiomaster_ep1"].default == "RC input"


def test_compass_with_5v_pullups_is_kept_off_the_5v_rail(db):
    w = wired(db, ["pololu_lis3mdl"])
    assert ids(w) == ["rail_voltage"], "the board only documents a 5 V rail"
    w = wired(db, ["pololu_lis3mdl", "seeed_xiao_esp32c3"])
    assert w.problems == [] and w.rails["pololu_lis3mdl"][1].v == 3.3
    assert w.loads[("micoair743v2_aio_35a", "5V")] >= 350 + 3, "what hangs on the radio's 3.3 V also loads the 5 V"


def test_reserved_and_receive_only_ports_are_respected(db):
    fc = db["betafpv_matrix_1s_3in1"]
    assert erc.assign_uarts(fc.uarts, [db["seeed_xiao_esp32c3"]])["seeed_xiao_esp32c3"].name != "UART3"
    one = [u for u in fc.uarts if u.name == "UART1"]  # receive only
    assert erc.assign_uarts(one, [db["micoair_mtf_02p"]]) is not None
    assert erc.assign_uarts(one, [db["seeed_xiao_esp32c3"]]) is None


def test_running_out_of_ports_is_an_error(db):
    fc = db["betafpv_f4_1s_12a_v3"]
    gear = [db[g] for g in ("micoair_mtf_02p", "micoair_mtf_01", "seeed_xiao_esp32c3", "radiomaster_ep1")]
    assert ids(erc.wire(fc, [fc], gear, [])) == ["uart_ports"]


def test_i2c_address_clash(db):
    tof = db["pololu_vl53l5cx"]
    twin = tof.model_copy(update={"id": "twin", "name": "Another VL53"})
    assert erc.i2c_clashes([tof, twin])[0][0] == 0x29
    assert erc.i2c_clashes([tof, db["pololu_lis3mdl"]]) == []


def test_board_without_i2c(db):
    fc = db["betafpv_f4_1s_12a_v3"]
    assert "i2c_bus" in ids(erc.wire(fc, [fc], [db["micoair_mg_a01"]], fc.i2c))
