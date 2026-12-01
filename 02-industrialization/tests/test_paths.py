from __future__ import annotations

import pytest

from trm_forecast.paths import load_config, project_root


def _make_repo(tmp_path):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "base.yaml").write_text("fred:\n  raw_dir: 00-data/raw/fred\n")
    nested = tmp_path / "01-experimentation" / "notebooks"
    nested.mkdir(parents=True)
    return nested


def test_project_root_found_from_nested_folder(tmp_path):
    nested = _make_repo(tmp_path)
    assert project_root(nested) == tmp_path.resolve()


def test_project_root_missing_config_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        project_root(tmp_path)


def test_load_config_reads_root_config(tmp_path):
    _make_repo(tmp_path)
    assert load_config(tmp_path)["fred"]["raw_dir"] == "00-data/raw/fred"
