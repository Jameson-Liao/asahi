voltage_mv = "mV"
voltage_v = "V"
acceleration = "mG"
current_ma = "mA"
current_ua = "uA"
percent = "%"
temperature = "degC"
freq_hz = "Hz"
freq_mhz = "mHz"
freq_ghz = "GHz"
register = "Ohm"
register_k = "KOhm"
register_m = "MOhm"
power = "dB"
time_ms = "ms"
time_s = "s"
time_m = "m"
time_h = "h"


prodcut_map = {
    "000a": "rd",
}

product_family_map = {
    "000a": "rd",
}

led_cmd_mapping = {
    "holder": {0: {"red": 0xA3, "white": 0xA9}, 1: {"white": 0xC1}},
    "charger": {
        1: {"red": 0xA4, "white": 0xA5, "amber": 0xAA},
        2: {"white": 0xA6},
        3: {"white": 0xA7},
        4: {"white": 0xA8},
    },
}

stations_mapping = {
    "RD": {"BRINGUP_MT0": "SFT0000",
            "Rd_MT0": "SFT0001"
           },
}

ch_mapping = {
    2404: 0x01,
    2442: 0x14,
    2478: 0x26,
    2480: 0x27,
}

power_mapping = {
    -20: 0x01,
    -14.7: 0x02,
    -11.7: 0x03,
    -11.4: 0x04,
    -8.4: 0x05,
    -8.1: 0x06,
    -5.1: 0x07,
    -4.9: 0x08,
    -2.1: 0x09,
    -1.6: 0x0A,
    1.4: 0x0B,
    1.7: 0x0C,
    4.7: 0x0D,
    5.0: 0x0E,
    8: 0x0F,
    6: 0x1F,
    0: 0x00,
}
