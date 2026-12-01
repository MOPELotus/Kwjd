"""Read-only final QC evidence capture. Actual human/model viewing remains mandatory."""
import pathlib,json,subprocess,hashlib,re,sys,time
from PIL import Image,ImageDraw,ImageFont
import argparse
p=argparse.ArgumentParser(description='Capture bounded original/master/final evidence; never approve quality')
p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--episode',required=True)
a=p.parse_args();r=a.root.resolve();ep=a.episode
if not re.fullmatch(r'S03E(?:0[2-9]|1[0-4])',ep):raise ValueError('Episode outside managed task')
area=r/'post/reports'/f'{ep}-native25-final-qc-v1';area.mkdir(exist_ok=False)
report=json.loads((r/'post/reports'/f'{ep}.json').read_text());final=pathlib.Path(report['final_path']);master=r/'post/incoming'/f'{ep}.clean-master.mov';source=r/'input'/f'{ep}.mp4'
offset=report['subtitle_timing']['offset_ms']/1000
def sha(p):return hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
assert sha(final)==report['sha256'];assert sha(master)==report['master_sha256']
def seconds(value):
 h,m,s,ms=map(int,re.split('[:,]',value));return h*3600+m*60+s+ms/1000
cues=[]
for block in (r/'output'/f'{ep}.zh.srt').read_text(encoding='utf-8-sig').strip().split('\n\n'):
 lines=block.splitlines()
 if len(lines)>2 and ' --> ' in lines[1]:
  a,b=lines[1].split(' --> ');cues.append((seconds(a),seconds(b),' '.join(lines[2:])))
times=[t for t in [8.0,60.0,600.0,900.0,1200.0,1800.0,2100.0,2400.0,3000.0,3500.0] if t<report['master_duration']-1]
for a,b,text in sorted(cues,key=lambda c:len(c[2]),reverse=True)[:1]:times.append(round((a+b)/2+offset,6))
for a,b,text in cues:
 if '逮' in text:
  times.append(round((a+b)/2+offset,6));break
times=sorted(set(times));font=ImageFont.truetype(str(r/'post/styles/fonts/MiSans-Subtitle-Demibold.ttf'),22);entries=[]
for index,t in enumerate(times):
 paths=[];stamps=[]
 for name,media,when in [('source',source,t-offset),('master',master,t),('final',final,t)]:
  p=area/f'{index:02d}-{name}.png';log=p.with_suffix('.decode.log')
  if p.exists():raise FileExistsError('Existing review image retained')
  command=['ffmpeg','-nostdin','-v','info','-copyts','-seek_timestamp','1','-ss',str(when),'-i',str(media),'-map','0:v:0','-frames:v','1','-vf','showinfo','-threads','2','-y',str(p)]
  with log.open('w') as output:subprocess.run(command,stderr=output,stdout=subprocess.DEVNULL,check=True)
  paths.append(p);stamps.append({'media':name,'requested_seconds':when,'image':str(p),'sha256':sha(p),'decode_log':str(log),'decode_log_sha256':sha(log),'command':command})
 expected=next((text for a,b,text in cues if a<=t-offset<b),'[no subtitle at this time]')
 canvas=Image.new('RGB',(1920,760),'#eeeeee');draw=ImageDraw.Draw(canvas)
 for column,(name,p) in enumerate(zip(['SOURCE ORIGINAL','RECEIVED MASTER','FINAL ENCODE'],paths)):
  draw.text((column*640+8,4),f'{name}   master t={t:.6f}',font=font,fill='black')
  with Image.open(p) as img:
   canvas.paste(img.resize((640,360)),(column*640,36))
   canvas.paste(img.crop((560,80,1360,680)).resize((640,300)),(column*640,410))
 draw.text((10,722),'REFERENCE SRT: '+expected,font=font,fill='black')
 page=area/f'{index:02d}-comparison.jpg';canvas.save(page,quality=95)
 entries.append({'master_seconds':t,'expected_srt_text':expected,'comparison':str(page),'comparison_sha256':sha(page),'actual_images':stamps})
 (area/'capture-progress.json').write_text(json.dumps({'completed':index+1,'total':len(times)},indent=2)+'\n')
proof={'episode':ep,'final_sha256':report['sha256'],'master_sha256':report['master_sha256'],'scope':'Actual decoded original/master/final stills, central face crops and reference subtitle text outside image pixels; not whole-film visual approval','samples':entries}
(area/'capture-index.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2)+'\n')
audio={}
for name,media in [('master',master),('final',final)]:
 command=['ffmpeg','-nostdin','-v','error','-i',str(media),'-map','0:a:0','-vn','-c:a','pcm_s32le','-f','hash','-hash','sha256','-']
 audio[name]={'command':command,'pcm_sha256':subprocess.check_output(command,text=True).strip().split('=')[-1]}
assert audio['master']['pcm_sha256']==audio['final']['pcm_sha256']==report['decoded_pcm_sha256']
(area/'audio-identity.json').write_text(json.dumps({'verified':True,'auditory_audition_performed':False,'scope':'Independent complete decoded original-mix PCM identity, no gain/change; not a subjective listening claim','measurements':audio,'final_sha256':report['sha256']},indent=2)+'\n')
print(json.dumps({'capture_complete':True,'samples':len(entries),'independent_complete_pcm_equal':True}),flush=True)
