from theme import FALLBACK, load_colors


def test_reads_the_omarchy_colors(tmp_path):
    path = tmp_path / "colors.toml"
    path.write_text(
        'accent = "#819890"\nbackground = "#131516"\nlighter_background = "#1C2224"\n'
    )
    colors = load_colors(path)
    assert colors["accent"] == "#819890"
    assert colors["surface"] == "#1C2224"
    assert colors["foreground"] == FALLBACK["foreground"]


def test_falls_back_without_omarchy(tmp_path):
    assert load_colors(tmp_path / "missing.toml") == FALLBACK
