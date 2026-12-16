import * as T from 'three';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
const canvas=document.querySelector('canvas');
const renderer=new T.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true});
renderer.setPixelRatio(Math.min(2,window.devicePixelRatio));
const scene=new T.Scene();
scene.background=new T.Color('#edf2f5');
const cam=new T.PerspectiveCamera(30,1,.001,100);
const controls=new OrbitControls(cam,canvas);
const sky=new T.HemisphereLight(0xf2fbff,0xc1d3da,1.8);
scene.add(sky);
for (const [x,y,z,power] of [[-3,4,4,2.4],[3,2,-2,1.8],[-2,1,-4,1.1]]){
  const light=new T.DirectionalLight(0xffffff,power);
  light.position.set(x,y,z);scene.add(light);
}
let object,span=1;
function draw(){renderer.render(scene,cam)}
function reset(){
  cam.position.set(-.63,.48,1).normalize().multiplyScalar(span*Math.max(2.05,2.3/cam.aspect));
  controls.target.set(0,0,0);controls.update();draw();
}
function resize(){const w=canvas.clientWidth,h=canvas.clientHeight;renderer.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix();reset()}
controls.addEventListener('change',draw);
window.addEventListener('resize',resize);resize();
document.querySelector('#reset').onclick=reset;
const data=window.pumpData;
const loader=new GLTFLoader();
let generation=0;
async function show(code){
  const id=++generation;
  const sample=data[code];
  const bytes=Uint8Array.from(atob(sample.glb),c=>c.charCodeAt(0));
  const {scene:group}=await loader.parseAsync(bytes.buffer,'');
  if(id!==generation)return;
  if(object){scene.remove(object);object.traverse(m=>{if(m.isMesh){m.geometry.dispose();m.material.dispose()}})}
  const box=new T.Box3().setFromObject(group);
  const dim=box.getSize(new T.Vector3());
  object=group; object.position.sub(box.getCenter(new T.Vector3()));scene.add(object);
  span=Math.max(dim.x,dim.y,dim.z);reset();
  document.querySelector('#size').textContent=sample.mm.join(' × ')+' мм';
  for(const b of document.querySelectorAll('[data-code]'))b.setAttribute('aria-pressed',b.dataset.code===code);
  window.result={code,mm:[dim.x,dim.z,dim.y].map(x=>x*1000),triangles:renderer.info.render.triangles};
}
for(const code of Object.keys(data)){
  const b=document.createElement('button'); b.textContent=code;b.dataset.code=code;
  b.onclick=()=>show(code);document.querySelector('nav').appendChild(b);
}
show(Object.keys(data)[0]);
