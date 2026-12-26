// The courtroom: a room modelled and lit in Blender, relit here by each city's air.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const { D, kind } = window.COURT, WALK = window.WALK;
const calm = matchMedia('(prefers-reduced-motion:reduce)');
const cv = document.getElementById('gl'), stamp = document.getElementById('stamp');
const lerp = (a, b, t) => a + (b - a) * t, clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), ease = t => t * t * (3 - 2 * t);
const damp = (a, b, k, dt) => lerp(a, b, 1 - Math.exp(-dt / k));

const R = new THREE.WebGLRenderer({ canvas: cv, antialias: true, powerPreference: 'high-performance' });
let dpr = Math.min(devicePixelRatio || 1, 1.75);
R.toneMapping = THREE.ACESFilmicToneMapping; R.toneMappingExposure = 1.28;
R.shadowMap.enabled = true; R.shadowMap.type = THREE.PCFSoftShadowMap;
const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(45, 1, .1, 60);
scene.background = new THREE.Color(0x0a1d16);

// ---- the air: colour and thickness from PM2.5 ----
const STOPS = [[0, .80, .90, 1], [15, .86, .93, 1], [40, .97, .92, .80], [80, 1, .78, .44], [150, .93, .55, .22], [300, .62, .29, .12]];
function air(v, out) {
  let i = 0; while (i < STOPS.length - 2 && v > STOPS[i + 1][0]) i++;
  const a = STOPS[i], b = STOPS[i + 1], t = clamp((v - a[0]) / (b[0] - a[0])); return out.setRGB(lerp(a[1], b[1], t), lerp(a[2], b[2], t), lerp(a[3], b[3], t));
}
const U = {
  uL: { value: new THREE.Color() }, uR: { value: new THREE.Color() }, uW: { value: new THREE.Color(1, .66, .36) },
  fL: { value: new THREE.Color() }, fR: { value: new THREE.Color() }, dL: { value: .01 }, dR: { value: .01 }, vL: { value: 100 }, vR: { value: 150 }, time: { value: 0 }
};
const first = D[window.COURT.sel];
const now = { l: first.claim ?? 0, r: first.truth ?? 0, warm: 1 };
const tmp = new THREE.Color();
function breathe() {
  const set = (v, light, fog, den) => { air(v, tmp); const k = 4.3 * (1 - .42 * clamp(v / 220)); light.value.copy(tmp).multiplyScalar(k); fog.value.copy(tmp).multiplyScalar(.24); den.value = .002 + .019 * clamp(v / 160, 0, 1.4) };
  set(now.l, U.uL, U.fL, U.dL); set(now.r, U.uR, U.fR, U.dR); U.vL.value = now.l; U.vR.value = now.r; U.uW.value.setRGB(1, .66, .36).multiplyScalar(2.6 * now.warm);
}
breathe();

// every material: haze that is thicker on the side with dirtier air; baked ones: three light layers mixed live
const FOGV = '\nvW=(modelMatrix*\n#ifdef USE_INSTANCING\ninstanceMatrix*\n#endif\nvec4(transformed,1.)).xyz;\n';
function patch(m, baked) {
  m.onBeforeCompile = s => {
    Object.assign(s.uniforms, U);
    s.vertexShader = 'varying vec3 vW;\n' + s.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>' + FOGV);
    s.fragmentShader = 'varying vec3 vW;uniform vec3 uL,uR,uW,fL,fR;uniform float dL,dR;\n' + s.fragmentShader
      .replace('#include <tonemapping_fragment>', `{float sd=smoothstep(-3.5,3.5,vW.x);float dn=mix(dL,dR,sd);float ds=distance(cameraPosition,vW);gl_FragColor.rgb=mix(gl_FragColor.rgb,mix(fL,fR,sd),1.-exp(-ds*dn));}\n#include <tonemapping_fragment>`)
      .replace('#include <lights_fragment_maps>', THREE.ShaderChunk.lights_fragment_maps.replace('lightMapTexel.rgb * lightMapIntensity', baked ? '3.14159*(pow2(lightMapTexel.r)*uL+pow2(lightMapTexel.g)*uR+pow2(lightMapTexel.b)*uW)*lightMapIntensity' : 'vec3(0.)'));
  };
  m.customProgramCacheKey = () => 'court' + !!baked; return m;
}

