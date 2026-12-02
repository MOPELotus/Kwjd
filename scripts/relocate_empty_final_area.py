"""Relocate an empty declared final area between serial episodes.

No media is deleted or moved. Both the previous empty directory and a private
transaction report remain, and all normal final/receipt gates still apply.
"""
from contextlib import ExitStack
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import time

from enhance_stage import atomic_json, sha256
from episode_lifecycle import artifact_path


def inventory(directory, public):
    """Only completed, tiny release journals may accompany the empty media area."""
    result = {}
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ValueError('Inner final-area links refused')
        if path.is_dir():
            continue
        relative = path.relative_to(directory)
        if (not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 4096
                or not re.fullmatch(r'\.enhancement-staging/S03E\d{2}/[0-9a-f]{16}-[0-9a-f]{16}/\.enhancement\.concat\.mkv\.release-[\w-]+/receipt\.json', relative.as_posix())):
            raise ValueError('Final area contains files other than completed release journals')
        data = json.loads(path.read_text())
        original = public / relative.parent.parent / 'enhancement.concat.mkv'
        if (data.get('status') != 'released' or data.get('original_path') != str(original)
                or not re.fullmatch('[0-9a-f]{64}', data.get('sha256', '')) or original.exists()):
            raise ValueError('Release journal is incomplete or has inconsistent identity')
        result[str(relative)] = dict(bytes=path.stat().st_size, sha256=sha256(path))
    return result


def relocate(root, destination):
    root = Path(root).resolve()
    post = root / 'post'
    public = post / 'final'
    destination = Path(destination).absolute()
    report = post / 'reports/final-area-relocation' / (str(time.time_ns()) + '.json')
    with ExitStack() as stack:
        for path in [post / '.fixed-submit.lock', post / 'jobs/.worker.lock']:
            handle = stack.enter_context(path.open('a'))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not public.is_symlink():
            raise ValueError('Only an explicitly declared final-area link may relocate')
        old = public.resolve(strict=True)
        configs = []
        for path, field in [(root / '.kwjd/storage.json', 'areas'),
                            (post / 'backend/storage.json', 'zones')]:
            if not path.exists():
                continue
            data = json.loads(path.read_text())
            if (data.get('schema_version') != 1
                    or Path(data.get(field, {}).get('final', '')).resolve() != old):
                raise ValueError('Existing final storage declarations disagree')
            configs.append((path, field, data))
        if not configs:
            raise ValueError('Explicit local storage declaration required')
        cache_parents = {Path(data[field]['cache']).resolve(strict=True).parent
                         for _, field, data in configs}
        if (len(cache_parents) != 1 or destination.parent.resolve() not in cache_parents
                or destination.exists() or destination.is_symlink()
                or not destination.name.startswith('native25-final-')):
            raise ValueError('Use a fresh final directory beside the declared cache')
        before = inventory(old, public)
        for path in (post / 'jobs').glob('S03E??.json'):
            if json.loads(path.read_text()).get('state') not in (
                    'READY', 'SUPERSEDED_WAIT_NATIVE25_MASTER'):
                raise ValueError('An episode is still active; final relocation refused')
        if shutil.disk_usage(destination.parent).free < 5 * 2**30 + 256 * 2**20:
            raise ValueError('Destination cannot preserve5GiB reserve')
        journal = dict(state='PREPARED', at=time.time(), source=str(old),
                       destination=str(destination), original_directory_preserved=True,
                       media_files_moved=0, preserved_release_journals=before,
                       original_declarations={str(p): d for p, _, d in configs})
        report.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(report, journal)
        shutil.copytree(old, destination)
        if inventory(old, public) != before or inventory(destination, public) != before:
            raise ValueError('Release journal inventory changed; preserve both copies')
        temporary = public.with_name('final.relocation-link')
        if temporary.exists() or temporary.is_symlink():
            raise ValueError('Previous relocation link retained; inspect before retry')
        try:
            temporary.symlink_to(destination, target_is_directory=True)
            os.replace(temporary, public)
            for path, field, data in configs:
                revised = json.loads(json.dumps(data))
                revised[field]['final'] = str(destination)
                atomic_json(path, revised)
            artifact_path(root, 'S03E10', 'linux', 'final/S03E10.final-1080p60.mkv')
        except Exception:
            if temporary.is_symlink():
                temporary.unlink()
            temporary.symlink_to(old, target_is_directory=True)
            os.replace(temporary, public)
            for path, _, data in configs:
                atomic_json(path, data)
            journal.update(state='ROLLED_BACK', at=time.time())
            atomic_json(report, journal)
            raise
        journal.update(state='COMPLETE_EMPTY_FINAL_AREA_RELOCATED', at=time.time())
        atomic_json(report, journal)
        return journal


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--destination', type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(relocate(a.root, a.destination)))
