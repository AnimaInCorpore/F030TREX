import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';

const $ = s => document.querySelector(s);
const vec = (x=0,y=0,z=0) => new T.Vector3(x,y,z);
const duration = 16, period = 9.6, stride = 8.5;
const canvas = $('canvas');
const capture = location.hash === '#capture';
const renderer = new T.WebGLRenderer({canvas, antialias:true, preserveDrawingBuffer:capture});
renderer.setSize(1920,1080,false);
const scene = new T.Scene();
const camera = new T.PerspectiveCamera(29,16/9,.2,550);
scene.fog = new T.FogExp2(0xadc2d2,.0052);
const time = {value:0};
const feet = Array.from({length:8},()=>vec());
const centres = [vec(),vec()];
const light = new T.DirectionalLight(0xffe6c8,2.7);
light.position.set(-6,4,-3);
scene.add(light, new T.HemisphereLight(0xc3deff,0x829cb9,1.52));
const rim = new T.DirectionalLight(0xabc8ed,.74);
rim.position.set(1,2,-3);
scene.add(rim);

function glacier(plate) {
  // Distant matte and a perspective snow surface. Use the same horizon for
  // both, with a shallower skyline than the original 8:5 patrol view.
  const background = new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
    depthWrite:false, depthTest:false, uniforms:{plate:{value:plate}, t:time},
    vertexShader:`varying vec2 v;
      void main(){v=uv; gl_Position=vec4(position.xy,1.,1.);}`,
    fragmentShader:`uniform sampler2D plate; uniform float t; varying vec2 v;
      void main(){
        float y=v.y-.258;
        vec2 st=vec2(.02+v.x*.96, .246+y*1.52-.82*max(0.,y-.214));
        st.x += .00048*t*smoothstep(.15,.43,y);
        vec3 c=texture2D(plate,clamp(st,0.,1.)).rgb;
        float l=dot(c,vec3(.21,.72,.07));
        c=mix(c,vec3(l),.45)*vec3(1.,.992,1.);
        c+=vec3(.09,.065,.037)*smoothstep(.65,.97,l);
        c-=.09*smoothstep(.38,.86,v.y);
        gl_FragColor=vec4(c,1.);
      }`
  }));
  background.frustumCulled=false;
  background.renderOrder=-10;
  scene.add(background);
  const snow = new T.Mesh(new T.PlaneGeometry(800,800), new T.ShaderMaterial({
    uniforms:{plate:{value:plate}, t:time, feet:{value:feet}, roots:{value:centres}},
    vertexShader:`varying vec3 world;
      void main(){world=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);}`,
    fragmentShader:`varying vec3 world; uniform sampler2D plate; uniform float t;
      uniform vec3 feet[8], roots[2];
      float field(vec2 p){
        vec2 q=fract(p);
        vec2 uv=1.-abs(q*2.-1.);
        return texture2D(plate,vec2(.015+.97*uv.x,.008+.225*uv.y)).g;
      }
      void main(){
        vec2 p=world.xz;
        float d=distance(world,cameraPosition);
        float a=field((p+vec2(12.,7.))/vec2(53.,35.));
        float b=field((p+vec2(.23*p.y,0.))/vec2(13.,6.));
        float frost=(a-.75)*.95+(b-.75)*.45;
        vec3 c=mix(vec3(.413,.51,.594),vec3(.79,.834,.871),smoothstep(20.,195.,d));
        c+=frost*mix(1.,.23,smoothstep(20.,115.,d));
        float shade=0.;
        for(int i=0;i<2;i++){
          vec2 offset=(p-roots[i].xz-vec2(4.,1.))/vec2(11.,8.);
          shade+=.29*exp(-dot(offset,offset));
        }
        for(int i=0;i<8;i++){
          float r=length(feet[i].xz-p);
          shade+=.32*exp(-.10*r*r)*exp(-max(0.,feet[i].y)*1.4);
        }
        c*=1.-min(.62,shade);
        float drift=field(p*vec2(.015,.051)+vec2(.08*t,.03));
        c+=.07*smoothstep(.74,.87,drift);
        gl_FragColor=vec4(c,1.);
      }`
  }));
  snow.rotation.x=-Math.PI*.5;
  scene.add(snow);
}

