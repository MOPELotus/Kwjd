#!/usr/bin/env python3
"""Prepare pinned native face mode; activation needs real bounded acceptance.

Does not download models, change environments, launch GPU work or start jobs.
"""
from storage_policy import minimum_free_gib
import argparse
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shlex

from enhance_stage import atomic_json,sha256
from face_frame_processor import WEIGHTS
from cuda_trt import validate_assets

SOURCES=['enhance_backend.py','enhance_stage.py','segmented_backend.py','concat_clock.py','concat_transfer.py',
    'linux_stage_handoff.py','cuda_trt.py','cuda_rife.py','frame_clock.py','native_face_pipeline.py','native_face_recipe.py',
    'native_frame_queue.py','native_resource_gate.py',
    'native_face_job.py','benchmark_native_face.py','face_frame_processor.py','fixed_workflow.py',
    'render_face_samples.py','server_worker.py','production_scope.py','subtitle_timing.py','font_preflight.py','prepare_native_face_backend.py','storage_policy.py','stage_storage.py','jigong_master_restart.py']


# Scheduling is independent of the frozen picture/audio recipe. Keep explicit
# serial profiles for controlled comparisons and rollback; two-frame overlap is
# a comparison profile, not the production queue capacity. Retained-state heat
# waiting remains experimental after repeated warm micro-resume stalls; the
# formal candidate combines queue1 with the existing abort/retry policy.
PRODUCTION_SCHEDULING_PROFILE = 'overlap1-legacy'
SCHEDULING_PROFILES = {
    'serial': (False, False, 1),
    'serial-gate': (False, True, 1),
    'overlap1-legacy': (True, False, 1),
    'overlap1-gate': (True, True, 1),
    'overlap2-gate': (True, True, 2),
}


def scheduling_profile(name=PRODUCTION_SCHEDULING_PROFILE):
    """Return a fresh scheduling policy; hashes remain benchmark-only opt-in."""
    try:
        prefetch, resource_wait, frames = SCHEDULING_PROFILES[name]
    except KeyError as error:
        raise ValueError('Unknown native scheduling profile: '+str(name)) from error
    return dict(pipeline_prefetch=prefetch, pipeline_prefetch_frames=frames,
                resource_wait_in_process=resource_wait,
                resource_wait_poll_seconds=1.5, resource_wait_timeout_seconds=120.,
                benchmark_native_frame_sha256=False)


def onnx_base(post, input_fps, season):
    """Independent inactive FP32 CUDA candidate; no inherited TRT evidence."""
    from frame_clock import input_rate
    from cuda_rife import MODEL_SHA256
    import re
    rate=int(input_rate(input_fps))
    if not re.fullmatch(r'S0[1-4]',season):raise ValueError('Explicit admitted season required')
    model=post/'tools/rife-onnx/rife_v4.6.onnx'
    if sha256(model)!=MODEL_SHA256:raise ValueError('Official ONNX model SHA differs')
    return dict(rife_backend='cuda_onnx',rife_onnx=str(model),rife_precision='float32',
        gpu=1,gpu_name='Tesla T10',encoder_gpu=1,input_frame_rate=rate,
        admitted_seasons=[season],nvidia_icd='/usr/share/vulkan/icd.d/nvidia_icd.json'),[str(model)]


