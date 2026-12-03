"""Release a reviewed cloud master without requiring Windows final delivery.

The unique reviewed final, source programs, subtitles and an independently
verified lossless mix recovery file remain. This never writes delivery receipts.
"""
from contextlib import ExitStack
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import time

from enhance_stage import atomic_json, check_space, probe, sha256
from episode_lifecycle import artifact_path
from jigong_quality import verify_quality
from linux_stage_handoff import decoded_pcm_hash, release_verified_file, resume_verified_release
from subtitle_review_supervisor import validate_episode


def enabled():
    config = Path(__file__).resolve().parents[1] / 'config/projects/jigong-s03.json'
    return json.loads(config.read_text())['lifecycle'].get('release_reviewed_cloud_master_before_windows_receipt') is True


def recovery_directory(root, episode, fallback):
    """An explicitly declared, cache-adjacent archive may retain the native mix."""
    if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',episode):
        raise ValueError('Original mix episode outside managed task')
    config=Path(root)/'.kwjd/storage.json'
    if not config.exists():return Path(fallback)
    storage=json.loads(config.read_text());areas=storage.get('areas',{})
    if 'audio_recovery' not in areas:return Path(fallback)
    base=Path(areas['audio_recovery']);cache=Path(areas.get('cache',''))
    if (storage.get('schema_version')!=1 or not base.is_absolute() or not cache.is_absolute()
            or base.is_symlink() or base.parent.resolve(strict=True)!=cache.resolve(strict=True).parent
            or not base.name.startswith('native25-original-mixes-')
            or (base.exists() and not base.is_dir())):
        raise ValueError('Original mix archive must be explicitly declared beside owned cache')
    target=base/episode
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError('Original mix episode archive link/file refused')
    return target


