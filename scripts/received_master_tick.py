"""Read-only new-master event notification for one explicitly bound story.

No OCR, inference, review, approval or media worker is started here. Queue the
existing root only once per newly verified identity; never per review batch.
"""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import time
from enhance_stage import atomic_json,sha256
from production_scope import bound_project,validate_root
from jigong_progress_tick import quota


def tick(root,thread,notify=False):
    root=Path(root).resolve()
    bound=bound_project(root)
    if bound is None or bound[1]['project_id']!='kwjd-wutou-s03':
        raise ValueError('Explicit independent Wutou binding required')
    validate_root(root,bound[0])
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',thread):
        raise ValueError('Existing root thread UUID required')
    area=root/'.kwjd';status=area/'master-arrival-notifications.json'
    with (area/'master-arrival-notifications.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        data=json.loads(status.read_text()) if status.exists() else dict(sent={},thread=thread)
        if data['thread']!=thread:raise ValueError('Retain original root notification owner')
        events=[]
        for ep in bound[1]['managed_post_episodes']:
            path=root/'post/handoffs'/(ep+'.master-received.json')
            if not path.exists():continue
            d=json.loads(path.read_text());digest=d.get('sha256','')
            master=root/'post/incoming'/(ep+'.clean-master.mov')
            if (path.is_symlink() or not re.fullmatch('[a-f0-9]{64}',digest)
                    or d.get('episode')!=ep or d.get('transfer_verified') is not True
                    or d.get('remote_sampled_decode_verified') is not True or d.get('master_frame_rate')!='25/1'
                    or master.is_symlink() or not master.is_file() or master.stat().st_size!=d.get('bytes')):
                raise ValueError('Actual complete native25 receipt required: '+ep)
            key=ep+':'+digest
            if key in data['sent']:continue
            if sha256(master)!=digest:raise ValueError('Received master SHA changed: '+ep)
            events.append(dict(episode=ep,sha256=digest,key=key))
        data.update(checked_at=time.time(),pending=events,state='NEW_MASTER_REQUIRES_ROOT_REVIEW' if events else 'WAIT_NEW_MASTER')
        if events and notify:
            try:remaining=quota()
            except Exception as error:
                data.update(state='WAIT_REAL_QUOTA_READ',quota_error=str(error));atomic_json(status,data);return data
            data['real_quota_remaining_percent']=remaining
            if remaining<5:
                data['state']='WAIT_QUOTA_AT_LEAST_5';atomic_json(status,data);return data
            message=('【无头案实际母版到货事件】'+','.join(x['episode'] for x in events)
                +'已新鲜核验接收SHA。读取'+str(root/'post/handoffs')+'与.kwjd/wutou-post-task.json。'
                '只接续当前根会话，先实际源/母版时钟核验、物理T10样式预览、ASS与当前母版批准，再原固定双卡链准入和实际容量门禁；'
                'E20后串行E21。不重跑已完成OCR、不新增审校代理或重复Worker、不动济公传。'
                '从真实阶段继续连续处理，不按审图批次自发续接。真实额度低于5%保存暂停模型，未知额度排查不编造，不兑卡不用点数。')
            result=subprocess.run([str(Path.home()/'.local/bin/codex'),'queue','--thread',thread,
                '--message',message,'--resume'],capture_output=True,text=True,timeout=45,check=True)
            for event in events:data['sent'][event['key']]=dict(at=time.time(),stdout=result.stdout,stderr=result.stderr)
            data.update(state='EXISTING_ROOT_NOTIFIED',pending=[])
        if all(any(key.startswith(ep+':') for key in data['sent']) for ep in bound[1]['managed_post_episodes']):
            data['state']='ALL_ARRIVALS_NOTIFIED'
            atomic_json(area/'master-arrival-watch.complete.json',dict(at=time.time(),thread=thread))
        atomic_json(status,data);return data


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    p.add_argument('--thread',required=True);p.add_argument('--notify',action='store_true')
    a=p.parse_args();print(json.dumps(tick(a.root,a.thread,a.notify),ensure_ascii=False))