def template(post, *, rife_backend='cuda_trt', input_fps=25, season='S01'):
    post=Path(post).absolute()
    if rife_backend=='cuda_onnx':
        base,paths=onnx_base(post,input_fps,season)
    elif rife_backend=='cuda_trt':
        from frame_clock import input_rate
        import re
        rate=int(input_rate(input_fps))
        if not re.fullmatch(r'S0[1-4]',season):raise ValueError('Explicit admitted season required')
        base=json.loads((post/'backend/runtime.trt.json').read_text())
        _,_,provenance=validate_assets(base)
        base.update(input_frame_rate=rate,admitted_seasons=[season])
        paths=[base[k] for k in ['rife_trt_engine','rife_trt_model','rife_trt_provenance','rife_onnx']]
        paths+=list(base.get('file_sha256',{}))
        paths += [provenance[key] for key in ['source_model','conversion_recipe','build_recipe','benchmark_report','conversion_report']]
    else:raise ValueError('Unknown explicit native RIFE candidate')
    weights=post/'tools/face-candidates/weights'
    for name,expected in WEIGHTS.items():
        if sha256(weights/name)!=expected:raise ValueError('Changed official face weight '+name)
        paths.append(str(weights/name))
    paths += [str(Path(__file__).with_name(name).resolve()) for name in SOURCES]
    paths.append(str(Path(__file__).parent.parent/'kwjd.py'))
    paths.append(str(Path(__file__).parent.parent/'config/workflows/native-face-v1.json'))
    paths.append(str(Path(__file__).parent.parent/'config/workflows/native-face-v1.requirements.txt'))
    packages=['torch','torchvision','basicsr','facexlib','gfpgan','numpy','opencv-python-headless']
    rebuilt_trt=rife_backend=='cuda_trt' and provenance.get('schema')==2
    if rebuilt_trt:packages+=['tensorrt-cu12','tensorrt-cu12-bindings','tensorrt-cu12-libs','onnx']
    if rife_backend=='cuda_onnx':
        packages+=['onnxruntime-gpu','Pillow']
        # GFPGAN's dependencies may install a second OpenCV distribution over
        # headless files. Bind both actual manifests and the resulting binaries.
        try:importlib.metadata.version('opencv-python')
        except importlib.metadata.PackageNotFoundError:pass
        else:packages.append('opencv-python')
    versions={p:importlib.metadata.version(p) for p in packages}
    if rife_backend=='cuda_onnx' or rebuilt_trt:
        # Pin installed package manifests and actual compiled modules, including
        # CUDA/ORT kernels, rather than borrowing removed TRT runtime hashes.
        for package in packages:
            distribution=importlib.metadata.distribution(package)
            paths += [str(distribution.locate_file(p)) for p in distribution.files
                      if str(p).endswith(('.so','/RECORD')) or '.so.' in str(p)]
    for package in ['basicsr','facexlib','gfpgan']:
        location=Path(next(iter(importlib.util.find_spec(package).submodule_search_locations)))
        paths += [str(p) for p in location.rglob('*.py')]
    cfg={key:value for key,value in base.items() if not key.startswith('srvgg_')}
    cfg.update(restoration_backend='cuda_gfpgan_fused',restore=True,face_weights=str(weights),
        face_versions=versions,restore_gpu=0,restore_gpu_name='NVIDIA RTX A4000',
        restore_memory_gib=2.5,restore_free_reserve_gib=3.0,light_filter='clarity',max_video_mbps=16,
        segment_source_frames=250,
        scratch=str(post/'cache/scratch'),minimum_free_gib=minimum_free_gib(),
        file_sha256={p:sha256(p) for p in sorted(set(paths))})
    cfg.update(scheduling_profile())
    cfg.pop('native_recipe',None);cfg.pop('native_recipe_sha256',None)
    return cfg