// ---- loading ----
const TL = new THREE.TextureLoader(), GL = new GLTFLoader();
const tex = (f, srgb, rep = true) => TL.loadAsync('a/' + f).then(t => { if (srgb) t.colorSpace = THREE.SRGBColorSpace; if (rep) t.wrapS = t.wrapT = THREE.RepeatWrapping; t.flipY = false; t.anisotropy = 8; return t });
// undo the file's quantised positions, so every part can be placed by hand
const flat = root => { root.updateMatrixWorld(true); root.traverse(o => { if (!o.isMesh) return; o.geometry = o.geometry.clone(); const a = o.geometry.attributes.position, b = new Float32Array(a.count * 3), v = new THREE.Vector3(); for (let i = 0; i < a.count; i++) v.fromBufferAttribute(a, i).applyMatrix4(o.matrixWorld).toArray(b, i * 3); o.geometry.setAttribute('position', new THREE.BufferAttribute(b, 3)); o.geometry.computeBoundingSphere() }); root.traverse(o => { o.position.set(0, 0, 0); o.scale.set(1, 1, 1); o.quaternion.identity(); o.updateMatrix() }); root.updateMatrixWorld(true); return root };
// models travel as base64 in .json, because some hosts will not serve .glb to public visitors
const glb = async f => { const { glb } = await (await fetch('a/' + f.replace('.glb', '.json'))).json(); const b = Uint8Array.from(atob(glb), c => c.charCodeAt(0)); return flat((await GL.parseAsync(b.buffer, '')).scene) };
const [room, gBust, gChan, gChair, gBook, wood, woodN, dark, floor, floorN, leather, marble, lmS, lmF, bustT, bustN, chanT, chanM, chairT, chairN, bookT] = await Promise.all([
  glb('room.glb'), glb('marble_bust_01.glb'), glb('Chandelier_03.glb'), glb('dining_chair_02.glb'), glb('book_encyclopedia_set_01.glb'),
  tex('walnut.jpg', 1), tex('walnut_n.jpg'), tex('dark.jpg', 1), tex('parquet.jpg', 1), tex('parquet_n.jpg'), tex('leather.jpg', 1), tex('marble.jpg', 1), tex('light_shell.jpg', 0, false), tex('light_furn.jpg', 0, false),
  tex('bust.jpg', 1), tex('bust_n.jpg'), tex('chandelier.jpg', 1), tex('chandelier_m.jpg'), tex('chair.jpg', 1), tex('chair_n.jpg'), tex('books.jpg', 1), document.fonts.load('600 40px Melodrama', 'The claim 0123').catch(() => {})
]);
for (const t of [lmS, lmF]) { t.channel = 1; t.anisotropy = 1 }

const std = (o, baked) => patch(new THREE.MeshStandardMaterial(o), baked);
const look = {
  wood: { map: wood, normalMap: woodN, normalScale: new THREE.Vector2(.5, .5), color: 0x9a7358, roughness: .42 }, dark: { map: dark, color: 0x7d6354, roughness: .38 },
  floor: { map: floor, normalMap: floorN, normalScale: new THREE.Vector2(.6, .6), color: 0xbba288, roughness: .34 }, plaster: { color: 0x2f5c4c, roughness: .9 }, ceil: { color: 0x9b9580, roughness: .95 },
  carpet: { color: 0x2c6b55, roughness: 1 }, brass: { color: 0xd6a14e, roughness: .24, metalness: 1 }, leather: { map: leather, color: 0x5f8f72, roughness: .5 }, marble: { map: marble, color: 0xe6dfd0, roughness: .3 }
};
const node = n => room.getObjectByName(n);
for (const [n, lm] of [['shell', lmS], ['furn', lmF]]) node(n).traverse(o => { if (!o.isMesh) return; const k = o.material.name; o.material = std({ ...look[k], lightMap: k === 'brass' ? null : lm, envMapIntensity: k === 'brass' ? 1.1 : .32 }, k !== 'brass'); o.receiveShadow = true });
scene.add(node('shell'), node('furn'));

