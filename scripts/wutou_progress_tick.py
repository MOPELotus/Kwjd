"""Pure-tool isolated Wutou progress and actionable original-root notifications.

Never starts media work, changes job states, approves quality or creates receipts.
Normal GPU/cooling waits remain with the sole existing Worker.
"""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from enhance_stage import atomic_json
from production_scope import bound_project,validate_root
from jigong_progress_tick import quota
from jigong_monitor_snapshot import segment_stats


def read(path):
    path=Path(path)
    return json.loads(path.read_text()) if path.is_file() else {}


def observe(root,episodes):
    post=root/'post';task=read(root/'.kwjd/wutou-post-task.json');events=[];rows={}
    for ep in episodes:
        job=read(post/'jobs'/(ep+'.json'));report=read(post/'reports'/(ep+'.json'))
        quality=read(post/'reports'/(ep+'.quality.json'));manifest=read(post/'handoffs'/(ep+'.cloud-final.json'))
        receipt=read(post/'receipts'/(ep+'.json'))
        rows[ep]=dict(job=job,frames=segment_stats(post,ep,job),final_report=report,
            quality_record_present=bool(quality),publication=manifest,windows_receipt_present=bool(receipt))
        if job.get('state')=='FAILED':
            events.append(dict(kind='FAILED_REQUIRES_ROOT_REPAIR',episode=ep,identity={k:job.get(k)for k in ['master_sha256','state','detail']}))
        if job.get('state')=='READY' and report.get('sha256'):
            if (manifest.get('server_quality_checked') is not True or manifest.get('sha256')!=report['sha256']):
                events.append(dict(kind='FINAL_READY_REQUIRES_ACTUAL_QC_AND_PUBLICATION',episode=ep,identity=report['sha256']))
            elif receipt and not read(root/'.kwjd/cleanup'/(ep+'.linux.json')):
                # Receiver retries may refresh timestamps without changing the
                # delivered identity. Wake the model only for material changes.
                identity={key:receipt.get(key) for key in (
                    'master_sha256','sha256','bytes','received','technical_checked',
                    'quality_checked','quality_evidence_sha256','local_path')}
                events.append(dict(kind='WINDOWS_RECEIPT_REQUIRES_ACTUAL_VERIFICATION',episode=ep,identity=identity))
    repair_path=Path(task['e21_repair_status']) if task.get('e21_repair_status') else None
    if (repair_path and repair_path.is_absolute()
            and repair_path.resolve().is_relative_to((post/'reports').resolve())):
        repair=read(repair_path)
        state=repair.get('state')
        if state=='NEEDS_ROOT_REPAIR':
            events.append(dict(kind='BOUNDED_REPAIR_NEEDS_ROOT_ATTENTION',episode='S03E21',
                identity={k:repair.get(k) for k in ('state','error','at')}))
        elif (state=='CANDIDATE_TECHNICALLY_VERIFIED_REQUIRES_ACTUAL_ROOT_VISUAL_QC'
                and re.fullmatch('[a-f0-9]{64}',repair.get('sha256')or'')
                and rows.get('S03E21',{}).get('publication',{}).get('sha256')!=repair['sha256']):
            events.append(dict(kind='REPAIRED_CANDIDATE_REQUIRES_ACTUAL_QC_AND_PUBLICATION',
                episode='S03E21',identity=repair['sha256']))
    trial=Path(task['fullchain_trial']) if task.get('fullchain_trial') else None
    if trial and trial.is_absolute() and trial.resolve().is_relative_to(post/'reports'):
        result=read(trial/'result.json')
        if (result.get('technical_checked') is True and task.get('fullchain_visual_review_complete') is not True
                and not read(post/'backend/native-enabled.json')
                and not rows[episodes[0]]['job']):
            events.append(dict(kind='FULLCHAIN_SAMPLE_REQUIRES_ACTUAL_VISUAL_REVIEW',episode=episodes[0],identity=result.get('sha256')))
    if (task.get('driver_rebuild_complete') is not True
            and read(post/'reports/fixed-trt-rebuild.json').get('state')=='FIXED_TRT_REBUILT_AND_NUMERICALLY_BENCHMARKED'):
        events.append(dict(kind='CURRENT_DRIVER_REBUILD_REQUIRES_FULLCHAIN',episode=episodes[0],identity=read(post/'reports/fixed-trt-rebuild.json').get('engine_sha256')))
    for previous,following in zip(episodes,episodes[1:]):
        pub=rows[previous]['publication']
        if (pub.get('server_quality_checked') is True and re.fullmatch('[a-f0-9]{64}',pub.get('sha256')or'')
                and pub.get('sha256')==rows[previous]['final_report'].get('sha256')
                and not rows[following]['job'] and (root/'output/ass'/(following+'.ass.ready.json')).is_file()
                and read(post/'handoffs'/(following+'.master-received.json')).get('transfer_verified') is True):
            events.append(dict(kind='FOLLOWING_EPISODE_REQUIRES_SERIAL_SUBMISSION',episode=following,identity=pub['sha256']))
    active=next((ep for ep in episodes if rows[ep]['job'].get('state') in ['ENHANCING','PROCESSING','WAIT_GPU','WAIT_DISK']),None)
    return dict(checked_at=time.time(),project_id='kwjd-wutou-s03',active_episode=active,
        task_state=task.get('state'),episodes=rows,events=events,model_reviews_performed=False)


