"""Render user-approved static HUD derivatives without modifying canonical finals."""
import argparse
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import time

BG = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
CHAPTERS = ['一','二','三','四','五','六','七','八','九','十','十一','十二','十三']

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    temp.replace(path)

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],**BG))

def command(source, overlay, output, gate, progress, smoke=None):
    filters=f'[1:v]scale=1920:1080:flags=lanczos,format=rgba[ui];[0:v][ui]overlay=0:0:format=yuv420p10:enable=\'gte(t,{gate})\',format=p010le[v]'
    cmd=['ffmpeg','-hide_banner','-nostdin','-v','warning','-xerror','-threads','4',
         '-i',str(source),'-i',str(overlay),'-filter_complex_threads','2','-filter_complex',filters,
         '-map','[v]','-map','0:a:0','-map_metadata','0','-c:v','hevc_nvenc','-gpu','0',
         '-preset','p6','-tune','hq','-profile:v','main10','-rc','vbr','-cq','16','-b:v','0',
         '-maxrate','16M','-bufsize','32M','-pix_fmt','p010le','-colorspace','bt709',
         '-color_primaries','bt709','-color_trc','bt709','-color_range','tv',
         '-fps_mode','passthrough','-c:a','copy','-progress',str(progress),'-stats_period','5']
    if smoke is not None:cmd+=['-t',str(smoke)]
    return cmd+['-n',str(output)]

def audio_hash(path):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',str(path),'-map','0:a:0',
                                   '-c:a','copy','-f','hash','-hash','sha256','-'],text=True,**BG).strip()

def validate(source, output, area):
    a,b=probe(source),probe(output)
    av=next(s for s in a['streams'] if s['codec_type']=='video')
    bv=next(s for s in b['streams'] if s['codec_type']=='video')
    ba=next(s for s in b['streams'] if s['codec_type']=='audio')
    assert (bv['codec_name'],bv['profile'],bv['width'],bv['height'],bv['r_frame_rate'])==('hevc','Main 10',1920,1080,'60/1')
    assert ba['codec_name']=='flac' and int(ba['sample_rate'])>=48000 and int(ba['bits_per_raw_sample'])==24
    assert abs(float(a['format']['duration'])-float(b['format']['duration']))<.1
    # A complete strict decode catches broken output beyond the still samples.
    with (area/'decode.log').open('w',encoding='utf8') as log:
        subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-hwaccel','cuda','-i',str(output),
                        '-map','0:v:0','-map','0:a:0','-f','null','-'],stdout=log,stderr=log,check=True,**BG)
    ah,bh=audio_hash(source),audio_hash(output)
    assert ah==bh,'Copied FLAC payload changed'
    def packets(path):
        return json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
            '-count_packets','-show_entries','stream=nb_read_packets','-of','json',str(path)],**BG))['streams'][0]['nb_read_packets']
    count_a,count_b=packets(source),packets(output)
    assert count_a==count_b,'Frame packet count differs'
    duration=float(b['format']['duration'])
    for i,t in enumerate([1,26.5,27.5,duration/2,duration-1]):
        if t>=duration:continue
        subprocess.run(['ffmpeg','-v','error','-nostdin','-ss',str(t),'-i',str(output),
                        '-frames:v','1','-vf','scale=960:540','-n',str(area/f'sample-{i}.png')],check=True,**BG)
    return {'duration':duration,'video_packets':int(count_b),'complete_strict_decode_passed':True,
            'copied_flac_payload_equal':True,'audio_payload_hash':ah,'output_sha256':sha(output),
            'visual_review_scope':'Sample images saved for inspection; no whole-film visual approval claimed'}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True,type=Path);p.add_argument('--overlay',required=True,type=Path)
    p.add_argument('--smoke',action='store_true');args=p.parse_args()
    root=args.root.resolve();overlay=args.overlay.resolve(strict=True)
    area=root/'.kwjd/hud-final-1';area.mkdir(parents=True,exist_ok=True)
    destination=root/'final_1';destination.mkdir(exist_ok=True)
    assert destination.resolve().parent==root and not destination.is_symlink()
    jobs=[]
    intro=json.loads((root/'.kwjd/publishing/S03E02.final.json').read_text(encoding='utf8'))
    assert intro['intro_seconds']==27.0
    for n,label in enumerate(CHAPTERS,1):
        matches=list((root/'final').glob(f'第{label}回 *.mkv'));assert len(matches)==1,(n,matches)
        jobs.append((n,matches[0],27.0 if n==1 else 0))
    lock=(area/('smoke.lock' if args.smoke else 'batch.lock')).open('a+b')
    lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    frozen=area/'approved-hud.png'
    if frozen.exists():assert sha(frozen)==sha(overlay),'Frozen UI changed'
    else:shutil.copy2(overlay,frozen)
    ui_hash=sha(frozen)
    if args.smoke:
        out=area/'first-30s-smoke.mkv'
        with (area/'smoke.log').open('w',encoding='utf8') as log:
            subprocess.run(command(jobs[0][1],frozen,out,27,area/'smoke.progress',30),stdout=log,stderr=log,check=True,**BG)
        print(json.dumps(probe(out)['format'],ensure_ascii=False));return
    manifest={'state':'RUNNING','pid':os.getpid(),'started_at':time.time(),'overlay_sha256':ui_hash,
              'source_directory':str(root/'final'),'output_directory':str(destination),'total':13,'completed':[]}
    save(area/'status.json',manifest)
    try:
        for n,source,gate in jobs:
            ep_area=area/f'chapter-{n:02}';ep_area.mkdir(exist_ok=True)
            target=destination/source.name;receipt=ep_area/'verified.json'
            identity={'source_sha256':sha(source),'overlay_sha256':ui_hash,'intro_skip_seconds':gate}
            if target.exists():
                proof=json.loads(receipt.read_text(encoding='utf8')) if receipt.exists() else {}
                assert all(proof.get(k)==v for k,v in identity.items()) and proof.get('output_sha256')==sha(target),'Existing output is not verified for these inputs'
                manifest['completed'].append(n);save(area/'status.json',manifest);continue
            assert shutil.disk_usage(root).free>30*1024**3,'Need30GiB free before next chapter'
            partial=destination/(source.stem+'.rendering.mkv')
            assert not partial.exists(),'Interrupted output retained: investigate before retry'
            manifest.update(current_chapter=n,current_file=source.name,current_stage='ENCODING',
                            progress_file=str(ep_area/'ffmpeg.progress'),chapter_started_at=time.time())
            save(area/'status.json',manifest)
            cmd=command(source,frozen,partial,gate,ep_area/'ffmpeg.progress')
            save(ep_area/'command.json',{'args':cmd,**identity})
            with (ep_area/'encode.log').open('w',encoding='utf8') as log:
                subprocess.run(cmd,stdout=log,stderr=log,check=True,**BG)
            manifest['current_stage']='VALIDATING';save(area/'status.json',manifest)
            proof=validate(source,partial,ep_area)
            assert sha(source)==identity['source_sha256'],'Source changed during render'
            partial.replace(target)
            save(receipt,{**identity,**proof,'output':str(target),'verified_at':time.time()})
            manifest['completed'].append(n);save(area/'status.json',manifest)
        manifest.update(state='COMPLETE',current_stage='COMPLETE',finished_at=time.time())
    except Exception as error:
        manifest.update(state='FAILED',error=str(error),failed_at=time.time())
        save(area/'status.json',manifest)
        raise
    save(area/'status.json',manifest)

if __name__=='__main__':main()
