"""TFT Studio · local, deterministic edits of two verified factory releases."""
import sys, json, io, base64, hashlib, struct, zlib, os, tempfile, subprocess, re
from zipfile import ZipFile, ZIP_STORED
from pathlib import Path
import background

HERE = Path(__file__).resolve().parent
XIP='nuttx_a7_psram_xip.bin'
BOOT=0x388fbc
SIZE=134364
BASES={
 '2.5.15':'acc94b4b4a66eb70ef097796c4c9f57162ee3050dffb708f0ec47b2ec062d775',
 '2.5.17':'168b3adaa719cd47c590d53d70482cc58dd35bf2a74db3398f5320641ef4e3b8'}
SLOTS={
 'nuttx_ota.bin':(0x40000,507468,'bed9a994480cf353e09fb76532da9bbdfa50305f5dffb5b9d9efa8a3ce75f831'),
 'nuttx_ap.bin':(0xc0000,2424700,'23ca0756da97dd932f732bb8ae9976284763ed0f92389e27aa2db4a969c96b75'),
 'nuttx_a7.bin':(0x340000,197092,'bb43d813c36e37d54541529eae5c1e5b031814e6be6cc369c702d7990d971b97'),
 XIP:(0x380000,4460548,None)}
sig=b'\x89PNG\r\n\x1a\n'
def require(ok,reason):
    if not ok: raise ValueError(reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def b64(b):return base64.b64encode(b).decode()
def un64(t):return base64.b64decode(t,validate=True)
def crypto(mode,data):
    r=subprocess.run([HERE/'codec',mode],input=data,capture_output=True,timeout=25)
    require(not r.returncode,'封装校验失败，请选择完整的原厂 BIN。')
    return r.stdout
def read(p,limit=16<<20):
    require(p.is_file(),'找不到原文件 '+p.name+'，请重新选择。')
    require(0 < p.stat().st_size <= limit,'文件过大或内容为空。')
    with p.open('rb') as f:return f.read(limit)
def write(p,data):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
            tmp=Path(f.name); f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if tmp and tmp.exists():tmp.unlink()
def parts(raw,stock):
    require(len(raw)>150 and raw[:4]==b'D2X5' and raw[16:20]==b'\0\0\0\x80' and raw[128:132]==b'PK\3\4','不是完整的 TFT 原厂包。')
    v={b'\x00\x02\x05\x0f':'2.5.15',b'\x00\x02\x05\x11':'2.5.17'}.get(raw[20:24])
    require(v,'目前只支持原厂 TFT 2.5.15 和 2.5.17。')
    with ZipFile(io.BytesIO(raw[128:])) as z:
        names=set(SLOTS)|{k+'.md5' for k in SLOTS}
        require(len(z.filelist)==8 and set(z.namelist())==names and not z.comment,'固件组件清单不完整。')
        out={}
        for k,(_,n,h) in SLOTS.items():
            a=z.getinfo(k); b=z.getinfo(k+'.md5')
            require(a.file_size==n and b.file_size==16 and a.compress_type==8 and b.compress_type==0 and a.flag_bits==b.flag_bits==0,'固件组件布局不匹配。')
            buf=z.read(a)
            require(hashlib.md5(buf).digest()==z.read(b),'组件校验失败 '+k)
            if h:require(sha(buf)==h,'这个底包的硬件配置尚未适配。')
            out[k]=buf
        if stock:require(sha(out[XIP])==BASES[v],'请使用未改动的原厂 BIN。继续上次编辑请打开 .tftproj 工程。')
    return v,out
def repack(raw,x):
    # Keep every unmodified local record and all D2X5 metadata verbatim.
    original=raw[128:];eo=original.rfind(b'PK\x05\x06')
    require(0<=len(original)-eo-22<=7,'ZIP 结尾异常。')
    tail=bytearray(original[eo:eo+22]);cd=struct.unpack_from('<I',tail,16)[0]
    central=bytearray(original[cd:eo]);pos=0;body=bytearray()
    with ZipFile(io.BytesIO(original)) as z:entries=z.infolist()
    updates={XIP:x,XIP+'.md5':hashlib.md5(x).digest()}
    for i,info in enumerate(entries):
        k=info.filename; start=info.header_offset
        end=entries[i+1].header_offset if i+1<len(entries) else cd
        n,e,c=struct.unpack_from('<HHH',central,pos+28)
        require(end-start==30+n+info.compress_size and not info.extra and central[pos+46:pos+46+n]==k.encode(),'固件目录顺序不受支持。')
        struct.pack_into('<I',central,pos+42,len(body))
        if k in updates:
            content=updates[k];data=zlib.compress(content,9)[2:-4] if k==XIP else content
            local=bytearray(original[start:start+30+n]);values=(zlib.crc32(content),len(data),len(content))
            struct.pack_into('<III',local,14,*values);struct.pack_into('<III',central,pos+16,*values)
            body.extend(local+data)
        else:body.extend(original[start:end])
        pos+=46+n+e+c
    require(pos==len(central),'目录写回失败。')
    struct.pack_into('<I',tail,16,len(body))
    return raw[:128]+body+central+tail

class Package:
    def __init__(self,path):
        self.path=path.resolve()
        self.source=read(self.path)
        self.wrapped=not self.source.startswith(b'D2X5')
        self.raw=crypto('decode',self.source) if self.wrapped else self.source
        self.version,self.parts=parts(self.raw,True)
        self.x=self.parts[XIP]
    def render(self,settings):
        import layout
        loc=settings.get('positions',{})
        widgets={o['id']:o for o in layout.components(self.x)}
        for key,xy in loc.items():
            require(key in widgets and isinstance(xy,list) and len(xy)==2 and all(type(q)==int for q in xy),'组件坐标无效。')
            obj=widgets[key]
            require(obj['minX']<=xy[0]<=obj['maxX'] and obj['minY']<=xy[1]<=obj['maxY'],obj['name']+' 已超出可移动范围。')
        x=bytearray(layout.apply(self.x,loc) if loc else self.x)
        if settings.get('movie'):
            import boot
            m=un64(settings['movie'])
            boot.validate(m)
            x[BOOT:BOOT+SIZE]=m
        if settings.get('assets'):
            registry=images(self.x)
            for key,edit in settings['assets'].items():
                if key=='background':
                    x=background.apply(x,pixels(edit,854,480))
                    continue
                require(key in registry,'工程含有未知素材。')
                old=registry[key];off=int(key,16)
                data=recolor(old,edit) if isinstance(edit,str) else replacement(old,edit)
                require(len(data)==len(old) and x[off:off+len(old)]==old,'素材与布局区域冲突。')
                x[off:off+len(old)]=data
        require(len(x)==len(self.x) and x[0x1541a4]==self.x[0x1541a4],'屏幕初始化参数异常，已取消。')
        for layer in layout.components(x):
            src=widgets[layer['id']]
            want=loc.get(layer['id'],[src['x'],src['y']])
            require([layer['x'],layer['y']]==want,'坐标回读不一致，请检查工程。')
        return bytes(x)
    def build(self,settings):
        x=self.render(settings)
        if x==self.x:return self.source,self.parts
        raw=repack(self.raw,x)
        if self.wrapped:raw+=bytes((4-len(raw))%8)
        data=crypto('encode',raw) if self.wrapped else raw
        final=crypto('decode',data) if self.wrapped else data
        v,recovered=parts(final,False)
        require(v==self.version and final[:128]==self.raw[:128] and recovered=={**self.parts,XIP:x},'回读检查失败，未导出。')
        return data,recovered

def mkchunk(t,b):return struct.pack('>I',len(b))+t+b+struct.pack('>I',zlib.crc32(t+b))
def images(x):
    result={};i=0
    while True:
        i=x.find(sig,i+1)
        if i<0:return result
        if not re.fullmatch(rb'[a-f0-9]{40}\.png',x[i-48:i-4]):continue
        n=struct.unpack_from('>I',x,i-56)[0]
        if not 65<=n<=256000:continue
        p=x[i:i+n]
        if p[-8:-4]!=b'IEND' or p[12:16]!=b'IHDR' or p[25]!=3 or p[24] not in (1,2,4,8):continue
        w,h=struct.unpack_from('>II',p,16)
        if 4<=w<=854 and 4<=h<=480 and p[28]==0:result[format(i,'x')]=p
def recolor(p,code):
    require(re.fullmatch('#[0-9a-fA-F]{6}',code),'请选择有效的颜色。')
    rgb=bytes.fromhex(code[1:])
    i=p.index(b'PLTE');n=struct.unpack_from('>I',p,i-4)[0]
    require(n<=768 and n%3==0,'调色板无效。')
    body=p[i+4:i+4+n]
    peak=max(max(body),1)
    palette=bytes(round(c*max(body[j:j+3])/peak) for j in range(0,n,3) for c in rgb)
    return p[:i-4]+mkchunk(b'PLTE',palette)+p[i+8+n:]
def pixels(spec,w,h):
    require(isinstance(spec,dict) and isinstance(spec.get('pixels'),str),'无法读取图像数据。')
    d=zlib.decompressobj()
    rgba=d.decompress(un64(spec['pixels']),w*h*4+1)
    require(d.eof and len(rgba)==w*h*4,'素材尺寸不符。')
    return rgba
def replacement(p,spec):
    # Store user-supplied RGBA only. A saved project cannot insert opaque binary data.
    w,h,depth=struct.unpack_from('>IIB',p,16)
    rgba=pixels(spec,w,h)
    for q in (1,8,16,32,48,64,96,128):
        def quant(i):
            if rgba[i+3]<8:return (0,0,0,0)
            return tuple(min(255,((c+q//2)//q)*q) for c in rgba[i:i+4])
        colors=[quant(i) for i in range(0,len(rgba),4)]
        pal=list(dict.fromkeys(colors))
        if len(pal)>1<<depth:continue
        ids={c:i for i,c in enumerate(pal)}
        rows=bytearray()
        for j in range(h):
            rows.append(0);b=0
            for k,pixel in enumerate(colors[j*w:(j+1)*w]):
                b=(b<<depth)|ids[pixel]
                if (k+1)*depth%8==0:rows.append(b);b=0
            if w*depth%8:rows.append(b<<(8-w*depth%8))
        body=p[:33]+mkchunk(b'PLTE',bytes(c for col in pal for c in col[:3]))
        alpha=bytes(col[3] for col in pal).rstrip(b'\xff')
        if alpha:body+=mkchunk(b'tRNS',alpha)
        body+=mkchunk(b'IDAT',zlib.compress(rows,9))
        gap=len(p)-len(body)-12
        if gap==0 or gap>=12:
            if gap:body+=mkchunk(b'npAD',bytes(gap-12))
            return body+mkchunk(b'IEND',b'')
    raise ValueError('素材空间不足，请换成色块更简单的透明图标。')

LABELS={'36d5cc':'功率表底盘','36ef2c':'副页仪表','3851fc':'充电环','3459ec':'充电底盘','3bc1dc':'中央内圈','37c56c':'副页圆环'}
def source_list(paths):
    result=[Package(path) for path in paths]
    require(1<=len(result)<=2 and len({p.version for p in result})==len(result),'请选择一个原厂包，或同时选择 2.5.15 和 2.5.17 各一个。')
    return sorted(result,key=lambda p:p.version)
def metadata(p):
    import layout
    ls=[]
    for i,data in images(p.x).items():
        w,h=struct.unpack_from('>II',data,16)
        ls.append(dict(id=i,w=w,h=h,bytes=len(data),name=LABELS.get(i,''),png=b64(data)))
    ls.sort(key=lambda row:(not row['name'],-row['w']*row['h'],row['id']))
    ls.insert(0,dict(id='background',name='主屏背景',w=854,h=480,bytes=background.CAP-24-64-192*196,png=b64(background.pngdata(bytes([0,0,0,255])*(854*480)))))
    return dict(layers=layout.components(p.x),gallery=ls,boot=b64(p.x[BOOT:BOOT+SIZE]))
def load(paths):
    files=list(map(Path,paths));settings={'positions':{'speed':[322,184],'park':[347,182]}};title=''
    if len(files)==1 and files[0].suffix.lower()=='.tftproj':
        pr=files[0]
        obj=json.loads(read(pr))
        require(obj.get('format')=='tft-studio-1','工程格式不匹配。')
        settings=obj['edits']
        require(isinstance(settings,dict) and not (set(settings)-{'positions','assets','movie','name'}),'工程中的编辑信息无效。')
        revision = obj.get('layoutRevision',1)
        require(revision in (1,2,3),'工程布局版本不匹配。')
        positions = settings.setdefault('positions',{})
        require(isinstance(positions,dict),'工程组件坐标无效。')
        if revision == 1:
            xy = positions.get('speed')
            if xy is None:
                positions.update(speed=[322,184],park=[347,182])
            else:
                # Preserve the exact shared displacement from a 0.1.0 project.
                require(isinstance(xy,list) and len(xy)==2 and all(type(i) is int for i in xy),'旧版车速位置无效。')
                positions.update(speed=[xy[0],xy[1]+12],park=[xy[0]+27,xy[1]+10])
        files=[pr.parent/Path(s) for s in obj['sources']]
        title=pr.stem
    require(1<=len(files)<=2,'一次最多打开两个不同版本。')
    pkgs=source_list(files)
    for p in pkgs:
        if settings:p.render(settings)
    previews={}
    for key,edit in settings.get('assets',{}).items():
        if key=='background':img=background.encode(pixels(edit,854,480))
        else:
            old=images(pkgs[-1].x)[key]
            img=recolor(old,edit) if isinstance(edit,str) else replacement(old,edit)
        previews[key]=b64(img)
    return dict(previews=previews,paths=[str(p.path) for p in pkgs],versions=[p.version for p in pkgs],title=title,edits=settings,**metadata(pkgs[-1]))
def run(c):
    op=c['op']
    if op=='open':return load(c['files'])
    pkgs=source_list(list(map(Path,c['paths'])))
    src=pkgs[-1]
    if op=='boot':
        import boot
        source=Path(c['file'])
        require(source.is_file() and source.stat().st_size<2**31,'请选择小于 2 GB 的本地图片或视频。')
        result=boot.convert(source,src.x[BOOT:BOOT+SIZE])
        require(len(result)==SIZE,'开机动画长度不匹配。')
        return dict(movie=b64(result),name=source.name)
    if op=='asset':
        key=c['id']
        if key=='background':
            edit={'pixels':b64(zlib.compress(un64(c['rgba']),6))} if 'rgba' in c else c['edit']
            return dict(png=b64(background.encode(pixels(edit,854,480))),edit=edit)
        p=images(src.x)[key]
        if 'rgba' in c:
            edit={'pixels':b64(zlib.compress(un64(c['rgba']),9))}
            data=replacement(p,edit)
        else:
            edit=c['edit'];data=recolor(p,edit) if isinstance(edit,str) else replacement(p,edit)
        return dict(png=b64(data),edit=edit)
    settings=c['edits']
    dest=Path(c['dest']).resolve()
    require(dest not in (p.path for p in pkgs),'请另存为新文件，不能覆盖原厂包。')
    if op=='save':
        for p in pkgs:p.render(settings)
        paths=[str(p.path) if not p.path.is_relative_to(dest.parent) else str(p.path.relative_to(dest.parent)) for p in pkgs]
        project=json.dumps(dict(format='tft-studio-1',layoutRevision=3,sources=paths,edits=settings),ensure_ascii=False,separators=(',',':')).encode()
        require(len(project)<=16<<20,'工程过大，请减少替换的素材。')
        write(dest,project)
        return dict(saved=dest.name)
    if op=='preview':
        p=next(p for p in pkgs if p.version==c['version'])
        _,decoded=p.build(settings)
        flash=bytearray(b'\xff'*(16<<20))
        for name,(addr,_,_) in SLOTS.items():flash[addr:addr+len(decoded[name])]=decoded[name]
        write(dest,flash)
        return dict(ready=True)
    if op=='export':
        out={};report=[]
        for p in pkgs:
            data,_=p.build(settings)
            out['TFT_v'+p.version+'_Studio.bin']=data
            report.append(dict(version=p.version,sha=sha(data),size=len(data)))
        if len(out)>1:
            buf=io.BytesIO()
            with ZipFile(buf,'w',compression=ZIP_STORED) as z:
                for n,b in out.items():z.writestr(n,b)
            with ZipFile(io.BytesIO(buf.getvalue())) as z:
                require(z.testzip() is None and {k:z.read(k) for k in z.namelist()}==out,'压缩包回读失败。')
            data=buf.getvalue()
        write(dest,data)
        return dict(saved=dest.name,report=report,sha=sha(data))
    raise ValueError('未知操作。')
if __name__=='__main__':
    from contextlib import redirect_stdout
    try:
        request=json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            answer=run(request)
    except Exception as e:
        import traceback
        traceback.print_exc(file=sys.stderr)
        answer=dict(error=(str(e) if isinstance(e,(ValueError,RuntimeError)) else '无法处理，请检查文件或重新打开原厂包。')[:300])
    print(json.dumps(answer,ensure_ascii=False,separators=(',',':')))