// ---- windows ----
const sky = (l, r, seed) => new THREE.ShaderMaterial({
  uniforms: { ...U, l: l < 0 ? U.vL : U.vR, r: r < 0 ? U.vL : U.vR, seed: { value: seed }, cl: l < 0 ? U.uL : U.uR, cr: r < 0 ? U.uL : U.uR }, side: THREE.DoubleSide,
  vertexShader: 'varying vec2 u;void main(){u=vec2(uv.x,1.-uv.y);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
  fragmentShader: `varying vec2 u;uniform float l,r,seed;uniform vec3 cl,cr;float h(float x){return fract(sin(x*91.7+seed*37.1)*4375.5);}
  float city(float x,float s,float a){float i=floor(x*s);return a*(.35+.65*h(i+s))*(step(.12,h(i*3.1+s))) + .05*step(.8,h(i*7.+s))*step(.42,fract(x*s))*step(fract(x*s),.58);}
  void main(){float m=smoothstep(.44,.56,u.x);float v=mix(l,r,m);vec3 a=mix(cl,cr,m)/4.3;float hz=clamp(v/150.,0.,1.);
  vec3 top=mix(vec3(.13,.36,.82),a*.78,smoothstep(0.,.5,hz)),bot=mix(vec3(.62,.80,.98),a*1.08,smoothstep(0.,.35,hz));vec3 c=mix(bot,top,pow(clamp(u.y,0.,1.),.8));
  c+=a*.5*exp(-18.*length((u-vec2(.62,.72))*vec2(1.,1.4)));
  for(int k=0;k<3;k++){float f=float(k);float t=city(u.x+f*.37,7.+5.*(2.-f),.46-.12*f);float vis=exp(-v*(.040-.011*f));c=mix(c,mix(c,vec3(.05,.10,.15)+vec3(.10,.13,.17)*(2.-f),vis),smoothstep(.006,0.,u.y-t));}
  gl_FragColor=vec4(c*mix(.80,1.6,smoothstep(0.,.45,hz)),1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
  }`
});
let si = 0; room.children.slice().filter(o => o.name.startsWith('glass')).forEach(o => { const s = o.name[5]; o.material = sky(s === 'R' ? 1 : -1, s === 'L' ? -1 : 1, ++si); scene.add(o) });

// shafts of light, only as visible as the air is dirty
const shaftG = new THREE.BufferGeometry();
{ const P = [], T = [], I = []; const quad = (x, y0, y1, z0, z1, sd) => { const b = P.length / 3, dx = -sd * 6.4, dy = -4.6, dz = 2.6; for (const [y, z] of [[y0, z0], [y1, z0], [y1, z1], [y0, z1]]) { }
    for (const zz of [lerp(z0, z1, .45), z1]) { const q = P.length / 3; P.push(x, y0, zz, x, y1, zz, x + dx, y1 + dy, zz + dz, x + dx, y0 + dy, zz + dz); const e = zz === z0 || zz === z1 ? .7 : 1; T.push(0, 0, e, 0, 1, e, 1, 1, e, 1, 0, e); I.push(q, q + 1, q + 2, q, q + 2, q + 3) }
    const q = P.length / 3; P.push(x, y1, z0, x, y1, z1, x + dx, y1 + dy, z1 + dz, x + dx, y1 + dy, z0 + dz); T.push(0, 0, .8, 0, 1, .8, 1, 1, .8, 1, 0, .8); I.push(q, q + 1, q + 2, q, q + 2, q + 3) };
  for (const sd of [-1, 1]) for (const y of [-9.4, -3.9, 1.6]) quad(sd * 7.4, 3.5, 6.9, -y - 1.05, -y + 1.05, sd);
  shaftG.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); shaftG.setAttribute('t', new THREE.Float32BufferAttribute(T, 3)); shaftG.setIndex(I) }