def prepare(post,recipe=None,validation=None,activate=False,*,rife_backend='cuda_trt',input_fps=25,season='S01'):
    if activate and rife_backend!='cuda_trt':
        raise ValueError('Fixed production workflow requires TensorRT; alternative runtimes are comparison-only, not cleanup recovery')
    if season=='S03':
        from jigong_master_restart import enforce
        enforce('S03E02','0'*64,str(input_fps)+'/1')
    post=Path(post).absolute();(post/'backend').mkdir(parents=True,exist_ok=True)
    cfg=template(post,rife_backend=rife_backend,input_fps=input_fps,season=season)
    output=post/'backend/runtime.native-template.json'
    if output.exists() and json.loads(output.read_text())!=cfg:
        archive=post/'backend/native-template-history';archive.mkdir(exist_ok=True)
        saved=archive/(sha256(output)+'.json')
        if not saved.exists():saved.write_bytes(output.read_bytes())
    atomic_json(output,cfg)
    source=Path(__file__).with_name('segmented_backend.py').resolve()
    launcher=('#!/bin/sh\nset -eu\nexec '+shlex.quote(str(post/'face-venv/bin/python'))+' '+
        shlex.quote(str(source))+' "$@" --config '+shlex.quote(str(post/'backend/runtime.native-active.json'))+'\n')
    candidate=post/'backend/enhance.native.sh'
    if candidate.exists() and candidate.read_text()!=launcher:raise ValueError('Existing native launcher differs')
    if not candidate.exists():candidate.write_text(launcher);candidate.chmod(0o700)
    result=dict(template=str(output),template_sha256=sha256(output),launcher=str(candidate),activated=False)
    if recipe:
        from native_face_recipe import validate_recipe
        data=validate_recipe(recipe,sha256(recipe))
        cfg.update(native_recipe=str(Path(recipe).absolute()),native_recipe_sha256=sha256(recipe))
        if data['scope']=='bounded_test':cfg['native_test_only']=True
        active=post/'backend/runtime.native-active.json';atomic_json(active,cfg)
        result['candidate_config']=str(active)
    if activate:
        # New defaults apply only to fresh jobs. Do not strand an in-flight
        # legacy checkpoint by replacing its validated launcher/fingerprint.
        for job_path in (post/'jobs').glob('S0*E*.json'):
            job=json.loads(job_path.read_text(encoding='utf-8-sig'))
            if job.get('state')=='READY':continue
            episode=job_path.stem
            for saved in [post/'cache'/episode/(episode+'.source.ready.json'),
                    post/'cache'/episode/(episode+'.enhanced.mkv.ready.json')]:
                if saved.exists():
                    old=json.loads(saved.read_text());old=old.get('enhanced_checkpoint',old)
                    if old.get('output_kind')!='ass_styled_video':
                        raise ValueError('Unfinished legacy job must retain its backend before native activation: '+episode)
        if not validation:raise ValueError('Actual technical and visual acceptance report required')
        proof=json.loads(Path(validation).read_text())
        expected={name:sha256(Path(__file__).with_name(name)) for name in SOURCES}
        if (proof.get('technical_checked') is not True or proof.get('visual_checked') is not True
                or proof.get('pipeline')!='native_light_gfpgan_rife_ass_one_encode'
                or proof.get('code_sha256')!=expected):
            raise ValueError('Actual native pipeline proof is missing/stale')
        main=post/'backend/enhance.sh';archive=post/'backend/native-activation-history';archive.mkdir(exist_ok=True)
        if main.exists():
            saved=archive/(sha256(main)+'.sh')
            if not saved.exists():saved.write_bytes(main.read_bytes());saved.chmod(0o700)
        temporary=post/'backend/enhance.native.activate.tmp';temporary.write_text(launcher);temporary.chmod(0o700)
        os.replace(temporary,main)
        atomic_json(post/'backend/native-enabled.json',dict(enabled=True,template_sha256=sha256(output),
            validation_report=str(Path(validation).absolute()),validation_report_sha256=sha256(validation),
            launcher_sha256=sha256(main),pipeline=proof['pipeline']))
        result['activated']=True
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--post',type=Path,default=Path.home()/'qingqingwu/post')
    parser.add_argument('--recipe',type=Path)
    parser.add_argument('--validation',type=Path)
    parser.add_argument('--activate',action='store_true')
    parser.add_argument('--rife-backend',choices=['cuda_trt','cuda_onnx'],default='cuda_trt')
    parser.add_argument('--input-fps',type=int,choices=[25,30],default=25)
    parser.add_argument('--season',default='S01')
    args=parser.parse_args();print(json.dumps(prepare(args.post,args.recipe,args.validation,args.activate,
        rife_backend=args.rife_backend,input_fps=args.input_fps,season=args.season)))
