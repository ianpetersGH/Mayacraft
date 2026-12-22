"""Tests for job id validation and the confined job path layout."""

import pytest

from mayacraft import paths


@pytest.mark.parametrize("job_id", ["", "..", "a/b", "a\\b", "a" * 129])
def test_job_dir_rejects_invalid_ids(tmp_path, job_id):
    with pytest.raises(ValueError, match="invalid job id"):
        paths.job_dir(tmp_path, job_id)


@pytest.mark.parametrize("job_id", ["a", "0", "Z", "a_-09AZ", "a" * 128, "9" + "_-" * 63 + "Z"])
def test_job_dir_accepts_boundary_valid_ids_without_creating_files(tmp_path, job_id):
    data_dir = tmp_path / "absent"
    assert paths.job_dir(data_dir, job_id) == data_dir / "jobs" / job_id
    assert list(tmp_path.iterdir()) == []