const shafts = new THREE.Mesh(shaftG, new THREE.ShaderMaterial({ uniforms: U, transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
  vertexShader: 'attribute vec3 t;varying vec3 q;varying vec3 w;void main(){q=t;w=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
  fragmentShader: 'varying vec3 q;varying vec3 w;uniform vec3 uL,uR;uniform float vL,vR,time;void main(){float s=step(0.,w.x);vec3 c=mix(uL,uR,s);float v=mix(vL,vR,s);float e=smoothstep(0.,.22,q.y)*smoothstep(1.,.78,q.y);float a=pow(1.-q.x,1.6)*smoothstep(0.,.06,q.x)*e*q.z*(.014+.040*clamp(v/150.,0.,1.));a*=.8+.2*sin(w.z*3.+time*.25+w.y);gl_FragColor=vec4(c*a*.42,1.);\n#include <colorspace_fragment>\n}' }));
shafts.renderOrder = 5; scene.add(shafts);

// four motes for every microgram
const MAXM = 1300, motes = [-1, 1].map(sd => {
  const p = new Float32Array(MAXM * 3), s = new Float32Array(MAXM); for (let i = 0; i < MAXM; i++) { p[i * 3] = sd * (.25 + Math.random() * 6.8); p[i * 3 + 1] = .2 + Math.random() * 6.4; p[i * 3 + 2] = -7 + Math.random() * 17; s[i] = Math.random() }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(p, 3)); g.setAttribute('s', new THREE.BufferAttribute(s, 1));
  const m = new THREE.Points(g, new THREE.ShaderMaterial({ uniforms: { ...U, c: sd < 0 ? U.uL : U.uR, px: { value: 1 } }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: 'attribute float s;uniform float time,px;varying float a;void main(){vec3 p=position;float k=s*6.28;p.x+=.35*sin(time*.11+k*3.);p.y+=.4*sin(time*.09+k*7.);p.z+=.35*cos(time*.07+k*5.);vec4 m=modelViewMatrix*vec4(p,1.);gl_Position=projectionMatrix*m;float d=-m.z;gl_PointSize=px*min((.018+.022*s)/d,.0075);a=smoothstep(1.,3.2,d)*(.35+.65*s)*(.7+.3*sin(time*.8+k*9.));}',
    fragmentShader: 'uniform vec3 c;varying float a;void main(){float d=length(gl_PointCoord-.5);gl_FragColor=vec4(c*.36*a*smoothstep(.5,.05,d),1.);\n#include <colorspace_fragment>\n}' }));
  m.frustumCulled = false; m.renderOrder = 6; scene.add(m); return m
});

// ---- props ----
const firstMesh = g => { let r; g.traverse(o => { if (o.isMesh && !r) r = o }); return r };
const bust = new THREE.Mesh(firstMesh(gBust).geometry, std({ map: bustT, normalMap: bustN, roughness: .55, color: 0xf2ecdf }));
bust.scale.setScalar(1.9); bust.position.set(-5.6, 1.67, -6.7); bust.rotation.y = .5; const bust2 = bust.clone(); bust2.position.x = 5.6; bust2.rotation.y = -.5; scene.add(bust, bust2);
const chMat = [std({ map: chanT, metalnessMap: chanM, roughnessMap: chanM, metalness: 1, roughness: 1, envMapIntensity: 1.3 }), new THREE.MeshBasicMaterial({ color: new THREE.Color(1.5, 1.1, .62), transparent: true, opacity: .55, depthWrite: false })];
const glowT = (() => { const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d'), r = g.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, 'rgba(255,214,140,1)'); r.addColorStop(.2, 'rgba(255,186,96,.42)'); r.addColorStop(1, 'rgba(255,160,60,0)'); g.fillStyle = r; g.fillRect(0, 0, 128, 128); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t })();
for (const x of [-3.1, 3.1]) {
  const g = new THREE.Group(); let k = 0; gChan.traverse(o => { if (o.isMesh) { const m = new THREE.Mesh(o.geometry, chMat[Math.min(k++, 1)]); g.add(m) } });
  g.scale.setScalar(2.1); g.position.set(x, 8.3, 1.2); scene.add(g);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowT, blending: THREE.AdditiveBlending, depthWrite: false, opacity: .55 })); s.scale.setScalar(4.2); s.position.set(x, 6.75, 1.2); scene.add(s);
}
const chair = new THREE.Mesh(firstMesh(gChair).geometry, std({ map: chairT, normalMap: chairN, roughness: .5 })); chair.scale.set(2.1, 1.95, 1.9); chair.position.set(0, .98, -7.65); scene.add(chair);
{ const bm = std({ map: bookT, roughness: .7 }), g0 = firstMesh(gBook).geometry; for (const [x, z, r, s] of [[-2.0 - 1.9, -6.35, .06, 1.5], [2.45, -6.35, -.05, 1.5]]) { const b = new THREE.Mesh(g0, bm); b.scale.setScalar(s); b.position.set(x, 1.665, z); b.rotation.y = r; scene.add(b) } }