def release(root, episode):
    root = Path(root).resolve(); post = root / 'post'
    if not enabled():
        return dict(episode=episode, state='DISABLED')
    if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])', episode):
        raise ValueError('Episode outside managed native25 task')
    area = post / 'reports' / (episode + '-reviewed-stage-release-v1')
    if area.is_symlink() or not area.resolve().is_relative_to((post / 'reports').resolve()):
        raise ValueError('Recovery area escaped project reports')
    ledger_path = area / 'release.json'
    manifest_path = post / 'handoffs' / (episode + '.cloud-final.json')
    if not manifest_path.is_file():
        return dict(episode=episode, state='WAIT_ACTUAL_PUBLISHED_QC')
    manifest = json.loads(manifest_path.read_text())
    master = artifact_path(root, episode, 'linux', 'incoming/' + episode + '.clean-master.mov')
    prior = json.loads(ledger_path.read_text()) if ledger_path.exists() else {}
    if prior.get('state') == 'RELEASED_AFTER_ACTUAL_QC':
        if (prior.get('final_sha256') != manifest.get('sha256') or master.exists()
                or not Path(prior['preserved_mix']['path']).is_file()):
            raise ValueError('Completed stage release identity/recovery changed; retain replacements')
        return prior
    with ExitStack() as stack:
        for path in [post / '.fixed-submit.lock', post / 'jobs/.worker.lock']:
            handle = stack.enter_context(path.open('a'))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        job = json.loads((post / 'jobs' / (episode + '.json')).read_text())
        if job.get('state') != 'READY':
            return dict(episode=episode, state='WAIT_JOB_COMPLETE')
        hold = post / 'handoffs' / (episode + '.cleanup-hold.json')
        if hold.exists() and json.loads(hold.read_text()).get('active') is True:
            return dict(episode=episode, state='WAIT_EXPLICIT_MEDIA_HOLD')
        quality = verify_quality(root, episode=episode)
        report = json.loads((post / 'reports' / (episode + '.json')).read_text())
        if (manifest.get('server_quality_checked') is not True
                or manifest.get('sha256') != quality['final_sha256']
                or manifest.get('quality_evidence_sha256') != quality['quality_sha256']
                or job.get('master_sha256') != report['master_sha256']
                or not validate_episode(root, episode)):
            raise ValueError('Published actual QC and original source preservation required')
        final = artifact_path(root, episode, 'linux', 'final/' + episode + '.final-1080p60.mkv')
        before = final.stat()
        if before.st_size != report['bytes'] or sha256(final) != quality['final_sha256']:
            raise ValueError('Unique final changed; retain master')
        registry = json.loads((root / '.kwjd/artifacts' / (episode + '.linux.json')).read_text())
        registered = next((x for x in registry['artifacts'] if x['relative'] == 'incoming/' + master.name), {})
        if (registry.get('episode') != episode or registry.get('role') != 'linux'
                or registered.get('fingerprint', {}).get('sha256') != report['master_sha256']):
            raise ValueError('Exact received master must already be registered')
        if master.exists() and (master.stat().st_nlink != 1 or sha256(master) != report['master_sha256']):
            raise ValueError('Received master replaced or linked; preserve it')
        if not master.exists() and not (prior.get('state') == 'VERIFIED_RELEASE_INTENT'
                                       and prior.get('final_sha256') == report['sha256']):
            raise ValueError('Missing master without matching stage-release intent')
        area.mkdir(parents=True, exist_ok=True)
        backup = recovery_directory(root, episode, area)
        backup.mkdir(parents=True, exist_ok=True)
        recovery = backup / 'original-mix.flac'
        if recovery.is_symlink():
            raise ValueError('Audio recovery link refused')
        candidate = recovery
        if not recovery.exists():
            pending = recovery.with_suffix('.pending.flac')
            if pending.exists() or pending.is_symlink():
                raise ValueError('Interrupted recovery audio retained; inspect before retry')
            seconds = report['master_duration']
            rate = report['audio_source_sample_rate']
            check_space(backup, int(seconds * rate * 2 * 4) + 1024**2, 5)
            # Copy the original mixed FLAC stream: no gain, resampling or encode.
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-n',
                            '-i', str(final), '-map', '0:a:0', '-c:a', 'copy', str(pending)], check=True)
            candidate = pending
        audio = next(x for x in probe(candidate)['streams'] if x['codec_type'] == 'audio')
        if (audio['codec_name'] != 'flac' or int(audio['sample_rate']) != report['audio_sample_rate']
                or int(audio.get('bits_per_raw_sample', 0)) != 24
                or decoded_pcm_hash(candidate) != report['decoded_pcm_sha256']):
            raise ValueError('Recovery original mix is not exact native24bit PCM')
        if candidate != recovery:
            candidate.rename(recovery)
        if not validate_episode(root, episode):
            raise ValueError('Original source or sealed subtitles changed during recovery; retain master')
        after = final.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError('Final changed during recovery; retain master')
        decision = dict(episode=episode, state='VERIFIED_RELEASE_INTENT', at=time.time(),
                        master_sha256=report['master_sha256'], final_sha256=report['sha256'],
                        quality_evidence_sha256=quality['quality_sha256'],
                        master_path=str(master), master_bytes=registered['fingerprint']['bytes'],
                        preserved_mix=dict(path=str(recovery), sha256=sha256(recovery),
                                           bytes=recovery.stat().st_size, decoded_pcm_sha256=report['decoded_pcm_sha256']),
                        unique_final_retained=True, source_program_and_sealed_subtitles_retained=True,
                        windows_receipt_required=False, windows_receipt_fabricated=False)
        atomic_json(ledger_path, decision)
        if master.exists():
            decision['isolated_master_release_receipt'] = release_verified_file(master, report['master_sha256'])
        elif not resume_verified_release(master, report['master_sha256']):
            raise ValueError('Interrupted release lacks isolated-inode proof')
        decision.update(state='RELEASED_AFTER_ACTUAL_QC', completed_at=time.time())
        atomic_json(ledger_path, decision)
        return decision


def release_ready_candidates(root):
    """Pure-tool timer hook; no model request, Worker creation or delivery deletion."""
    if not enabled():
        return []
    root = Path(root); results = []
    for path in sorted((root / 'post/jobs').glob('S03E??.json')):
        episode = path.stem
        if json.loads(path.read_text()).get('state') != 'READY':
            continue
        if not (root / 'post/final' / (episode + '.final-1080p60.mkv')).is_file():
            continue  # Already delivered/cleaned, or final not yet published.
        if not (root / 'post/reports' / (episode + '.quality.json')).is_file():
            continue
        try:
            results.append(release(root, episode))
        except BlockingIOError:
            results.append(dict(episode=episode, state='WAIT_ORIGINAL_WORKER_LEASE'))
        except Exception as error:
            results.append(dict(episode=episode, state='NEEDS_ATTENTION', error=str(error)))
    return results


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--episode', required=True)
    a = p.parse_args()
    print(json.dumps(release(a.root, a.episode)))
