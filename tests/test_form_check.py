"""Unit tests for the LINE form-check flow: commands and result formatting."""

from app.features.form_check import (
    format_result,
    is_cancel,
    is_command,
    parse_start,
)


class TestParseStart:
    def test_plain_form_defaults_to_push_up(self):
        assert parse_start("form") == "push_up"

    def test_prefix_with_movement(self):
        assert parse_start("FORM SQUAT") == "squat"
        assert parse_start("form check push-up") == "push_up"
        assert parse_start("form split squat") == "split_squat"

    def test_direct_movement_name(self):
        assert parse_start("plank") == "plank"
        assert parse_start("pullup") == "pull_up"

    def test_thai_commands(self):
        assert parse_start("ฟอร์ม") == "push_up"
        assert parse_start("ฟอร์มสควอท") == "squat"
        assert parse_start("ตรวจฟอร์ม ท่าดันพื้น") == "push_up"

    def test_not_a_command(self):
        assert parse_start("hello there") is None
        assert parse_start("format") is None
        assert parse_start("") is None

    def test_unknown_movement_falls_back(self):
        assert parse_start("form nonsense") == "push_up"


class TestCancel:
    def test_cancel_words(self):
        assert is_cancel("cancel")
        assert is_cancel(" ยกเลิก ")
        assert not is_cancel("form")

    def test_commands_skip_language_switch(self):
        assert is_command("form")
        assert is_command("ยกเลิก")
        assert not is_command("hello there")


class TestVideoRouting:
    def test_form_state_routes_to_form_check(self, monkeypatch):
        from app import main

        calls = {}
        monkeypatch.setattr(
            main.db, "get_state",
            lambda uid: ("awaiting_form_video", {"movement": "squat"}))
        monkeypatch.setattr(
            main.form_check, "handle_video",
            lambda event, uid, movement: calls.update(
                form=(uid, movement)))
        monkeypatch.setattr(
            main.video_verify, "handle_video",
            lambda event, uid: calls.update(medicine=uid))

        main._handle_video(object(), "U1")
        assert calls == {"form": ("U1", "squat")}

    def test_no_form_state_routes_to_medicine(self, monkeypatch):
        from app import main

        calls = {}
        monkeypatch.setattr(main.db, "get_state", lambda uid: (None, None))
        monkeypatch.setattr(
            main.form_check, "handle_video",
            lambda event, uid, movement: calls.update(form=uid))
        monkeypatch.setattr(
            main.video_verify, "handle_video",
            lambda event, uid: calls.update(medicine=uid))

        main._handle_video(object(), "U1")
        assert calls == {"medicine": "U1"}


def _result(**overrides):
    base = {
        "movement_id": "push_up",
        "movement_name": "Push-Up",
        "reps": 8,
        "hold_seconds": 0,
        "frames_with_pose": 90,
        "frames_total": 100,
        "confidence_label": "medium",
        "percentile": 20,
        "percentile_low": 14,
        "percentile_high": 26,
        "faults": [{
            "id": "hip_sag",
            "severity": "high",
            "cause": "Core control may be letting the hips drop.",
            "cue": "Squeeze glutes and brace the trunk.",
            "drills": ["Plank", "Dead bug"],
        }],
        "top_faults": ["hip_sag"],
    }
    base.update(overrides)
    return base


class TestFormatResult:
    def test_english_result(self):
        text = format_result(_result(), "en")
        assert "Push-Up" in text
        assert "Reps: 8" in text
        assert "percentile 20" in text
        assert "range 14-26" in text
        assert "hip sag" in text
        assert "Squeeze glutes" in text
        assert "Plank" in text
        assert "not a diagnosis" in text

    def test_thai_result(self):
        text = format_result(_result(), "th")
        assert "จำนวน: 8" in text
        assert "เปอร์เซ็นไทล์ 20" in text
        assert "ช่วง 14-26" in text
        assert "ไม่ใช่การวินิจฉัย" in text

    def test_low_confidence_hides_percentile(self):
        text = format_result(_result(confidence_label="low"), "en")
        assert "No percentile" in text
        assert "percentile 20" not in text
        assert "Re-film" in text

    def test_no_pose_asks_for_refilm(self):
        text = format_result(_result(frames_with_pose=0), "en")
        assert "couldn't find a person" in text
        assert "Reps" not in text

    def test_no_faults(self):
        text = format_result(_result(faults=[], top_faults=[]), "en")
        assert "No major faults" in text

    def test_zero_reps_calls_it_out(self):
        text = format_result(_result(reps=0), "en")
        assert "No complete rep" in text
        assert "side" in text

    def test_pushup_depth_line(self):
        text = format_result(
            _result(metrics={"left_elbow": 102.0, "right_elbow": 98.0}), "en")
        assert "Elbow depth: 98" in text
        assert "target 70-95" in text

    def test_hold_movement(self):
        text = format_result(
            _result(movement_id="plank", movement_name="Plank",
                    reps=0, hold_seconds=42.5), "en")
        assert "Hold: 42.5s" in text
        assert "No complete rep" not in text
