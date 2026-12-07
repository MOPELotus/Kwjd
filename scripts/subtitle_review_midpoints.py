"""Bounded focused source-pixel pages; never review, correct or seal text."""
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from kwjd import read_srt
from scripts.subtitle_review_scope import require_episode
from scripts.subtitle_review_storage import require_space
from scripts.subtitle_review_evidence import sha


def prepare(root,episode,start,count,output,font):
    from PIL import Image,ImageDraw,ImageFont
    root=Path(root).resolve();output=Path(output).absolute();require_episode(root,episode)
    review=root/'ocr/subtitle-review'
    if not output.resolve().is_relative_to(review.resolve()) or output.exists():raise ValueError('Use a new bounded review evidence directory')
    if type(start)!=int or start<0 or type(count)!=int or not 1<=count<=48:raise ValueError('Expected0-based start and1..48cues')
    require_space(output,.5);source=root/'input'/(episode+'.mp4');draft=root/'output/drafts'/(episode+'.zh.srt')
    receipt=json.loads(source.with_suffix('.mp4.transfer.json').read_text());source_sha=sha(source)
    if receipt.get('transfer_verified') is not True or receipt.get('sha256')!=source_sha:raise ValueError('Source receipt differs')
    cues=read_srt(draft);selected=list(enumerate(cues,1))[start:start+count]
    if not selected:raise ValueError('Empty batch')
    output.mkdir(parents=True);font=ImageFont.truetype(str(font),22);rows=[];pages=[]
    for base in range(0,len(selected),12):
        batch=selected[base:base+12];canvas=Image.new('RGB',(1280,len(batch)*160),'white');draw=ImageDraw.Draw(canvas)
        for i,(cue,(lo,hi,text)) in enumerate(batch):
            when=(lo+hi)/2000;picture=output/f'{cue:04d}.png';log=picture.with_suffix('.log')
            command=['ffmpeg','-nostdin','-v','info','-threads','2','-copyts','-seek_timestamp','1','-ss',str(when),'-i',str(source),'-frames:v','1','-vf','crop=1920:180:0:820,showinfo,scale=1280:120','-y',str(picture)]
            with log.open('w') as stream:subprocess.run(command,stderr=stream,stdout=subprocess.DEVNULL,check=True)
            canvas.paste(Image.open(picture),(0,i*160+36));draw.text((4,i*160+4),f'{cue} {when:.3f}s OCR: {text}',font=font,fill='black')
            rows.append(dict(original_cue_id=cue,start_ms=lo,end_ms=hi,draft_text=text,requested_seconds=when,image=str(picture),image_sha256=sha(picture),decode_log=str(log),decode_log_sha256=sha(log)))
        page=output/f'page-{base//12:02d}.jpg';canvas.save(page,quality=95);pages.append(dict(path=str(page),sha256=sha(page)))
    result=dict(episode=episode,source_sha256=source_sha,draft_sha256=sha(draft),scope='FOCUSED_SINGLE_MIDPOINT_SOURCE_PIXELS_NOT_REVIEW',rows=rows,pages=pages)
    (output/'evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--episode',required=True);p.add_argument('--start',type=int,required=True);p.add_argument('--count',type=int,default=48);p.add_argument('--output',type=Path,required=True);p.add_argument('--font',type=Path,required=True);a=p.parse_args();d=prepare(a.root,a.episode,a.start,a.count,a.output,a.font);print(json.dumps(dict(rows=len(d['rows']),pages=d['pages'])))