// number boards, like the hymn boards in old halls
const mkBoard = (sd, title, card, ink) => {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 896; const g = c.getContext('2d'), t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(2.32, 2.03), std({ map: t, emissiveMap: t, emissive: 0xffffff, emissiveIntensity: .34, roughness: .75, envMapIntensity: .3 })), a = -sd * 17 * Math.PI / 180;
  m.rotation.y = a; m.position.set(sd * 4.35 + Math.sin(a) * .0, 2.435, -1.9); m.translateZ(-.075); m.receiveShadow = true; scene.add(m);
  let was = ''; return (v, f, sub) => {
    const s = v == null ? '—' : String(Math.round(v)), key = s + f.toFixed(2) + sub; if (key === was) return; was = key;
    g.fillStyle = '#123a2c'; g.fillRect(0, 0, 1024, 896); g.strokeStyle = 'rgba(217,173,88,.7)'; g.lineWidth = 5; g.strokeRect(30, 30, 964, 836);
    g.fillStyle = '#f4ead3'; g.textAlign = 'center'; g.textBaseline = 'alphabetic'; g.font = '600 132px Melodrama,Georgia,serif'; g.fillText(title, 512, 178);
    const n = s.length, w = 262, gap = 22, x0 = 512 - (n * w + (n - 1) * gap) / 2;
    for (let i = 0; i < n; i++) { const x = x0 + i * (w + gap), y = 246, h = 440; g.fillStyle = card; g.beginPath(); g.roundRect(x, y, w, h, 14); g.fill(); g.save(); g.translate(x + w / 2, y + h / 2); g.scale(1, Math.max(.03, 1 - f)); g.fillStyle = ink; g.font = '600 430px Melodrama,Georgia,serif'; g.textBaseline = 'middle'; g.fillText(s[i], 0, 34); g.restore(); g.fillStyle = 'rgba(0,0,0,.22)'; g.fillRect(x, y + h / 2 - 2, w, 4) }
    g.fillStyle = '#dfe2d0'; g.font = '500 56px Synonym,sans-serif'; g.fillText(sub, 512, 790); t.needsUpdate = true }
};
const boards = [mkBoard(-1, 'The claim', '#2c4fcf', '#fff'), mkBoard(1, 'The truth', '#e58f34', '#1c1206')];

