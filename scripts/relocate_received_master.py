"""Move an inactive received master between declared project filesystems.

Copies and freshly verifies bytes, every native packet and sampled AV before
publishing the new location. Optional source release never touches Windows.
"""
import argparse,fcntl,json,os,re,shutil,subprocess,time
from contextlib import contextmanager
from pathlib import Path
from enhance_stage import atomic_json,sha256
from frame_clock import verify
from receive_master_handoff import incoming_budget
from jigong_master_restart import enforce

def allowed_root(root,destination,episode):
    root,destination=Path(root).resolve(),Path(destination).absolute()
    storage=json.loads((root/'.kwjd/storage.json').read_text())
    base=Path(storage['areas']['cache']).resolve().parent
    return (destination.resolve()==root or
            destination.parent.resolve()==base and destination.name==episode+'-receive' and not destination.is_symlink())

def require_inactive(job):
    if job is not None and job.get('state')!='SUPERSEDED_WAIT_NATIVE25_MASTER':
        raise ValueError('Only a queued master with no current production job may relocate')

def relocated_paths(destination,episode):
    destination=Path(destination)
    return dict(remote_root_for_existing_uploader=str(destination),
                staged_canonical_master=str(destination/'post/incoming'/(episode+'.clean-master.mov')),
                staged_real_handoff=str(destination/'post/handoffs'/(episode+'.master-received.json')))

