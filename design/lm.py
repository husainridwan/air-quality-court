import numpy as np,sys,cv2,pyoidn,inspect
W='/home/claude/court/work/'
def den(a):
    c=np.repeat(a[...,None],3,2).astype(np.float32).copy()
    f=pyoidn.denoise if callable(pyoidn.denoise) else pyoidn.denoise.denoise
    r=np.asarray(f(c,hdr=True));return r[...,0]
for ob in sys.argv[1:]:
    d=np.load(W+'lm_%s.npz'%ob);A=d['A'];n=A.shape[0];ch=[]
    for k in 'LRW':
        v=d[k] if k in d.files else d['L']*.5
        m=(A>0).astype(np.float32)
        # flood empty texels from neighbours so the denoiser and mipmaps see no black seams
        g,w=v*m,m.copy();out=g.copy();have=m>0
        for s in (3,7,17,41,101):
            gg=cv2.blur(g,(s,s));ww=cv2.blur(w,(s,s));fill=(~have)&(ww>1e-4);out[fill]=gg[fill]/ww[fill];have|=fill
        ch.append(den(out))
    im=np.sqrt(np.clip(np.stack(ch,-1)/4,0,1))[::-1]
    cv2.imwrite('/home/claude/court/site/a/light_%s.jpg'%ob,(im[...,::-1]*255+.5).astype(np.uint8),[cv2.IMWRITE_JPEG_QUALITY,93,cv2.IMWRITE_JPEG_SAMPLING_FACTOR,cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
    print(ob,im.mean((0,1)),d.files)
