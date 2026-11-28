"""Unit tests for the video verification decision rule."""

from app.features.video_verify import decide_video_verification


class TestDecisionRule:
    def test_medium_confidence_passes(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": True,
            "confidence": "medium",
        }) is True

    def test_high_confidence_passes(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": True,
            "confidence": "high",
        }) is True

    def test_low_confidence_fails(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": True,
            "confidence": "low",
        }) is False

    def test_missing_medicine_fails(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": False,
            "shows_putting_in_mouth": True,
            "confidence": "high",
        }) is False

    def test_missing_mouth_action_fails(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": False,
            "confidence": "high",
        }) is False

    def test_none_fails(self):
        assert decide_video_verification(None) is False

    def test_empty_dict_fails(self):
        assert decide_video_verification({}) is False

    def test_non_dict_fails(self):
        assert decide_video_verification("ok") is False
        assert decide_video_verification([]) is False

    def test_missing_confidence_fails(self):
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": True,
        }) is False

    def test_truthy_but_not_true_fails(self):
        # Must be strictly True, not 1/"yes"/etc. via `is not True` check —
        # actually `1 is not True` in Python, so 1 fails. Verify that.
        assert decide_video_verification({
            "shows_medicine_or_pills": 1,
            "shows_putting_in_mouth": 1,
            "confidence": "high",
        }) is False

    def test_drinking_cue_alone_not_required(self):
        # Swallowing cue is informational only; rule doesn't require it.
        assert decide_video_verification({
            "shows_medicine_or_pills": True,
            "shows_putting_in_mouth": True,
            "shows_drinking_or_swallowing_cue": False,
            "confidence": "medium",
        }) is True
