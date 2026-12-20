"""Configuration defaults, roundtrip and validation."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from lore import config
from lore.config import Config, ConfigError


def test_defaults_roundtrip() -> None:
    parsed = config.loads(config.dump_default())
    assert parsed == Config()
    assert parsed.privacy.consent is False
    assert parsed.effects.safe_zones == ((0.02, 0.04, 0.22, 0.60),)
    assert parsed.export.targets == ("json", "css", "vscode", "terminal")


def test_missing_file_gives_defaults_without_consent(tmp_path: Path) -> None:
    loaded = config.load(tmp_path / "missing.toml")
    assert loaded == Config()
    assert not config.collectors_enabled(loaded)


def test_load_file(tmp_path: Path) -> None:
    path = tmp_path / "lore.toml"
    path.write_text(
        config.dump_default().replace("consent = false", "consent = true", 1),
        encoding="utf-8",
    )
    loaded = config.load(path)
    assert loaded.privacy.consent is True
    assert config.collectors_enabled(loaded)


def test_unknown_keys_warn_but_load(caplog: pytest.LogCaptureFixture) -> None:
    noisy = config.dump_default()
    noisy = noisy.replace("[render]\n", "[render]\nnot_a_real_key = 5\n", 1)
    noisy = noisy.replace("schema_version = 1", "schema_version = 1\nmystery = true", 1)
    with caplog.at_level(logging.WARNING, logger="lore.config"):
        loaded = config.loads(noisy)
    assert loaded.render.style == "slate"
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "not_a_real_key" in messages
    assert "mystery" in messages


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("strength = 0.8", "strength = 1.7", "effects.strength"),
        ("strength = 0.8", "strength = -0.1", "effects.strength"),
        ('style = "slate"', 'style = "marble"', "render.style"),
        ('mode = "dark"', 'mode = "sepia"', "render.mode"),
        ("interval_minutes = 60", "interval_minutes = 0", "render.interval_minutes"),
        (
            "half_life_traffic_days = 60",
            "half_life_traffic_days = 0",
            "model.half_life_traffic_days",
        ),
        ("confirm_polls = 2", "confirm_polls = 1.5", "stress.confirm_polls"),
        ("poll_minutes = 5", "poll_minutes = 0", "stress.poll_minutes"),
        ("legibility_budget = 0.085", "legibility_budget = 0.0001", "effects.legibility_budget"),
        ("window_days = 14", "window_days = 0", "palette.window_days"),
        ("accent_chroma_floor = 0.09", "accent_chroma_floor = 0.9", "palette.accent_chroma_floor"),
        ("width = 0", "width = -5", "render.width"),
        ("height = 0", "height = 1.5", "render.height"),
        ("consent = false", 'consent = "yes"', "privacy.consent"),
        ("seed = 0", "seed = -1", "render.seed"),
    ],
)
def test_out_of_range_values_raise_with_key_path(old: str, new: str, key: str) -> None:
    text = config.dump_default().replace(old, new, 1)
    with pytest.raises(ConfigError) as info:
        config.loads(text)
    assert key in str(info.value)


def test_enum_values_valid() -> None:
    text = config.dump_default()
    text = text.replace('style = "slate"', 'style = "oak"', 1)
    text = text.replace('mode = "dark"', 'mode = "light"', 1)
    loaded = config.loads(text)
    assert (loaded.render.style, loaded.render.mode) == ("oak", "light")


def test_invalid_safe_zones() -> None:
    zone_line = "  [0.02, 0.04, 0.22, 0.60]   # icon column, left\n"
    text = config.dump_default().replace(zone_line, "  [0.5, 0.4, 0.2, 0.6],\n", 1)
    with pytest.raises(ConfigError) as info:
        config.loads(text)
    assert "effects.safe_zones[0]" in str(info.value)
    text2 = config.dump_default().replace(zone_line, "  [0.1, 0.1, 0.2],\n", 1)
    with pytest.raises(ConfigError) as info2:
        config.loads(text2)
    assert "effects.safe_zones[0]" in str(info2.value)
    text3 = config.dump_default().replace("0.22, 0.60]", "0.22, 1.6]", 1)
    with pytest.raises(ConfigError):
        config.loads(text3)


def test_custom_stress_tables() -> None:
    custom_line = "custom = []                  # [[stress.custom]] tables, see 12.5"
    text = config.dump_default().replace(
        custom_line,
        '[[stress.custom]]\nname = "failures"\ncommand = ["python", "-c", "print(1)"]\nmax = 2.0',
    )
    loaded = config.loads(text)
    assert len(loaded.stress.custom) == 1
    custom = loaded.stress.custom[0]
    assert custom.name == "failures"
    assert custom.command == ("python", "-c", "print(1)")
    assert custom.max == 2.0


def test_invalid_custom_stress() -> None:
    base = config.dump_default().replace(
        "custom = []                  # [[stress.custom]] tables, see 12.5",
        '[[stress.custom]]\nname = "x"\ncommand = []',
    )
    with pytest.raises(ConfigError) as info:
        config.loads(base)
    assert "stress.custom[0].command" in str(info.value)


def test_close_threshold_above_open_threshold_rejected() -> None:
    text = config.dump_default().replace("close_threshold = 0.15", "close_threshold = 0.60", 1)
    with pytest.raises(ConfigError):
        config.loads(text)


def test_invalid_toml_and_root() -> None:
    with pytest.raises(ConfigError):
        config.loads("this is [not toml")
    with pytest.raises(ConfigError):
        config.loads("schema_version = 2\n")
    with pytest.raises(ConfigError):
        config.loads('render = "dark"\n')


def test_export_targets_validated() -> None:
    text = config.dump_default().replace(
        'targets = ["json", "css", "vscode", "terminal"]',
        'targets = ["json", "not-a-target"]',
        1,
    )
    with pytest.raises(ConfigError) as info:
        config.loads(text)
    assert "export.targets" in str(info.value)
    ok = config.dump_default().replace(
        'targets = ["json", "css", "vscode", "terminal"]',
        'targets = ["json", "all"]',
        1,
    )
    assert config.loads(ok).export.targets == ("json", "all")


def test_stress_git_and_boolean_fields() -> None:
    text = config.dump_default()
    text = text.replace("git_enabled = false", "git_enabled = true", 1)
    text = text.replace("git_repos = []", 'git_repos = ["/tmp/one"]', 1)
    loaded = config.loads(text)
    assert loaded.stress.git_enabled is True
    assert loaded.stress.git_repos == ("/tmp/one",)
