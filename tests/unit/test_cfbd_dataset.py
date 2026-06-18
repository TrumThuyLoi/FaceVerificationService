"""Unit tests for CFBD dataset helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.datasets import cfbd as dataset


def test_default_dataset_root() -> None:
    root = dataset.dataset_root()
    assert root.name == "CFBD"


def test_dataset_root_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom = tmp_path / "custom_cfbd"
    custom.mkdir()
    monkeypatch.setenv("DATASET_CFBD_PATH", str(custom))
    assert dataset.dataset_root() == custom.resolve()


def test_model_id_from_filename() -> None:
    assert dataset.model_id_from_filename("D0001_H_c.jpg") == "D0001"
    assert dataset.model_id_from_filename("PD0042_21_c.jpg") == "PD0042"
    assert dataset.model_id_from_filename("PS0010_24_1_c.jpg") == "PS0010"
    assert dataset.model_id_from_filename("S0003_22_c.jpg") == "S0003"
    assert dataset.model_id_from_filename("not_cfbd.jpg") is None


def test_stimuli_layout_keeps_distinct_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASET_CFBD_PATH", str(tmp_path))
    stimuli = tmp_path / "Stimuli"
    stimuli.mkdir()
    (stimuli / "D0001_H_c.jpg").write_bytes(b"jpeg")
    (stimuli / "PD0001_21_c.jpg").write_bytes(b"jpeg")
    (stimuli / "D0002_U_c.jpg").write_bytes(b"jpeg")

    assert dataset.iter_model_ids() == ["D0001", "D0002", "PD0001"]
    assert len(dataset.image_paths_for_model("D0001")) == 1
    assert len(dataset.image_paths_for_model("PD0001")) == 1
    assert dataset.is_dataset_available() is True


def test_sample_probe_images_respects_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASET_CFBD_PATH", str(tmp_path))
    stimuli = tmp_path / "Stimuli"
    stimuli.mkdir()
    for idx in range(3):
        (stimuli / f"D{idx + 1:04d}_H_c.jpg").write_bytes(b"jpeg")

    probes = dataset.sample_probe_images(limit=2)
    assert len(probes) == 2


def test_is_dataset_available_false_when_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = tmp_path / "missing"
    monkeypatch.setenv("DATASET_CFBD_PATH", str(missing))
    assert dataset.is_dataset_available() is False


def test_first_model_with_min_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASET_CFBD_PATH", str(tmp_path))
    stimuli = tmp_path / "Stimuli"
    stimuli.mkdir()
    (stimuli / "D0001_a.jpg").write_bytes(b"x")
    (stimuli / "D0001_b.jpg").write_bytes(b"y")
    (stimuli / "D0002_a.jpg").write_bytes(b"z")

    result = dataset.first_model_with_min_images(min_count=2)

    assert result == ("D0001", [stimuli / "D0001_a.jpg", stimuli / "D0001_b.jpg"])


def test_first_two_distinct_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASET_CFBD_PATH", str(tmp_path))
    stimuli = tmp_path / "Stimuli"
    stimuli.mkdir()
    (stimuli / "D0001_a.jpg").write_bytes(b"x")
    (stimuli / "D0002_a.jpg").write_bytes(b"y")

    result = dataset.first_two_distinct_models(min_images_each=1)

    assert result == (("D0001", stimuli / "D0001_a.jpg"), ("D0002", stimuli / "D0002_a.jpg"))


def test_image_path_repo_relative(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASET_CFBD_PATH", str(tmp_path))
    stimuli = tmp_path / "Stimuli"
    stimuli.mkdir()
    image = stimuli / "D0001_H_c.jpg"
    image.write_bytes(b"jpeg")

    rel = dataset.image_path_repo_relative(image)

    assert rel.endswith("data/CFBD/Stimuli/D0001_H_c.jpg")