// Feathered, camera-facing streaks and a short local red reflection.
function glow(streak) {
  const geo=new T.PlaneGeometry(1,1);
  const m=new T.ShaderMaterial({
    transparent:true, depthWrite:false, blending:T.AdditiveBlending,
    uniforms:{power:{value:0}, streak:{value:streak}},
    vertexShader:`varying vec2 v;
      void main(){v=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`uniform bool streak; uniform float power; varying vec2 v;
      void main(){
        float r=streak?abs(v.y):length(v);
        float a=streak?smoothstep(0.,.26,1.-abs(v.x)):1.;
        float halo=exp(-4.*r*r)*.34+exp(-23.*r*r)*.6;
        vec3 c=vec3(1.,.065,.022)*halo+vec3(1.,.65,.45)*exp(-310.*r*r);
        gl_FragColor=vec4(c,a*power);
      }`
  });
  const mesh=new T.Mesh(geo,m);
  scene.add(mesh);
  return mesh;
}
function walker(gltf,index) {
  const root=gltf.scene.clone(true);
  scene.add(root);
  const clip=gltf.animations[0], mixer=new T.AnimationMixer(root);
  mixer.clipAction(clip).play();
  const far=index===1;
  const heading=far?-.47:-.515;
  root.rotation.y=heading;
  const advance=vec(Math.sin(heading),0,Math.cos(heading));
  const start=far?vec(-20,-.11,-136):vec(15,-.11,-65);
  const pads=['LeftFront','RightFront','LeftBack','RightBack'].map((limb,k)=>({
    node:root.getObjectByName(limb+'FootDamp'),
    pivot:vec(k%2?-2.07:2.07,0,k<2?4.93:-5.18)
  }));
  const flashes=far?[1.32,1.78,5.63,8.52,8.96,12.41,14.61]:[2.62,3.04,5.68,6.12,9.97,10.36,12.38,14.89];
  const flash=glow(false), bolt=glow(true), red=new T.PointLight(0xff240d,0,9);
  scene.add(red);
  const barrels=['LeftGun','RightGun'].map(n=>root.getObjectByName(n));
  const phase=far?.56:.13;
  return t=>{
    const f=(t/period+phase)%1;
    mixer.setTime(f*clip.duration);
    const centre=centres[index].copy(start).addScaledVector(advance,(t-duration/2)*stride/period);
    root.position.copy(centre);
    root.updateMatrixWorld(true);
    pads.forEach(({node,pivot},k)=>feet[index*4+k].copy(pivot).applyMatrix4(node.matrixWorld));
    const i=flashes.findLastIndex(at=>at<=t);
    const age=t-flashes[i];
    bolt.visible=i>=0 && age<.36;
    flash.visible=i>=0 && age<.205;
    red.intensity=0;
    if(!bolt.visible) return;
    const origin=vec(i%2?-.87:.87,14.77,17.57).applyMatrix4(barrels[i%2].matrixWorld);
    const aim=vec(-.84,.045+.022*Math.sin(i),.55).normalize();
    const intensity=Math.exp(-age*15);
    red.position.copy(origin).addScaledVector(aim,.45);
    red.intensity=intensity*170;
    flash.position.copy(origin).addScaledVector(aim,.35);
    flash.quaternion.copy(camera.quaternion);
    flash.scale.set(6,4.7,1);
    flash.material.uniforms.power.value=2.2*intensity;
    const speed=far?215:169;
    const head=age*speed+1, tail=Math.max(0,head-10.5);
    bolt.position.copy(origin).addScaledVector(aim,(head+tail)/2);
    const side=vec().crossVectors(camera.position.clone().sub(bolt.position),aim).normalize();
    bolt.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(aim,side,vec().crossVectors(aim,side)));
    bolt.scale.set(head-tail,1.32,1);
    bolt.material.uniforms.power.value=1.28;
  };
}
// Bake the high-detail shell from this shot's two viewing directions.
// The live renderer still projects, shades and sorts every low-detail face.
function bake(gltf) {
  const close=new T.Scene(), mesh=gltf.scene;
  close.add(mesh,light,rim,...scene.children.filter(o=>o.isHemisphereLight));
  close.background=new T.Color(0xff00ff);
  for(const node of mesh.children){
    node.position.set(0,0,0);
    node.quaternion.identity();
  }
  renderer.setSize(768,768,false);
  window.page=(far,head)=>{
    mesh.children.forEach(node=>{
      node.visible=head?['Head','Neck1','RightGun','LeftGun','RightSecGun','LeftSecGun'].includes(node.name):['Spine','Hips'].includes(node.name);
    });
    const half=head?5:9.5;
    const lens=new T.OrthographicCamera(-half,half,half,-half,.1,120);
    const target=head?vec(0,16.3,12.4):vec(0,16.9,0);
    const yaw=far?.62:.30, pitch=far?.13:.26;
    lens.position.copy(target).addScaledVector(vec(Math.sin(yaw),-Math.tan(pitch),Math.cos(yaw)),60);
    lens.lookAt(target);
    renderer.render(close,lens);
    return canvas.toDataURL();
  };
}

async function start() {
  const bytes=Uint8Array.from(atob($('#model').textContent),s=>s.charCodeAt(0));
  const [gltf,plate]=await Promise.all([
    new GLTFLoader().parseAsync(bytes.buffer,''),
    new T.TextureLoader().loadAsync('data:image/png;base64,'+$('#sky').textContent)
  ]);
  glacier(plate);
  gltf.scene.traverse(o=>{
    if(!o.isMesh) return;
    o.material.map.anisotropy=4;
    o.material.metalness=.12;
    o.material.roughness=.69;
  });
  if(location.hash==='#bake') return bake(gltf);
  const actors=[walker(gltf,0),walker(gltf,1)];
  function draw(t) {
    time.value=t;
    camera.position.set(-.33*(t-8),2.72,-.38*(t-8));
    camera.rotation.x=.122;
    camera.updateMatrixWorld();
    actors.forEach(update=>update(t));
    renderer.render(scene,camera);
  }
  $('#status').remove();
  draw(0);
  if(capture){ window.draw=draw; return; }
  let position=0, last=performance.now(), running=true, timer;
  const slider=$('input');
  function show(){
    document.body.classList.remove('hide');
    clearTimeout(timer);
    if(running) timer=setTimeout(()=>document.body.classList.add('hide'),2100);
  }
  function toggle(){
    running=!running;
    $('#play').textContent=running?'Pause':'Play';
    if(running) document.activeElement.blur();
    show();
  }
  function seek(t){
    position=t;
    slider.value=t/duration;
    $('output').textContent=t.toFixed(1)+' / '+duration+' s';
    draw(t);
  }
  slider.oninput=()=>{ if(running) toggle(); seek(+slider.value*duration); };
  $('#play').onclick=canvas.onclick=toggle;
  $('#full').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();
  window.onpointermove=show;
  window.onkeydown=e=>{
    if(e.code==='Space' && e.target.tagName!=='BUTTON'){ e.preventDefault();toggle(); }
  };
  function loop(now){
    if(running) seek((position+Math.min(.1,(now-last)/1000))%duration);
    last=now;
    requestAnimationFrame(loop);
  }
  show();
  requestAnimationFrame(loop);
}
start().catch(e=>{console.error(e);$('#status').textContent='Scene unavailable · '+e.message;});
