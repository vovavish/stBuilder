import {Engine,Scene,Vector3,ArcRotateCamera,HemisphericLight,SceneLoader,DirectionalLight,Color4} from '@babylonjs/core';
import '@babylonjs/loaders/glTF';
const engine=new Engine(document.querySelector('canvas'),true,{preserveDrawingBuffer:true});
const scene=new Scene(engine);
scene.clearColor=new Color4(.92,.94,.96,1);
scene.useRightHandedSystem=true;
new HemisphericLight('sky',new Vector3(0,1,0),scene).intensity=1.2;
new DirectionalLight('key',new Vector3(1,-2,-1),scene).intensity=2;
const cam=new ArcRotateCamera('camera',2.2,1.09,2,Vector3.Zero(),scene);
async function open(){
  const res=await SceneLoader.ImportMeshAsync(null,'','data:;base64,'+window.sample.glb,scene,null,'.glb');
  const meshes=res.meshes.filter(m=>m.getTotalVertices()>0);
  for(const m of meshes)m.computeWorldMatrix(true);
  const {min,max}=scene.getWorldExtends(m=>m.getTotalVertices()>0);
  const size=max.subtract(min);
  cam.target=min.add(max).scale(.5);cam.radius=size.x*1.42;cam.minZ=.001;
  await scene.whenReadyAsync();scene.render();
  window.result={mm:[size.x,size.z,size.y].map(x=>x*1000),triangles:meshes.reduce((s,m)=>s+m.getTotalIndices()/3,0)};
}
open();
