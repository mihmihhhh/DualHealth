import json,sys,struct
import numpy as np
gl=sys.argv[1]; d=json.load(open(gl)); binp=gl.rsplit("/",1)[0]+"/"+d["buffers"][0]["uri"]; B=open(binp,"rb").read()
def acc(i):
    a=d["accessors"][i]; bv=d["bufferViews"][a["bufferView"]]
    n={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}[a["type"]]; dt={5126:np.float32,5125:np.uint32,5123:np.uint16}[a["componentType"]]
    off=bv.get("byteOffset",0)+a.get("byteOffset",0); st=bv.get("byteStride",0)
    if st and st!=n*np.dtype(dt).itemsize:
        raw=np.frombuffer(B,dtype=np.uint8,count=st*a["count"],offset=off).reshape(-1,st)[:,:n*np.dtype(dt).itemsize].copy()
        return raw.view(dt).reshape(-1,n)
    return np.frombuffer(B,dtype=dt,count=a["count"]*n,offset=off).reshape(-1,n)
# node transforms
for i,nd in enumerate(d["nodes"]): print("node",i,nd.get("name"),{k:nd[k] for k in ("matrix","rotation","scale","translation","mesh","children") if k in nd})
for mi,m in enumerate(d["meshes"]):
    p=m["primitives"][0]; P=acc(p["attributes"]["POSITION"]); I=acc(p["indices"]).reshape(-1,3).astype(np.int64)
    # weld by position then union-find components
    _,inv=np.unique(np.round(P,6),axis=0,return_inverse=True); inv=inv.ravel()
    par=np.arange(inv.max()+1)
    def f(x):
        while par[x]!=x: par[x]=par[par[x]]; x=par[x]
        return x
    T=inv[I]
    for a,b in ((0,1),(1,2)):
        for u,v in zip(T[:,a],T[:,b]):
            ru,rv=f(u),f(v)
            if ru!=rv: par[ru]=rv
    roots=np.array([f(x) for x in range(len(par))])
    comp=roots[T[:,0]]; labs,cnt=np.unique(comp,return_counts=True)
    mat=d["materials"][p["material"]]["name"]
    print(f"\nmesh {mi} material {mat}: verts {len(P)} tris {len(I)} bbox min {P.min(0).round(3)} max {P.max(0).round(3)} -> {len(labs)} loose parts")
    order=np.argsort(-cnt)
    for k in order[:40]:
        tri=T[comp==labs[k]]; pts=np.array([0])
        vs=np.unique(tri); 
        # map welded ids back to positions
        pos=np.zeros((inv.max()+1,3)); pos[inv]=P
        Q=pos[vs]; c=Q.mean(0); s=Q.max(0)-Q.min(0)
        print(f"  part tris={cnt[k]:6d} centre={c.round(2)} size={s.round(2)}")