@contextmanager
def relocation_lease(root):
    root=Path(root)
    with (root/'.kwjd/master-relocation.lock').open('a') as lease, (root/'post/.fixed-submit.lock').open('a') as submit:
        fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fcntl.flock(submit,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def relocate(root,episode,destination,release_source=False):
    root,destination=Path(root).resolve(),Path(destination).absolute();post=root/'post'
    if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',episode) or not allowed_root(root,destination,episode):
        raise ValueError('Destination is outside declared project storage roots')
    with relocation_lease(root):
        registry_path=root/'.kwjd/queued-master-storage.json';registry=json.loads(registry_path.read_text());entry=registry['episodes'][episode]
        job=post/'jobs'/(episode+'.json');require_inactive(json.loads(job.read_text()) if job.exists() else None)
        source=Path(entry['staged_canonical_master']);old_receipt=Path(entry['staged_real_handoff']);origin=json.loads(old_receipt.read_text())
        digest,size=entry['expected_master_sha256'],entry['expected_master_bytes']
        enforce(episode,digest,'25/1')
        if (not entry.get('master_handoff_verified') or source.is_symlink() or not source.is_file()
                or old_receipt.is_symlink() or source.stat().st_size!=size
                or origin.get('episode')!=episode or origin.get('sha256')!=digest or origin.get('bytes')!=size
                or origin.get('transfer_verified') is not True or origin.get('master_frame_rate')!='25/1'):
            raise ValueError('Source lacks actual matching native25 arrival identity')
        target=destination/'post/incoming'/source.name
        if source.resolve()==target.resolve():raise ValueError('Source already occupies destination; retain it')
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.is_symlink():raise ValueError('Per-file master links are forbidden')
        before=source.stat();signature=(before.st_ino,before.st_size,before.st_mtime_ns)
        if sha256(source)!=digest:raise ValueError('Actual source bytes changed')
        area=post/'reports'/(episode+'-storage-relocation-v1');area.mkdir(exist_ok=True)
        journal=area/(sha256(old_receipt)+'.json')
        if not journal.exists():journal.write_bytes(old_receipt.read_bytes())
        progress=area/'status.json';temporary=target.with_suffix('.mov.relocating')
        same_filesystem_release=(release_source and source.stat().st_dev==target.parent.stat().st_dev
                                 and source.stat().st_nlink==1)
        if not target.exists() and same_filesystem_release:
            if temporary.exists():raise FileExistsError('Owned incomplete relocation retained; inspect before retry')
            # Both public roots are on one physical filesystem. Validate the
            # original candidate completely before publishing a new hard link;
            # retain the source name until receipt and target SHA are durable.
            if shutil.disk_usage(target.parent).free<5*2**30+1024**2:
                raise RuntimeError('Same-filesystem relocation must preserve5GiB reserve')
            candidate=source
        elif not target.exists():
            if temporary.exists():raise FileExistsError('Owned incomplete relocation retained; inspect before retry')
            incoming_budget(target.parent,size)
            with source.open('rb') as inp,temporary.open('xb') as out:
                copied=0
                while True:
                    chunk=inp.read(16*2**20)
                    if not chunk:break
                    if shutil.disk_usage(target.parent).free<len(chunk)+5*2**30:
                        raise RuntimeError('Copy paused before consuming5GiB reserve; source preserved')
                    out.write(chunk);copied+=len(chunk)
                    atomic_json(progress,dict(state='COPYING',episode=episode,copied_bytes=copied,total_bytes=size,source=str(source),target=str(target),at=time.time()))
                out.flush();os.fsync(out.fileno())
            candidate=temporary
        else:candidate=target
        clock=verify(candidate,25)
        if clock['master_sha256']!=digest or clock['input_packets']!=entry['expected_native_frames']:
            raise ValueError('Relocated bytes or packet clock differs')
        info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(candidate)]))
        video=next(x for x in info['streams'] if x['codec_type']=='video');audio=next(x for x in info['streams'] if x['codec_type']=='audio')
        if (video['codec_name']!='hevc' or video.get('profile')!='Main 10' or video['pix_fmt']!='yuv420p10le'
                or (video['width'],video['height'])!=(1920,1080) or audio['codec_name']!='pcm_s24le'
                or int(audio['sample_rate'])!=48000 or audio['channels']!=2
                or abs(float(info['format']['duration'])-entry['expected_duration_seconds'])>.08):
            raise ValueError('Relocated media contract differs')
        seeks=[0,entry['expected_duration_seconds']/2,entry['expected_duration_seconds']-4]
        for when in seeks:
            subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2','-ss',str(when),'-i',str(candidate),'-t','3','-map','0:v:0','-map','0:a:0','-f','null','-'],check=True)
        after=source.stat()
        if signature!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Source changed during relocation')
        if candidate!=target:
            os.link(candidate,target)
            if candidate!=source:candidate.unlink()
        receipt=destination/'post/handoffs'/(episode+'.master-received.json');receipt.parent.mkdir(parents=True,exist_ok=True)
        if receipt.exists():
            saved=area/('prior-destination-receipt-'+sha256(receipt)+'.json')
            if not saved.exists():saved.write_bytes(receipt.read_bytes())
        fresh={**origin,'path':str(target),'sha256':digest,'bytes':size,'received_at':time.time(),
               'transfer_verified':True,'remote_sampled_decode_verified':True,'relocated_from':str(source),
               'state':'MASTER_RELOCATED_SHA_CLOCK_AND_SAMPLED_AV_VERIFIED'}
        atomic_json(receipt,fresh)
        proof=dict(schema_version=1,episode=episode,at=time.time(),master_sha256=digest,master_bytes=size,source=str(source),destination=str(target),original_receipt_archive=str(journal),destination_receipt=str(receipt),destination_receipt_sha256=sha256(receipt),fresh_packet_clock=clock,sampled_av_decode_seconds=seeks,sampled_av_decode_passed=True,whole_video_decode_claimed=False,production_admitted=False,source_released=False,windows_cache_touched=False,transfer_method=('verified_same_filesystem_link' if source.samefile(target) else 'verified_copy'))
        proof_path=area/('verified-'+digest+'.json');atomic_json(proof_path,proof)
        if release_source:
            if sha256(target)!=digest or source.is_symlink():raise ValueError('Destination changed; retain source')
            source.unlink();proof.update(source_released=True,source_release_at=time.time());atomic_json(proof_path,proof)
        registry=json.loads(registry_path.read_text());current=registry['episodes'][episode]
        if current['expected_master_sha256']!=digest:raise ValueError('Queue identity changed; retain new copy and inspect')
        changes=dict(relocated_paths(destination,episode),relocated_from_root=str(source.parent.parent.parent),master_location_root=str(destination),production_canonical_master_present=destination.resolve()==root,master_handoff_verified=True,master_handoff_verification=str(proof_path),master_handoff_verification_sha256=sha256(proof_path),current_master_present=True,storage_relocation_verified=True,updated_at=time.time())
        current.update(changes);atomic_json(registry_path,registry)
        managed=post/('managed-'+episode)/'progress.json';d=json.loads(managed.read_text());d.update(changes);atomic_json(managed,d)
        if destination.resolve()!=root:
            link=destination/'repo'
            if not link.exists():link.symlink_to(root/'repo',target_is_directory=True)
        atomic_json(progress,dict(state='COMPLETE_EXACT_MASTER_RELOCATED',**proof));return proof

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--episode',required=True);p.add_argument('--destination-root',type=Path,required=True);p.add_argument('--release-source',action='store_true');a=p.parse_args()
    print(json.dumps(relocate(a.root,a.episode,a.destination_root,a.release_source)))
if __name__=='__main__':main()
