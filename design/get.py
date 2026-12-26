import json,urllib.request as r,os
def J(u): return json.load(r.urlopen(r.Request(u,headers={'User-Agent':'Mozilla/5.0'})))
def D(u,p):
    os.makedirs(os.path.dirname(p),exist_ok=True)
    if not os.path.exists(p): open(p,'wb').write(r.urlopen(r.Request(u,headers={'User-Agent':'Mozilla/5.0'})).read())
for t in ['walnut_veneer','black_walnut_veneer_02','herringbone_parquet','velour_velvet','marble_01','brown_leather']:
    f=J('https://api.polyhaven.com/files/'+t)
    for k in ('Diffuse','nor_gl','Rough'):
        if k in f: D(f[k]['1k']['jpg']['url'],f'tex/{t}_{k}.jpg')
    print(t,list(f)[:9])
for m in ['marble_bust_01','Chandelier_03','dining_chair_02','book_encyclopedia_set_01']:
    f=J('https://api.polyhaven.com/files/'+m)['gltf']['1k']['gltf']
    D(f['url'],f'mdl/{m}/{m}.gltf')
    for k,v in f['include'].items(): D(v['url'],f'mdl/{m}/{k}')
f=J('https://api.polyhaven.com/files/st_fagans_interior'); D(f['hdri']['1k']['hdr']['url'],'env.hdr')
