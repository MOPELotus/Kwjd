"""Small read-only local monitor for the final_1 HUD render batch."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import threading
import tkinter as tk
from tkinter import ttk

BG='#121a28'; FG='#edf2fa'; MUTED='#a6b6ca'; ACCENT='#7acbff'

def read(path):
    try:return json.loads(path.read_text(encoding='utf8'))
    except (OSError,ValueError):return {}

def latest_progress(path):
    try:
        with path.open('rb') as f:
            f.seek(0,2);f.seek(max(0,f.tell()-65536));s=f.read().decode('utf8',errors='replace')
        blocks=s.split('progress=')
        complete=blocks[-2] if len(blocks)>1 else s
        return dict(line.split('=',1) for line in complete.splitlines() if '=' in line)
    except (OSError,ValueError):return {}

def clock(seconds):
    seconds=max(0,int(seconds));return f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}'

class Monitor:
    def __init__(self,root):
        self.root=root;self.durations={}
        self.win=tk.Tk();self.win.title('final_1 · UI叠加进度')
        self.win.geometry('430x295+45+85');self.win.resizable(False,False)
        self.win.configure(bg=BG);self.win.option_add('*Font',('Microsoft YaHei UI',10))
        self.win.attributes('-topmost',True)
        frame=tk.Frame(self.win,bg=BG,padx=18,pady=14);frame.pack(fill='both',expand=True)
        self.heading=self.label(frame,'正在读取本地任务…',FG,14,True)
        self.file=self.label(frame,'',MUTED)
        self.stage=self.label(frame,'',ACCENT)
        style=ttk.Style();style.theme_use('clam')
        style.configure('HUD.Horizontal.TProgressbar',background=ACCENT,troughcolor='#2b3647',borderwidth=0)
        self.bar=ttk.Progressbar(frame,maximum=100,style='HUD.Horizontal.TProgressbar');self.bar.pack(fill='x',pady=8)
        self.detail=self.label(frame,'',FG)
        self.total=self.label(frame,'',MUTED)
        self.updated=self.label(frame,'',MUTED,9)
        row=tk.Frame(frame,bg=BG);row.pack(fill='x',pady=(7,0))
        tk.Button(row,text='打开输出目录',command=lambda:os.startfile(root/'final_1'),relief='flat').pack(side='left')
        self.top=tk.BooleanVar(value=True)
        tk.Checkbutton(row,text='置顶',variable=self.top,command=lambda:self.win.attributes('-topmost',self.top.get()),
            bg=BG,fg=MUTED,selectcolor=BG,activebackground=BG,activeforeground=FG).pack(side='right')
        threading.Thread(target=self.load_durations,daemon=True).start()
        self.win.after(100,self.refresh)

    def label(self,parent,text,color,size=10,bold=False):
        w=tk.Label(parent,text=text,bg=BG,fg=color,anchor='w',justify='left',wraplength=390,
                   font=('Microsoft YaHei UI',size,'bold' if bold else 'normal'))
        w.pack(fill='x',pady=3);return w

    def load_durations(self):
        for p in (self.root/'final').glob('*.mkv'):
            try:
                r=subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(p)],
                    creationflags=subprocess.CREATE_NO_WINDOW,timeout=15)
                self.durations[p.name]=float(json.loads(r)['format']['duration'])
            except (OSError,ValueError,subprocess.SubprocessError):pass

    def refresh(self):
        d=read(self.root/'.kwjd/hud-final-1/status.json')
        state=d.get('state');stage=d.get('current_stage');chapter=d.get('current_chapter',1)
        done=len(d.get('completed',[]));total=d.get('total',13);name=d.get('current_file','')
        p=latest_progress(Path(d.get('progress_file','missing')))
        try:elapsed=float(p.get('out_time_us',0))/1e6
        except ValueError:elapsed=0
        duration=self.durations.get(name,0)
        percent=min(100,100*elapsed/duration) if duration else 0
        if stage=='VALIDATING':percent=100
        self.heading.configure(text=f'final_1 · 第{chapter}回 / 共{total}回')
        self.file.configure(text=name)
        speed=p.get('speed','—');fps=p.get('fps','—')
        status={'ENCODING':'正在叠加UI与编码','VALIDATING':'编码完成 · 正在完整解码及音轨校验','COMPLETE':'全部完成并通过技术校验'}.get(stage,stage or '等待任务状态')
        if state=='FAILED':status='任务暂停：'+str(d.get('error','未知错误'))
        self.stage.configure(text=status,fg='#ffb583' if state=='FAILED' else ACCENT)
        self.bar['value']=100 if state=='COMPLETE' else percent
        try:remaining=(duration-elapsed)/float(speed.rstrip('x'))
        except (ValueError,ZeroDivisionError):remaining=None
        eta=f' · 本回编码剩约 {clock(remaining)}' if remaining is not None and stage=='ENCODING' else ''
        self.detail.configure(text=f'本回 {percent:.1f}% · {fps} fps · {speed}'+eta)
        if state=='COMPLETE':self.detail.configure(text='13回均已校验，正式文件已生成')
        self.total.configure(text=f'已校验完成 {done} / {total} 回 · 音轨直接复制')
        self.updated.configure(text=datetime.now().strftime('%H:%M:%S')+' 更新 · 每2秒刷新 · 关闭窗口不影响处理')
        self.win.after(2000,self.refresh)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    Monitor(p.parse_args().root.resolve()).win.mainloop()
