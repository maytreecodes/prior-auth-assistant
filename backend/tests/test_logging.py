import json
from pathlib import Path

from app.logging_setup import configure_logging, get_logger


def _lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_each_line_is_json_with_case_id_level_event_timestamp(tmp_path: Path) -> None:
    log_file = tmp_path / "app.jsonl"
    configure_logging(log_file, console=False)
    get_logger().info("case_created", case_id="case-1")
    get_logger().warning("no_case_here")

    first, second = _lines(log_file)
    assert first["event"] == "case_created"
    assert first["case_id"] == "case-1"
    assert first["level"] == "info"
    assert "timestamp" in first
    assert second["case_id"] is None
    assert second["level"] == "warning"


def test_phi_like_fields_are_redacted(tmp_path: Path) -> None:
    log_file = tmp_path / "app.jsonl"
    configure_logging(log_file, console=False)
    get_logger().info(
        "chart_loaded",
        case_id="c",
        name="Jane Doe",
        note_text="patient reports nausea",
        birth_date="1960-01-01",
        resource_count=12,
    )

    raw = log_file.read_text(encoding="utf-8")
    assert "Jane Doe" not in raw
    assert "nausea" not in raw
    assert "1960-01-01" not in raw
    (line,) = _lines(log_file)
    assert line["resource_count"] == 12


def test_log_directory_is_created(tmp_path: Path) -> None:
    log_file = tmp_path / "nested" / "dir" / "app.jsonl"
    configure_logging(log_file, console=False)
    get_logger().info("hello")
    assert log_file.exists()


def test_redaction_is_case_insensitive_substring_and_nested(tmp_path: Path) -> None:
    log_file = tmp_path / "app.jsonl"
    configure_logging(log_file, console=False)
    get_logger().info(
        "x",
        patient_name="Jane Doe",
        FirstName="Janet",
        patient={"Address": "1 Main St", "id": "p-1"},
        items=[{"note": "secret note"}],
    )
    raw = log_file.read_text(encoding="utf-8")
    for leaked in ("Jane Doe", "Janet", "1 Main St", "secret note"):
        assert leaked not in raw
    (line,) = _lines(log_file)
    assert line["patient"] == {"Address": "[redacted]", "id": "p-1"}


def test_exception_message_is_not_logged_but_type_and_frames_are(tmp_path: Path) -> None:
    log_file = tmp_path / "app.jsonl"
    configure_logging(log_file, console=False)
    try:
        raise ValueError("chart says Jane Doe has EGFR exon 19")
    except ValueError:
        get_logger().exception("node_failed", case_id="c1")
    raw = log_file.read_text(encoding="utf-8")
    assert "Jane Doe" not in raw
    (line,) = _lines(log_file)
    assert line["exception"]["type"] == "ValueError"  # type: ignore[index]
    assert line["exception"]["frames"]  # type: ignore[index]


def test_secrets_render_masked_in_logs(tmp_path: Path, make_settings) -> None:  # type: ignore[no-untyped-def]
    from pydantic import SecretStr

    log_file = tmp_path / "app.jsonl"
    configure_logging(log_file, console=False)
    s = make_settings(nvidia_api_key=SecretStr("nvapi-supersecret"))
    get_logger().info("settings_loaded", settings=s, key=s.nvidia_api_key)
    assert "supersecret" not in log_file.read_text(encoding="utf-8")
