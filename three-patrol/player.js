import * as THREE from 'three';

async function start() {
  const clip = JSON.parse(document.querySelector('#clip').textContent);
  const array = (key, Type) => new Type(Uint8Array.from(atob(clip[key]), ch => ch.charCodeAt(0)).buffer);
  const positions = array('positions', Int16Array);
  const corners = array('corners', Uint16Array);
  const uv = Float32Array.from(array('uv', Uint8Array), n => (n + .5) / 256);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera();
  camera.projectionMatrix.makePerspective(-320 / clip.fx, 320 / clip.fx, 200 / clip.fy, -200 / clip.fy, 1, 100);
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  const canvas = document.querySelector('canvas');
  const renderer = new THREE.WebGLRenderer({canvas, antialias:false, preserveDrawingBuffer:true});
  renderer.setSize(640,400,false);
  const loader = new THREE.TextureLoader();
  const [background, atlas] = await Promise.all([clip.plate,clip.atlas].map(src => loader.loadAsync(src)));
  for (const texture of [background,atlas]) {
    texture.magFilter = texture.minFilter = THREE.NearestFilter;
    texture.generateMipmaps = false;
  }
  background.colorSpace = THREE.SRGBColorSpace;
  scene.background = background;
  atlas.flipY = false;
  const geometry = new THREE.BufferGeometry();
  const points = new THREE.BufferAttribute(new Float32Array(corners.length*3),3);
  geometry.setAttribute('position', points);
  geometry.setAttribute('uv',new THREE.BufferAttribute(uv,2));
  geometry.setAttribute('gain',new THREE.BufferAttribute(array('gain',Float32Array),3));
  const material = new THREE.ShaderMaterial({
    uniforms:{atlas:{value:atlas}},
    vertexShader:`attribute vec3 gain; varying vec2 st; varying vec3 light;
      void main(){ st=uv; light=gain; gl_Position=projectionMatrix*vec4(position,1.); }`,
    fragmentShader:`uniform sampler2D atlas; varying vec2 st; varying vec3 light;
      void main(){ vec3 texel=floor(texture2D(atlas,st).rgb*31.+.5);
        vec3 shaded=clamp(floor(texel*light),min(texel,vec3(1.)),vec3(31.)); gl_FragColor=vec4(shaded*vec3(1./31.,2./63.,1./31.),1.); }`
  });
  const walker = new THREE.Mesh(geometry, material);
  walker.frustumCulled=false;
  scene.add(walker);
  let current=-1, time=0, previous=performance.now(), playing=!matchMedia('(prefers-reduced-motion: reduce)').matches;
  const scrub=document.querySelector('input'), toggle=document.querySelector('button'), clock=document.querySelector('output');
  scrub.max=clip.frames-1;
  function draw(frame) {
    if(frame===current)return;
    current=frame;
    for(let v=0;v<corners.length;v++) {
      const i=(frame*clip.verts+corners[v])*3;
      points.setXYZ(v,positions[i]/512,positions[i+1]/512,positions[i+2]/512);
    }
    points.needsUpdate=true;
    renderer.render(scene,camera);
    scrub.value=frame;
    clock.value=(frame*clip.duration/clip.frames).toFixed(1)+' / '+clip.duration.toFixed(1)+' s';
    canvas.dataset.frame=frame;
  }
  function sync(){toggle.textContent=playing?'Pause':'Play';}
  toggle.onclick=()=>{playing=!playing;previous=performance.now();sync();};
  scrub.oninput=()=>{playing=false;sync();time=Number(scrub.value)*clip.duration/clip.frames;draw(+scrub.value);};
  document.addEventListener('visibilitychange',()=>{previous=performance.now();});
  sync(); draw(0);
  renderer.setAnimationLoop(now=>{
    if(playing&&!document.hidden) {time=(time+Math.max(0,now-previous)/1000)%clip.duration;draw(Math.floor(time*clip.frames/clip.duration));}
    previous=now;
  });
}
start().catch(error=>{document.querySelector('output').value=error.message;console.error(error);});

