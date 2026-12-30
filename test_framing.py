from itertools import pairwise

from framing import MAX_EXTRA_ZOOM, Framer

DT = 1 / 30


def run(framer, face, seconds):
    return [framer.update(face, DT) for _ in range(int(seconds / DT))]


def test_brief_head_movements_are_ignored():
    f = Framer(2560, 1440, zoom=1.4, auto=False)
    start = run(f, (1280, 640), 3)[-1]
    assert run(f, (1330, 650), 1)[-1] == start


def test_staying_slightly_off_center_gets_centered():
    f = Framer(2560, 1440, zoom=1.4, auto=False)
    run(f, (1280, 640), 3)
    left, _, w, _ = run(f, (1350, 640), 6)[-1]
    assert abs(left + w / 2 - 1350) < 2


def test_follows_smoothly_without_overshoot():
    f = Framer(2560, 1440, zoom=1.4, auto=False)
    lefts = [c[0] for c in run(f, (1600, 640), 4)]
    assert all(b >= a for a, b in pairwise(lefts))
    assert max(b - a for a, b in pairwise(lefts)) < 30
    crop_w = 2560 / f.zoom
    assert abs(lefts[-1] + crop_w / 2 - 1600) < 5


def test_crop_stays_inside_frame():
    f = Framer(2560, 1440, zoom=1.4, auto=False)
    for left, top, w, h in run(f, (2559, 0), 5):
        assert (
            left >= 0 and top >= -1e-9 and left + w <= 2560 + 1e-9 and top + h <= 1440
        )


def test_holds_then_recenters_when_face_is_lost():
    f = Framer(2560, 1440, zoom=1.4, auto=False)
    held = run(f, (1700, 640), 4)[-1]
    assert abs(run(f, None, 2)[-1][0] - held[0]) < 2
    left, _, w, _ = run(f, None, 6)[-1]
    assert abs(left + w / 2 - 1280) < 5


def test_auto_zoom_centers_a_face_near_the_edge():
    f = Framer(2560, 1440)
    left, _, w, _ = run(f, (1700, 640), 6)[-1]
    assert f.current_zoom > 1.4
    assert abs(left + w / 2 - 1700) < 10


def test_auto_zoom_is_capped_and_returns():
    f = Framer(2560, 1440)
    run(f, (2500, 640), 6)
    assert f.current_zoom <= 1.25 + MAX_EXTRA_ZOOM + 1e-6
    run(f, (1280, 640), 12)
    assert abs(f.current_zoom - 1.25) < 0.01


def test_auto_zoom_frames_a_face_low_in_the_picture():
    f = Framer(2560, 1440)
    _, top, _, h = run(f, (1280, 940), 8)[-1]
    assert abs((940 - top) / h - 0.42) < 0.02


def test_hold_freezes_the_frame_where_it_is():
    f = Framer(2560, 1440)
    moving = run(f, (1800, 640), 0.4)[-1]
    held = [f.hold() for _ in range(300)]
    assert all(c == moving for c in held)


def test_zoom_keys_work_while_held_and_stay_inside():
    f = Framer(2560, 1440)
    run(f, (2500, 640), 6)
    f.hold()
    f.change_zoom(-1.0, held=True)
    left, top, w, h = f.hold()
    assert (
        left >= 0
        and top >= -1e-9
        and left + w <= 2560 + 1e-9
        and top + h <= 1440 + 1e-9
    )


def test_turning_auto_zoom_off_keeps_the_zoom_you_see():
    f = Framer(2560, 1440)
    run(f, (2100, 640), 6)
    seen = f.current_zoom
    f.set_auto(False)
    run(f, (2100, 640), 4)
    assert abs(f.current_zoom - seen) < 1e-6
    f.set_auto(True)
    assert f.zoom == 1.25


def test_zoom_by_hand_takes_over_from_auto():
    f = Framer(2560, 1440)
    run(f, (1280, 640), 2)
    f.change_zoom(0.1)
    run(f, (1280, 640), 6)
    assert not f.auto
    assert abs(f.current_zoom - 1.35) < 0.01


def test_center_eases_out_to_the_whole_picture():
    f = Framer(2560, 1440)
    run(f, (1700, 640), 4)
    for _ in range(300):
        left, top, w, _h = f.center(1.0, DT)
    assert abs(left) < 2 and abs(top) < 2 and abs(w - 2560) < 4


