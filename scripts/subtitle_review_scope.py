"""Explicit per-root subtitle scope; never expands the retired Jigong task."""
import json
from pathlib import Path


def project(root):
    marker=Path(root)/'.kwjd/subtitle-review-project.json'
    if not marker.exists():return None
    data=json.loads(marker.read_text())
    # New story admission is narrow and independent of production profiles.
    if marker.is_symlink() or data.get('project')!='wutou-s03' or data.get('episodes')!=['S03E20','S03E21']:
        raise ValueError('Invalid independent subtitle scope')
    config=Path(__file__).resolve().parents[1]/'config/ocr/wutou-s03.json'
    return json.loads(config.read_text())


def require_episode(root, episode):
    config=project(root)
    allowed=([f"{config['season']}E{n:02d}" for n in config['episodes']] if config
             else [f'S03E{n:02d}' for n in range(2,15)])
    if episode not in allowed:raise ValueError('Episode outside this subtitle project')


def review_policy(root=None):
    config=project(root) if root is not None else None
    if config is None:
        config=json.loads((Path(__file__).resolve().parents[1]/'config/projects/jigong-s03.json').read_text())
    return config.get('subtitle_review',{})
