"""Retry receipt-authorized cleanup under the original media queue lease.

This is a pure tool, not a production Worker or model supervisor. It never
creates receipts, restarts media, or removes the following episode's cache.
"""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from enhance_stage import atomic_json
from jigong_quality import delivery_step

ORDINALS='first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth'.split()


def step(root, episode):
    root=Path(root);post=root/'post';status=post/f'reports/{episode}.delivery-cleanup-status.json'
    if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',episode):raise ValueError('Episode outside managed task')
    try:
        result=delivery_step(root,episode=episode)
    except ValueError as error:
        if str(error)!='Worker is active; cleanup refused':
            atomic_json(status,dict(at=time.time(),state='NEEDS_ATTENTION',episode=episode,error=str(error)));raise
        result=dict(stage='WAIT_SOLE_WORKER_IDLE_QUEUE_LOCK',reason='Matching actual receipt; await sole original Worker idle lease, without stopping media')
    except Exception as error:
        atomic_json(status,dict(at=time.time(),state='NEEDS_ATTENTION',episode=episode,error=str(error)));raise
    atomic_json(status,dict(at=time.time(),state=result['stage'],episode=episode,**result))
    if result['stage']=='DELIVERED_AND_GENERATED_ARTIFACTS_CLEANED':
        ordinal=ORDINALS[int(episode[4:])-2]
        for path in dict.fromkeys([post/'managed-S03E02/progress.json',post/f'managed-{episode}/progress.json']):
            record=json.loads(path.read_text())
            record.update({f'{ordinal}_episode_delivery_state':result['stage'],f'{ordinal}_episode_cloud_cleaned':True,
                           f'{ordinal}_episode_cleanup_report':str(status),'updated_at':time.time()})
            if (path.parent.name==f'managed-{episode}'
                    and (path.parent.name!='managed-S03E02' or record.get('active_episode',episode)==episode)):
                record.update(state=result['stage'],stage=result['stage'],next_step='Real matching lotuspc receipt and registered cloud cleanup complete; originals and sealed subtitles preserved; original serial queue continues.')
            atomic_json(path,record)
        path=root/'.kwjd/queued-master-storage.json';record=json.loads(path.read_text())
        record['episodes'][episode].update(state=result['stage'],current_master_present=False,cloud_generated_media_cleaned=True,updated_at=time.time())
        atomic_json(path,record)
    return result


def run(root,episode,once=False,poll=30):
    root=Path(root)
    with (root/f'post/reports/{episode}.receipt-cleanup.lock').open('a') as owner:
        fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while True:
            result=step(root,episode)
            if result['stage']=='DELIVERED_AND_GENERATED_ARTIFACTS_CLEANED':
                subprocess.run([sys.executable,str(Path(__file__).with_name('jigong_progress_tick.py')),
                                '--config',str(root/'.kwjd/progress-timer.json'),'--wake'],check=True)
                return result
            if once:return result
            time.sleep(max(30,poll))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--episode',required=True);p.add_argument('--once',action='store_true');p.add_argument('--poll',type=int,default=30);a=p.parse_args()
    if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',a.episode):p.error('Episode outside managed task')
    print(json.dumps(run(a.root,a.episode,a.once,a.poll)))