// ---- the scale ----
const brass = std({ color: 0xe0aa52, roughness: .2, metalness: 1, envMapIntensity: 1.5 }), base = node('s_base'), beam = new THREE.Group(), PIV = 3.8;
const solid = (o, m) => { o.traverse(q => { if (q.isMesh) { q.material = m; q.castShadow = true; q.receiveShadow = true } }); o.position.set(0, 0, 0); return o };
solid(base, brass).position.set(0, 1.06, -1.7); scene.add(base);
beam.position.set(0, PIV, -1.7); beam.add(solid(node('s_beam'), brass)); scene.add(beam);
const panA = solid(node('s_pan'), brass), pans = [panA, panA.clone()].map(p => { const g = new THREE.Group(); g.add(p); scene.add(g); return g });
const WR = .098, MAXW = 42, spots = [];
{ const rings = [[0, 1], [1, 6], [2, 12]]; let y = -1.42 - .165 + WR + .02; for (let L = 0; L < 5; L++) { const lim = [2, 2, 1, 1, 0][L]; for (const [r, n] of rings) if (r <= lim) for (let k = 0; k < n; k++) { const a = k / n * 6.283 + L * .5 + r * .26, q = r * WR * 2.03 + (L % 2 ? .02 : 0); spots.push([q * Math.cos(a), y + (q * q) * .42, q * Math.sin(a)]) } y += WR * 1.66 } }
const glass = [std({ color: 0x3f6bff, roughness: .1, metalness: .1, emissive: 0x1a36c0, emissiveIntensity: .5, envMapIntensity: 1.6 }), std({ color: 0xff9a2e, roughness: .1, metalness: .1, emissive: 0xa84c08, emissiveIntensity: .5, envMapIntensity: 1.6 })];
const heaps = pans.map((p, i) => { const m = new THREE.InstancedMesh(new THREE.SphereGeometry(WR, 20, 14), glass[i], MAXW); m.castShadow = true; m.frustumCulled = false; m.count = 0; p.add(m); return m });
const spot = new THREE.SpotLight(0xffe2b4, 210, 22, .36, .75, 1.7); spot.position.set(1.6, 8.1, 4.6); spot.target.position.set(0, 1.9, -1.7); spot.castShadow = true; spot.shadow.mapSize.set(1024, 1024); spot.shadow.bias = -.0006; spot.shadow.camera.near = 2; spot.shadow.camera.far = 14; scene.add(spot, spot.target);
scene.add(new THREE.HemisphereLight(0xdfe9ff, 0x4a3220, .55));

// ---- the gavel ----
const woodG = std({ map: wood, color: 0xb0805c, roughness: .3, envMapIntensity: .8 }), block = solid(node('block'), woodG), gav = solid(node('gavel'), woodG), arm = new THREE.Group();
block.scale.setScalar(1.35); block.position.set(.95, 2.07, -5.98); scene.add(block); gav.position.set(0, 0, -.77); arm.add(gav); arm.scale.setScalar(1.35); arm.position.set(.95, 2.07 + .135 + .27, -5.98 + 1.04); scene.add(arm);
const ringM = new THREE.MeshBasicMaterial({ color: 0xffd999, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }), ring = new THREE.Mesh(new THREE.RingGeometry(.9, 1, 64), ringM); ring.rotation.x = -Math.PI / 2; ring.position.set(.95, 2.24, -5.98); scene.add(ring);

// brass reflects the room it stands in
const pm = new THREE.PMREMGenerator(R); let envRT;
function reflect() { const hide = [base, beam, ...pans, shafts, ...motes]; hide.forEach(o => o.visible = false); const c = new THREE.Scene(); scene.environment = null; const rt = new THREE.WebGLCubeRenderTarget(256, { type: THREE.HalfFloatType }), cc = new THREE.CubeCamera(.3, 40, rt); cc.position.set(0, 3, -.6); const tm = R.toneMapping; R.toneMapping = THREE.NoToneMapping; scene.add(cc); cc.update(R, scene); scene.remove(cc); const e = pm.fromCubemap(rt.texture); R.toneMapping = tm; rt.dispose(); envRT?.dispose(); envRT = e; scene.environment = e.texture; hide.forEach(o => o.visible = true) }

