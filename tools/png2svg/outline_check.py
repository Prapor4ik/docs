#!/usr/bin/env python3
"""outline_check — насколько «рябит» контур SVG-логотипа.

Считает число лишних перегибов (смен знака кривизны) на 1000 px контура вне острых углов.
У гладкого штриха их почти нет, у контура, повторяющего шум JPEG, много. Меньше — лучше.

    python outline_check.py logo.svg [logo2.svg ...]
Ожидает контур в <path id="sil" d="...">, как делает png2svg.py.
"""
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import curvefit as C  # noqa: E402


def parse_sil(path):
    t=open(path,encoding='utf-8').read()
    d=re.search(r'<path id="sil"[^>]* d="([^"]+)"',t).group(1)
    toks=re.findall(r'[MmLlCcZz]|-?\d*\.?\d+',d)
    i=0; cur=np.zeros(2); start=None; contours=[]; pts=[]; cmd=None; nseg=0
    def num():
        nonlocal i; v=float(toks[i]); i+=1; return v
    while i<len(toks):
        if re.match(r'[MmLlCcZz]',toks[i]): cmd=toks[i]; i+=1
        if cmd in 'Mm':
            if pts: contours.append(np.array(pts))
            x=num();y=num(); cur=np.array([x,y]) if cmd=='M' else cur+[x,y]; start=cur.copy(); pts=[cur.copy()]; cmd='l' if cmd=='m' else 'L'
        elif cmd in 'Ll':
            x=num();y=num(); cur=(cur+[x,y]) if cmd=='l' else np.array([x,y]); pts.append(cur.copy())
        elif cmd in 'Cc':
            v=[num() for _ in range(6)]; nseg+=1
            if cmd=='c': p1=cur+v[0:2];p2=cur+v[2:4];e=cur+v[4:6]
            else: p1=np.array(v[0:2]);p2=np.array(v[2:4]);e=np.array(v[4:6])
            bz=np.array([cur,p1,p2,e]); L=np.linalg.norm(e-cur)+np.linalg.norm(p1-cur)+np.linalg.norm(p2-e)
            pts+=list(C.bezier_q(bz,np.linspace(0,1,max(int(L*2),6))[1:])); cur=e
        elif cmd in 'Zz':
            if pts: contours.append(np.array(pts)); pts=[]
            cur=start
            if i<len(toks) and not re.match(r'[MmLlCcZz]',toks[i]): break
    if pts: contours.append(np.array(pts))
    return contours,nseg
def wiggles(contours, sig=2.0, kmin=1/150.0):
    """Перегибов (смен знака кривизны) на 1000 px контура вне углов; кривизну считаем по контуру, сглаженному на sig px,
    и учитываем только заметную (|k| > kmin), чтобы плоские участки не давали «шума»."""
    n_flip=0; L=0
    for c in contours:
        if len(c)<20: continue
        p=C.resample(c,1.0,True)
        if len(p)<60: continue
        q=C.gauss_closed(p,sig)
        d1=(np.roll(q,-1,0)-np.roll(q,1,0))/2; d2=np.roll(q,-1,0)-2*q+np.roll(q,1,0)
        k=(d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0])/((d1**2).sum(1)**1.5+1e-9)
        t=C._turn(p,4); far=np.ones(len(p),bool)
        for i in np.where(t>=45)[0]: far[np.arange(i-8,i+9)%len(p)]=False
        s=np.sign(k)*(np.abs(k)>kmin); idx=np.where(far&(s!=0))[0]
        sv=s[idx]; n_flip+=int((sv[1:]*sv[:-1]<0).sum()); L+=far.sum()
    return 1000.0*n_flip/max(L,1)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for f in sys.argv[1:]:
        cs, n = parse_sil(f)
        print('%-28s сегментов контура: %4d | перегибов на 1000 px: %.1f' % (os.path.basename(f), n, wiggles(cs)))