def tick(root,thread,notify=False):
    root=Path(root).resolve();bound=bound_project(root)
    if bound is None or bound[1]['project_id']!='kwjd-wutou-s03':raise ValueError('Independent Wutou root required')
    validate_root(root,bound[0])
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',thread):raise ValueError('Existing root thread UUID required')
    area=root/'post/managed-S03E20';area.mkdir(exist_ok=True)
    with (area/'timer.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        status=area/'timer-status.json';prior=read(status)
        if prior.get('thread',thread)!=thread:raise ValueError('Retain original root timer owner')
        snapshot=observe(root,bound[1]['managed_post_episodes']);sent=prior.get('sent_events',{})
        pending=[]
        for event in snapshot['events']:
            key=hashlib.sha256(json.dumps(event,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if key not in sent:pending.append((key,event))
        snapshot.update(thread=thread,sent_events=sent,new_action_count=len(pending))
        if pending and notify:
            try:remaining=quota()
            except Exception as error:
                snapshot.update(model_state='WAIT_REAL_QUOTA_READ',quota_error=str(error));atomic_json(status,snapshot);return snapshot
            snapshot['real_quota_remaining_percent']=remaining
            if remaining<5:
                snapshot['model_state']='PAUSE_MODEL_BELOW_5';atomic_json(status,snapshot);return snapshot
            text='；'.join(e['episode']+':'+e['kind'] for _,e in pending)
            message=('【无头案实际阶段巡检】'+text+'。读取'+str(status)+'及.kwjd/wutou-post-task.json。'
                '继续当前原根，逐阶段核验真实SHA/时钟/样式/物理双卡短测；E20实际QC发布后串行E21。'
                '不得伪造实际画面/声音QC或lotuspc收据，不重复Worker，不重跑OCR/字幕审校，不新增原生代理/外部API，不动济公传。'
                '真实额度低于5%保存暂停模型，后台实际媒体继续；查询失败排查不编造，不兑卡不用点数。')
            result=subprocess.run([str(Path.home()/'.local/bin/codex'),'queue','--thread',thread,'--message',message,'--resume'],capture_output=True,text=True,check=True,timeout=45)
            for key,event in pending:sent[key]=dict(at=time.time(),event=event,stdout=result.stdout,stderr=result.stderr)
            snapshot['model_state']='ACTION_QUEUED_TO_ORIGINAL_ROOT'
        elif not pending:snapshot['model_state']='NO_NEW_MODEL_ACTION'
        atomic_json(status,snapshot);return snapshot


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    p.add_argument('--thread',required=True);p.add_argument('--notify',action='store_true');a=p.parse_args()
    print(json.dumps(tick(a.root,a.thread,a.notify),ensure_ascii=False))