// ---- one hearing ----
const H = { t: 9e9, c: first, hit: false, n: [0, 0], from: null, ang: 0, vel: 0, sw: [0, 0], swv: [0, 0], shake: 0, ring: 1 };
const restAngle = c => .30 * Math.tanh((c.bias ?? 0) / 55);
const weights = v => v == null ? 0 : clamp(Math.round(v / 5), 1, MAXW);
function hear(i) {
  H.c = D[i]; H.t = 0; H.hit = false; H.n = [weights(H.c.claim), weights(H.c.truth)]; H.from = { l: now.l, r: now.r };
  stamp.classList.remove('hit'); stamp.classList.add('wait'); if (calm.matches) H.t = 9e8;
}
window.COURT.on(hear);
const FALL = 520, STEP = 46, M4 = new THREE.Matrix4(), hold = i => 380 + i * STEP;
let envDirty = true;
function hearing(dt) {
  H.t += dt; const c = H.c, max = Math.max(...H.n), done = hold(max) + FALL, k = clamp((H.t - 200) / 1500);
  if (H.from) { now.l = lerp(H.from.l, c.claim ?? 0, ease(k)); now.r = lerp(H.from.r, c.truth ?? 0, ease(k)) } const good = kind(c) === 'h' && H.t > done ? 1.75 : 1; now.warm = damp(now.warm, good, 500, dt); breathe();
  motes[0].geometry.setDrawRange(0, Math.min(MAXM, now.l * 4)); motes[1].geometry.setDrawRange(0, Math.min(MAXM, now.r * 4));
  const f = H.t < 1500 ? Math.max(0, 1 - Math.abs(H.t % 190 / 95 - 1) * 1.6) * (1 - k) : 0; boards[0](c.claim == null ? null : now.l, f, 'average forecast, µg/m³'); boards[1](c.truth == null ? null : now.r, f, 'average measured, µg/m³');
  const got = [0, 0]; heaps.forEach((m, s) => { const n = H.n[s]; m.count = n; for (let i = 0; i < n; i++) { const a = H.t - hold(i), q = spots[i], u = clamp(a / FALL); let y = q[1] + 2.5 * (1 - u * u); if (u >= 1) { got[s]++; const b = a - FALL; if (b < 260) y += .05 * Math.sin(b / 260 * Math.PI) } const z = a < 0 ? 0 : Math.min(1, a / 120); M4.makeScale(z, z, z).setPosition(q[0], y, q[2]); m.setMatrixAt(i, M4) } m.instanceMatrix.needsUpdate = true });
  // the beam answers to what has landed so far
  let goal = H.t > done ? restAngle(c) : .30 * Math.tanh((got[0] - got[1]) * 5 / 55); if (c.mixed && H.t > done) goal = .2 * Math.sin((H.t - done) / 620) * Math.max(.22, Math.exp(-(H.t - done) / 5200));
  const h = Math.min(dt, 34) / 1000; for (let i = 0; i < 2; i++) { const g = h / 2; H.vel += ((goal - H.ang) * 34 - H.vel * 4.2) * g; H.ang += H.vel * g } if (H.t > 8e8 && calm.matches) { H.ang = restAngle(c); H.vel = 0 }
  beam.rotation.z = H.ang; [-1, 1].forEach((s, i) => { const p = pans[i], x = s * 1.62, y = -.09, co = Math.cos(H.ang), sn = Math.sin(H.ang); p.position.set(x * co - y * sn, PIV + x * sn + y * co, -1.7); H.swv[i] += (-H.sw[i] * 22 - H.swv[i] * 1.6 + H.vel * -4) * h; H.sw[i] += H.swv[i] * h; p.rotation.z = clamp(H.sw[i], -.25, .25) });
  // verdict: the gavel falls, the stamp lands, dust jumps
  const g0 = done + (c.mixed ? 2300 : 900), gt = H.t - g0; let ar = 0; if (gt > 0 && gt < 1100) ar = gt < 420 ? .95 * ease(gt / 420) : gt < 540 ? .95 * (1 - ((gt - 420) / 120) ** 2) : .1 * Math.sin((gt - 540) / 180 * Math.PI) * Math.exp(-(gt - 540) / 120); arm.rotation.x = Math.max(0, ar);
  if (gt > 540 && !H.hit) { H.hit = true; H.shake = calm.matches ? 0 : 1; H.ring = 0; stamp.classList.remove('wait'); if (gt < 5e3) stamp.classList.add('hit'); envDirty = true }
  H.shake = damp(H.shake, 0, 110, dt); H.ring = Math.min(1, H.ring + dt / 700); ring.scale.setScalar(.25 + 2.1 * (1 - (1 - H.ring) ** 3)); ringM.opacity = .5 * (1 - H.ring);
}