def test_comic_zoom_closes_up_on_the_face_at_once():
    framer = Framer(2560, 1440)
    for _ in range(30):
        framer.update((1280, 720, 300), 1 / 30)
    normal = framer.current_zoom
    framer.set_comic(True)
    for _ in range(30):
        framer.update((1280, 720, 300), 1 / 30)
    assert framer.current_zoom > normal * 1.6
    framer.set_comic(False)
    for _ in range(60):
        framer.update((1280, 720, 300), 1 / 30)
    assert abs(framer.current_zoom - normal) < 0.1


def test_comic_zoom_is_steady_with_a_jittery_face():
    framer = Framer(2560, 1440)
    framer.set_comic(True)
    zooms = []
    for i in range(90):
        framer.update((1280, 720, 300 + (-1) ** i * 20), 1 / 30)
        zooms.append(framer.current_zoom)
    assert max(zooms[30:]) - min(zooms[30:]) < 0.03


def test_without_comic_zoom_distance_changes_nothing():
    framer = Framer(2560, 1440)
    for width in (300, 150):
        for _ in range(30):
            framer.update((1280, 720, width), 1 / 30)
    assert abs(framer.current_zoom - framer.zoom) < 0.01


def test_following_a_steady_walk_has_no_stop_and_go():
    f = Framer(1920, 1080, zoom=1.25, auto=False)
    run(f, (700, 540), 2)
    lefts = []
    for i in range(30 * 8):
        lefts.append(f.update((700 + 2 * i, 540), DT)[0])
    speeds = [b - a for a, b in pairwise(lefts[120:])]
    assert min(speeds) > 1.5  # never stops while the face keeps walking
    assert max(abs(b - a) for a, b in pairwise(speeds)) < 0.5  # and never jerks


def test_a_near_face_never_has_its_hair_cut():
    # Measured on a real take: the face is near, with little room above it.
    f = Framer(1920, 1080)
    crops = run(f, (780, 400, 340), 8)
    top, height = crops[-1][1], crops[-1][3]
    assert (400 - 340 - top) / height > 0.04
    assert f.current_zoom < 1.3  # no zooming in just to center it


def test_the_hair_stays_in_when_the_person_sits_up():
    f = Framer(1920, 1080)
    run(f, (960, 560, 300), 4)
    _, top, _, height = run(f, (960, 470, 300), 4)[-1]
    assert (470 - 300 - top) / height > 0.04


def test_shots_glide_and_come_back():
    f = Framer(2560, 1440)
    face = (1280, 760, 300)
    run(f, face, 3)
    f.set_shot("close")
    zooms = []
    for _ in range(150):
        f.update(face, DT)
        zooms.append(f.current_zoom)
    assert abs(zooms[-1] - 1.75) < 0.02
    assert max(b - a for a, b in pairwise(zooms)) < 0.03  # a glide, not a punch
    f.set_shot("wide")
    run(f, face, 6)
    assert abs(f.current_zoom - 1.0) < 0.01
    f.set_shot("medium")
    run(f, face, 6)
    assert abs(f.current_zoom - 1.25) < 0.02


def test_a_narrow_window_gets_a_wider_medium_shot_and_gives_the_zoom_back():
    f = Framer(1920, 1080)
    face = (500, 500, 250)  # off center: elsewhere auto zoom would move in
    run(f, face, 4)
    before = f.current_zoom
    assert before >= 1.25
    f.set_shot("close")
    f.set_narrow(True, face)
    assert f.shot == "medium" and f.current_zoom == 1.0  # a cut, not a glide
    run(f, face, 4)
    assert abs(f.current_zoom - 1.0) < 0.01
    f.set_shot("close")
    run(f, face, 4)
    assert abs(f.current_zoom - 1.4) < 0.02
    f.set_shot("medium")
    f.set_narrow(False, face)
    run(f, face, 6)
    assert abs(f.current_zoom - before) < 0.05


def test_zooming_by_hand_in_a_narrow_window_stays_there():
    f = Framer(1920, 1080)
    face = (960, 500, 200)
    f.set_narrow(True, face)
    f.change_zoom(0.1)
    run(f, face, 4)
    assert abs(f.current_zoom - 1.1) < 0.01
    f.set_narrow(False, face)
    assert f.auto and abs(f.current_zoom - 1.25) < 0.01
