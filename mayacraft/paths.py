"""File names and paths for the job index, stage outputs and world library."""

from __future__ import annotations

import re
from pathlib import Path

_JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")

# Data dir
DB_FILE = "mayacraft.db"
JOBS_DIR = "jobs"
WORLDS_DIR = "worlds"
LIBRARY_DIR = "library"
ACTIVE_LINK = "active"
STARTER_WORLD_ID = "starter"

# Job stage outputs
BRIEF = "brief.json"
BUILD_SCRIPT = "build.py"
CANVAS = "canvas.npz"
RUN_LOG = "run.log"
REPORT = "report.json"
PREVIEW = "preview.png"  # also the thumbnail copied into each world dir
EVENT_LOG = "log.jsonl"
LLM_DIR = "llm"
EXPORT_DIR = "export"
PAD_DIR = "export-pad"  # the pad bundle levelling natural terrain under an added build

# Export bundle inside EXPORT_DIR
MANIFEST = "manifest.json"
VOXELS = "voxels.bin"  # raw little-endian uint16 voxel array

# World dir
LEVEL_DAT = "level.dat"
LEVEL_NAME = "levelname.txt"
WORLD_DB_DIR = "db"
WORLD_META = "mayacraft.json"

# .mcworld download (a zip of a world dir's Bedrock files, for import into Minecraft)
MCWORLD = "world.mcworld"
MCWORLD_ICON = "world_icon.jpeg"  # Bedrock's world-list thumbnail, from the world's preview.png


def db_path(data_dir: Path) -> Path:
    return data_dir / DB_FILE


def jobs_dir(data_dir: Path) -> Path:
    return data_dir / JOBS_DIR


def job_dir(data_dir: Path, job_id: str) -> Path:
    """One job's directory. Example: `job_dir(Path("data"), "7f3a")` -> `data/jobs/7f3a`."""
    if not _JOB_ID.fullmatch(job_id):
        raise ValueError(f"invalid job id: {job_id!r}")
    return jobs_dir(data_dir) / job_id


def build_attempt(job_dir: Path, attempt: int) -> Path:
    """The saved script for one attempt: build.<attempt>.py."""
    stem, suffix = BUILD_SCRIPT.rsplit(".", 1)
    return job_dir / f"{stem}.{attempt}.{suffix}"


def export_dir(job_dir: Path) -> Path:
    return job_dir / EXPORT_DIR


def pad_dir(job_dir: Path) -> Path:
    return job_dir / PAD_DIR


def llm_exchange(job_dir: Path, number: int, stage: str) -> Path:
    """Path for a numbered exchange; require a positive number and an ASCII alphanumeric/_ stage."""
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("exchange number must be a positive integer")
    if not stage or not all(c.isascii() and (c.isalnum() or c == "_") for c in stage):
        raise ValueError("invalid exchange stage name")
    return job_dir / LLM_DIR / f"{number}-{stage}.json"


def worlds_dir(data_dir: Path) -> Path:
    """The directory BDS sees as its worlds folder (holds `active` and `library/`)."""
    return data_dir / WORLDS_DIR


def library_dir(data_dir: Path) -> Path:
    return worlds_dir(data_dir) / LIBRARY_DIR


def world_dir(data_dir: Path, world_id: str) -> Path:
    return library_dir(data_dir) / world_id


def active_link(data_dir: Path) -> Path:
    """The `active` symlink BDS loads (`LEVEL_NAME=active`)."""
    return worlds_dir(data_dir) / ACTIVE_LINK


def active_target(world_id: str) -> Path:
    """The relative target `active` points at: `library/<world_id>`."""
    return Path(LIBRARY_DIR) / world_id