// ---- the walk ----
const KEY = [ // p, camera, target
  [0, [0, 3.1, 11], [0, 4.3, -2.4]], [.05, [0, 3.1, 10.6], [0, 4.25, -2.4]], [.27, [-.2, 2.35, 3.7], [-3.75, 2.7, -1.9]], [.4, [-.45, 2.35, 3.3], [-3.95, 2.68, -1.9]],
  [.55, [.2, 2.35, 3.7], [3.75, 2.7, -1.9]], [.66, [.45, 2.35, 3.3], [3.95, 2.68, -1.9]], [.83, [0, 3.35, 6.3], [0, 2.3, -1.9]], [1, [0, 3.35, 5.9], [0, 2.25, -1.9]]];
const cp = new THREE.Vector3(), ct = new THREE.Vector3(), a3 = new THREE.Vector3(), ptr = { x: 0, y: 0, a: 0, b: 0 };
addEventListener('pointermove', e => { if (e.pointerType === 'mouse') { ptr.x = e.clientX / innerWidth - .5; ptr.y = e.clientY / innerHeight - .5 } }, { passive: true });
let W = 0, Hh = 0;
function size() { const w = cv.clientWidth, h = cv.clientHeight; if (w === W && h === Hh) return; W = w; Hh = h; R.setPixelRatio(dpr); R.setSize(w, h, false); cam.aspect = w / h }
function frameCam(p, dt) {
  let i = 0; while (i < KEY.length - 2 && p > KEY[i + 1][0]) i++; const A = KEY[i], B = KEY[i + 1], t = ease(clamp((p - A[0]) / (B[0] - A[0])));
  cp.fromArray(A[1]).lerp(a3.fromArray(B[1]), t); ct.fromArray(A[2]).lerp(a3.fromArray(B[2]), t);
  const tall = clamp((1.25 - cam.aspect) / .75), sideT = clamp(1 - Math.abs(p - .34) / .16) + clamp(1 - Math.abs(p - .605) / .14), end = clamp((p - .7) / .13), start = clamp(1 - p / .2);
  cam.fov = 45 + tall * 23; cp.z += end * clamp((1.78 - cam.aspect) / .5) * (1 - tall) * 1.7; if (tall > 0) { ct.x += Math.sign(ct.x) * .55 * Math.min(1, sideT) * tall; ct.y -= tall * (1.15 * Math.min(1, sideT) + .95 * end); ct.y += tall * .5 * start; cp.z += tall * (1.1 * Math.min(1, sideT) - .4 * end) }
  if (!calm.matches) { ptr.a = damp(ptr.a, ptr.x, 260, dt); ptr.b = damp(ptr.b, ptr.y, 260, dt); cp.x += ptr.a * .5; cp.y -= ptr.b * .22 }
  if (H.shake > .01) { cp.y += Math.sin(H.t * .09) * .022 * H.shake; cp.x += Math.sin(H.t * .07) * .014 * H.shake }
  cam.position.copy(cp); cam.lookAt(ct); cam.updateProjectionMatrix();
}
let slow = 0, frames = 0;
WALK.draw = (t, dt) => {
  const s = cv.parentElement.getBoundingClientRect(); if (s.bottom < 0 || document.hidden) return;
  size(); U.time.value = calm.matches ? 0 : t / 1000; hearing(dt); frameCam(WALK.p, dt); motes.forEach(m => m.material.uniforms.px.value = Hh * R.getPixelRatio() / Math.tan(cam.fov * Math.PI / 360) * .5);
  if (envDirty) { envDirty = false; reflect() }
  R.render(scene, cam); if (++frames === 2) { cv.classList.add('on') }
  // step the resolution down on machines that struggle
  if (frames > 30 && dt > 34) slow++; else slow = Math.max(0, slow - .5); if (slow > 24 && dpr > .8) { dpr = Math.max(.8, dpr * .8); slow = 0; W = 0 }
};
hear(window.COURT.sel);
