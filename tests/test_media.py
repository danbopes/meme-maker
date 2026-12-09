from meme_maker.media import plan_encode

MB50 = 50 * 1024 * 1024


def test_short_clip_keeps_1080p_and_full_audio():
    plan = plan_encode(60, MB50)
    assert plan is not None
    assert plan.short_side == 1080 and plan.audio_kbps == 128


def test_planned_bitrates_fit_inside_the_limit():
    for duration in (30, 120, 400, 900):
        plan = plan_encode(duration, MB50)
        assert plan is not None
        assert (plan.video_kbps + plan.audio_kbps) * 1000 * duration / 8 < MB50


def test_resolution_drops_as_bitrate_falls():
    sides = [plan_encode(d, MB50).short_side for d in (60, 180, 400, 900)]
    assert sides == sorted(sides, reverse=True)
    assert sides[-1] < 1080


def test_unwatchable_bitrate_is_refused():
    assert plan_encode(3 * 3600, MB50) is None


def test_retry_factor_lowers_bitrate():
    assert plan_encode(300, MB50, 0.85).video_kbps < plan_encode(300, MB50).video_kbps
