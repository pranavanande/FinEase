/* FinEase hero: a glossy, iridescent ribbon that flows continuously (WebGL fragment shader).
   It leans slightly towards the pointer. A static gradient stands in when WebGL is unavailable
   or the user has "reduce motion" on; the animation pauses when the hero is off screen. */
(function () {
  "use strict";
  var canvas = document.getElementById("ribbon");
  if (!canvas) return;
  var host = canvas.parentElement;
  var asBackground = canvas.hasAttribute("data-background");   // app pages: fixed, dimmed, behind content
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var gl = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: false, alpha: false });
  if (!gl) { host.classList.add("ribbon-fallback"); return; }

  var VERT = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
  var FRAG = [
    "precision highp float;",
    "uniform vec2 R; uniform float T; uniform vec2 M;",
    "float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}",
    "float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);",
    "  return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}",
    "float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*n(p);p=p*2.03+vec2(1.7,9.2);a*=.5;}return v;}",
    // one ribbon: returns colour contribution; c = centre-line offset, w = half-width
    "vec3 band(vec2 p, float y, float w, float phase){",
    "  float d=(p.y-y)/w;",                                   // -1..1 across the ribbon
    "  float ad=abs(d);",
    "  float body=1.-smoothstep(.9,1.,ad);",
    "  float shade=cos(clamp(d,-1.,1.)*1.5708);",            // rounded, tube-like shading
    "  vec3 deep=vec3(.02,.07,.22), blue=vec3(.07,.36,.80), violet=vec3(.16,.68,.62);",
    "  vec3 col=mix(deep,blue,smoothstep(-.9,.4,d));",
    "  col=mix(col,violet,smoothstep(.15,.95,d)*.85);",
    "  col*=.45+.75*shade;",
    "  float rim=smoothstep(.55,.98,ad)*body;",                // iridescent edge
    "  vec3 iri=.5+.5*cos(6.2831*(vec3(.02,.12,.28)+d*.35+phase+p.x*.18));",
    "  iri=mix(iri,vec3(.25,.85,.78),.45);",
    "  col+=rim*iri*1.15;",
    "  float spec=exp(-pow((d+.4)*7.,2.));",                 // glossy highlight streak
    "  col+=spec*vec3(.82,.95,.96)*.55;",
    "  vec3 glow=vec3(.05,.30,.55)*exp(-max(ad-1.,0.)*6.)*.22;", // soft halo outside
    "  return col*body+glow*(1.-body);",
    "}",
    "void main(){",
    "  vec2 uv=(gl_FragCoord.xy-.5*R)/R.y;",
    "  float t=T*.16;",
    "  vec2 m=(M-.5)*vec2(R.x/R.y,1.);",
    "  vec2 p=uv;",
    "  p+=.11*vec2(fbm(p*1.3+vec2(t*.6,-t*.4))-.5, fbm(p*1.3+vec2(4.,t*.5))-.5);",   // liquid warp
    "  p+= (m-p)*.05*exp(-dot(m-p,m-p)*3.);",                                       // lean to pointer
    // main sweep: lower-left to right
    "  float y1=-.05+.32*sin(p.x*1.45+t*2.)+.10*sin(p.x*3.2-t*1.3)-.10*p.x;",
    "  float w1=.17+.07*sin(p.x*1.7+t*1.6);",
    "  vec3 c1=band(p,y1,w1,t*.25);",
    // second fold: steep, crossing from the top left
    "  vec2 q=vec2(p.y,-p.x);",
    "  float y2=.55+.22*sin(q.x*1.9-t*1.7)+.55*q.x;",
    "  float w2=.10+.05*sin(q.x*2.4+t*2.1);",
    "  vec3 c2=band(q,y2,w2,t*.3+.4);",
    "  vec3 col=c1+c2*.85;",
    "  col=col/(1.+col*.55);",                                // gentle tone-map
    "  col*=smoothstep(1.35,.35,length(uv*vec2(.8,1.)));",    // vignette
    "  gl_FragColor=vec4(pow(col,vec3(.92)),1.);",
    "}"
  ].join("\n");

  function shader(type, src) {
    var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) { throw new Error(gl.getShaderInfoLog(s)); }
    return s;
  }
  var prog;
  try {
    prog = gl.createProgram();
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  } catch (e) {
    console.warn("Ribbon shader unavailable:", e); host.classList.add("ribbon-fallback"); return;
  }
  gl.useProgram(prog);
  var buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  var loc = gl.getAttribLocation(prog, "a");
  gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  var uR = gl.getUniformLocation(prog, "R"), uT = gl.getUniformLocation(prog, "T"), uM = gl.getUniformLocation(prog, "M");

  var SCALE = asBackground ? 0.5 : 0.8;  // render below full resolution: the ribbon is soft anyway
  function resize() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2) * SCALE;
    var w = Math.max(1, Math.round(host.clientWidth * dpr)), h = Math.max(1, Math.round(host.clientHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
  }
  window.addEventListener("resize", resize);

  var mouse = { x: .5, y: .5, tx: .5, ty: .5 };
  (asBackground ? window : host).addEventListener("pointermove", function (e) {
    var b = host.getBoundingClientRect();
    mouse.tx = (e.clientX - b.left) / b.width; mouse.ty = 1 - (e.clientY - b.top) / b.height;
  }, { passive: true });

  var visible = true, start = performance.now(), offset = 4.0;
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (es) { visible = es[0].isIntersecting; if (visible) loop(); }).observe(host);
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) loop(); });

  var raf = 0;
  function draw(now) {
    resize();
    mouse.x += (mouse.tx - mouse.x) * .04; mouse.y += (mouse.ty - mouse.y) * .04;
    gl.uniform2f(uR, canvas.width, canvas.height);
    gl.uniform1f(uT, offset + (now - start) / 1000);
    gl.uniform2f(uM, mouse.x, mouse.y);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  function loop() {
    if (raf) return;
    raf = requestAnimationFrame(function step(now) {
      raf = 0;
      if (!visible || document.hidden) return;
      draw(now);
      raf = requestAnimationFrame(step);
    });
  }
  host.classList.add("ribbon-ready");
  if (reduce) { draw(performance.now()); } else { loop(); }
})();
