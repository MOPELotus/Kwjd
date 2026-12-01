"""Move the sole verified inactive master to declared cache-adjacent storage.

Keep its public incoming path, exact receipt and both files until fresh target
SHA verification; never delete the unique copy or touch Windows caches.
"""
import argparse
from contextlib import ExitStack
import fcntl
import json
from pathlib import Path
import re
import shutil
import time
from enhance_stage import atomic_json, sha256
from episode_lifecycle import artifact_path
from linux_stage_handoff import release_verified_file


def copy_reserved(source, target):
    with Path(source).open('rb') as inp, Path(target).open('xb') as out:
        while chunk:=inp.read(16*2**20):
            if shutil.disk_usage(Path(target).parent).free<5*2**30+len(chunk):
                raise ValueError('Copy paused before consuming5GiB reserve; both copies retained')
            out.write(chunk)
    shutil.copystat(source,target)
    return target


def relocate(root, episode, destination):
    root=Path(root).resolve();post=root/'post';public=post/'incoming'
    destination=Path(destination).absolute()
    with ExitStack() as stack:
        for path in [post/'.fixed-submit.lock',post/'jobs/.worker.lock']:
            lock=stack.enter_context(path.open('a'));fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',episode) or public.is_symlink():
            raise ValueError('Only initial real incoming directory and managed episode allowed')
        for path in (post/'jobs').glob('S03E??.json'):
            if json.loads(path.read_text()).get('state') not in ('READY','SUPERSEDED_WAIT_NATIVE25_MASTER'):
                raise ValueError('An active episode owns the incoming area')
        configs=[]
        for path,field in [(root/'.kwjd/storage.json','areas'),(post/'backend/storage.json','zones')]:
            if path.exists():
                data=json.loads(path.read_text())
                if data.get('schema_version')!=1:raise ValueError('Invalid storage declaration')
                configs.append((path,field,data))
        if (not configs or any(destination.parent.resolve()!=Path(d[f]['cache']).resolve().parent for _,f,d in configs)
                or not destination.name.startswith('native25-incoming-') or destination.exists() or destination.is_symlink()):
            raise ValueError('Use fresh incoming directory beside declared cache')
        handoff=json.loads((post/'handoffs'/f'{episode}.master-received.json').read_text())
        queue=json.loads((root/'.kwjd/queued-master-storage.json').read_text())['episodes'][episode]
        master=artifact_path(root,episode,'linux',f'incoming/{episode}.clean-master.mov')
        if (handoff.get('episode')!=episode or handoff.get('transfer_verified') is not True
                or handoff.get('master_frame_rate')!='25/1' or not queue.get('master_handoff_verified')
                or handoff['sha256']!=queue['expected_master_sha256'] or handoff['bytes']!=queue['expected_master_bytes']
                or master.stat().st_nlink!=1 or master.stat().st_size!=handoff['bytes'] or sha256(master)!=handoff['sha256']):
            raise ValueError('Fresh exact received native25 master required')
        inventory={}
        for path in public.rglob('*'):
            if path.is_symlink():raise ValueError('Inner links refused')
            if path.is_dir():continue
            rel=path.relative_to(public).as_posix()
            if path!=master:
                if (not path.is_file() or path.stat().st_nlink!=1 or path.stat().st_size>4096
                        or not re.fullmatch(r'\.S03E\d{2}\.clean-master\.mov\.release-[\w-]+/receipt\.json',rel)):
                    raise ValueError('Unknown file in incoming; retain it')
                receipt=json.loads(path.read_text())
                original=public/path.parent.name.split('.release-')[0][1:]
                if (receipt.get('status')!='released' or receipt.get('original_path')!=str(original)
                        or not re.fullmatch('[0-9a-f]{64}',receipt.get('sha256','')) or original.exists()):
                    raise ValueError('Incomplete prior release journal')
            inventory[rel]=dict(bytes=path.stat().st_size,sha256=sha256(path))
        required=sum(v['bytes'] for v in inventory.values())+5*2**30+2**20
        if shutil.disk_usage(destination.parent).free<required:raise ValueError('Copy cannot preserve5GiB reserve')
        area=post/'reports/incoming-area-relocation';area.mkdir(exist_ok=True)
        stamp=str(time.time_ns());journal=area/(stamp+'.json');old=post/('incoming-retired-'+stamp)
        record=dict(state='COPYING',episode=episode,source=str(public),destination=str(destination),inventory=inventory,original_storage={str(p):d for p,_,d in configs},retired_directory=str(old))
        atomic_json(journal,record);shutil.copytree(public,destination,copy_function=copy_reserved)
        for rel,identity in inventory.items():
            for path in [public/rel,destination/rel]:
                if path.is_symlink() or path.stat().st_size!=identity['bytes'] or sha256(path)!=identity['sha256']:
                    raise ValueError('Copy/source changed; retain both')
        # Both directories verified; preserve the original directory for recovery.
        public.rename(old)
        try:
            public.symlink_to(destination,target_is_directory=True)
            for path,field,data in configs:
                new=json.loads(json.dumps(data));new[field]['incoming']=str(destination);atomic_json(path,new)
            if artifact_path(root,episode,'linux',f'incoming/{master.name}').resolve()!=destination/master.name:
                raise ValueError('Canonical storage boundary validation failed')
        except Exception:
            if public.is_symlink():public.unlink()
            old.rename(public)
            for path,_,data in configs:atomic_json(path,data)
            raise
        record.update(state='SWITCHED_VERIFIED_DUPLICATE_RETAINED');atomic_json(journal,record)
        if sha256(destination/master.name)!=handoff['sha256']:raise ValueError('Target changed; retain old master')
        record['old_master_release']=release_verified_file(old/master.name,handoff['sha256'])
        record.update(state='EXACT_INCOMING_RELOCATED',completed_at=time.time(),unique_master_retained=True,windows_cache_untouched=True)
        atomic_json(journal,record);return record


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--episode',required=True);p.add_argument('--destination',type=Path,required=True);a=p.parse_args();print(json.dumps(relocate(a.root,a.episode,a.destination)))
