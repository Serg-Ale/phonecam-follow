import settings


def test_missing_or_damaged_file_gives_the_defaults(tmp_path):
    path = tmp_path / "settings.json"
    assert settings.load(path) == settings.DEFAULTS
    path.write_text("not json")
    assert settings.load(path) == settings.DEFAULTS


def test_saved_values_come_back_and_bad_ones_do_not(tmp_path):
    path = tmp_path / "deep" / "settings.json"
    settings.save({"mode": "normal", "fps": 500, "zoom": 1.6, "mirror": "yes"}, path)
    loaded = settings.load(path)
    assert loaded["mode"] == "normal" and loaded["zoom"] == 1.6
    assert loaded["fps"] == 30 and loaded["mirror"] is False
