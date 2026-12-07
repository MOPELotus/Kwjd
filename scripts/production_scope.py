"""Bind an explicitly isolated story profile to its own private data root."""
import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def bound_project(root):
    root = Path(root).resolve()
    marker = root / '.kwjd/production-project.json'
    if not marker.exists():
        return None
    if marker.is_symlink():
        raise ValueError('Production root marker must be a regular file')
    data = json.loads(marker.read_text())
    relative = Path(data.get('profile', ''))
    profile = (REPO / relative).resolve(strict=True)
    if relative.is_absolute() or not profile.is_relative_to(REPO / 'config/projects'):
        raise ValueError('Production profile must be versioned under config/projects')
    project = json.loads(profile.read_text())
    if (data.get('schema_version') != 1 or data.get('project_id') != project.get('project_id')
            or project.get('isolated_data_root') is not True):
        raise ValueError('Independent story/root identity differs')
    return profile, project


def validate_root(root, profile):
    root, profile = Path(root).resolve(), Path(profile).resolve()
    project = json.loads(profile.read_text())
    bound = bound_project(root)
    if project.get('isolated_data_root') is True:
        if (root == (Path.home() / 'qingqingwu').resolve() or bound is None
                or bound[0] != profile):
            raise ValueError('Independent production requires its own explicitly bound data root')
    elif root != (Path.home() / 'qingqingwu').resolve() or bound is not None:
        raise ValueError('Legacy production requires its configured ~/qingqingwu data root')
    return root


def worker_root(profile):
    profile = Path(profile).resolve()
    project = json.loads(profile.read_text())
    value = os.environ.get('KWJD_DATA_ROOT')
    root = Path(value).expanduser() if value else Path.home() / 'qingqingwu'
    if not root.is_absolute():
        raise ValueError('Worker data root must be absolute')
    return validate_root(root, profile)
