"""Prove a shorter master preserves its coded video prefix and mixed PCM prefix.

Read-only verification, no media publication, approvals or receipt fabrication.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from enhance_stage import sha256,atomic_json
from frame_clock import verify


def compare_packets(original,candidate):
    fields=('pts','dts','duration','flags','data_hash')
    key=lambda row:tuple(str(row.get(k,'')) for k in fields)
    if not candidate or len(candidate)>=len(original):
        raise ValueError('Expected a strictly shorter nonempty coded prefix')
    if [key(x)for x in candidate]!=[key(x)for x in original[:len(candidate)]]:
        raise ValueError('Retained video payload/timestamps/flags differ')
    if any(not x.get('data_hash','').startswith('SHA256:')for x in original):
        raise ValueError('Actual compressed packet SHA256 evidence required')
    return original[len(candidate):]


def packets(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_packets','-show_data_hash','sha256','-show_entries',
        'packet=pts,dts,duration,flags,data_hash','-of','json',str(path)]))['packets']


def pcm(path,samples=None):
    cmd=['ffmpeg','-nostdin','-v','error','-xerror','-i',str(path),'-map','0:a:0']
    if samples is not None:cmd+=['-af','atrim=end_sample='+str(samples)]
    cmd+=['-c:a','pcm_s24le','-f','s24le','-']
    digest=hashlib.sha256();count=0
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as process:
        while block:=process.stdout.read(1024**2):digest.update(block);count+=len(block)
        if process.wait():raise RuntimeError('Mixed PCM decode failed')
    return digest.hexdigest(),count


def check(original,candidate,expected_source_sha256):
    original,candidate=Path(original),Path(candidate)
    if sha256(original)!=expected_source_sha256:raise ValueError('Original master SHA differs')
    clock=verify(candidate,'25/1')
    old,new=packets(original),packets(candidate);removed=compare_packets(old,new)
    def audio(path):
        return json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
            '-show_entries','stream=codec_name,sample_rate,channels,bits_per_sample','-of','json',str(path)]))['streams'][0]
    old_audio,new_audio=audio(original),audio(candidate)
    if old_audio!=new_audio or new_audio['codec_name']!='pcm_s24le':
        raise ValueError('Native mixed audio format differs')
    actual,count=pcm(candidate);stride=int(new_audio['channels'])*3
    if count%stride:raise ValueError('Incomplete24-bit PCM sample')
    samples=count//stride;expected,expected_bytes=pcm(original,samples)
    if (expected,expected_bytes)!=(actual,count):raise ValueError('Mixed PCM prefix differs')
    return dict(schema_version=1,source_sha256=expected_source_sha256,
        candidate_sha256=clock['master_sha256'],candidate_bytes=candidate.stat().st_size,
        packet_clock=clock,retained_video_packets=len(new),removed_packets=removed,
        video_payload_pts_dts_duration_flags_prefix_equal=True,
        audio_format=new_audio,retained_audio_samples=samples,retained_pcm_bytes=count,
        retained_pcm_sha256=actual,mixed_pcm_prefix_equal=True,
        scope='Read-only coded video prefix and decoded original-mix PCM prefix comparison; no network upload, media publication, quality approval or inference')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--original',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--source-sha256',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():raise FileExistsError('Existing proof retained')
    result=check(a.original,a.candidate,a.source_sha256);atomic_json(a.output,result)
    print(json.dumps(result))
