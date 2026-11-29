/* FinEase background effect: drifting dots joined by lines that move away from the pointer,
   with a glowing pointer. One fixed canvas behind the page; no libraries.
   Off when the user has "reduce motion" switched on; paused while the tab is hidden. */
(function () {
  "use strict";
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.FX = { reduce: reduce };
  if (reduce) return;

  var cv = document.createElement("canvas");
  cv.className = "fx-net";
  cv.setAttribute("aria-hidden", "true");
  document.body.insertBefore(cv, document.body.firstChild);
  var ctx = cv.getContext("2d");

  var DOT = "rgba(96,165,250,0.85)";            // blue
  var LINE = "96,165,250";
  var GLOW = "34,211,238";                      // cyan
  var LINK = 120, RANGE = 140, PUSH = 1.3;
  var W = 0, H = 0, dpr = 1, dots = [], running = true;
  var mouse = { x: -9999, y: -9999, on: false, gx: -9999, gy: -9999 };

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth; H = window.innerHeight;
    cv.width = W * dpr; cv.height = H * dpr;
    cv.style.width = W + "px"; cv.style.height = H + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var target = Math.round(Math.min(120, Math.max(40, (W * H) / 15000)));
    while (dots.length < target) dots.push(newDot());
    if (dots.length > target) dots.length = target;
  }
  function newDot() {
    return { x: Math.random() * W, y: Math.random() * H, vx: (Math.random() - 0.5) * 0.35,
             vy: (Math.random() - 0.5) * 0.35, r: 1 + Math.random() * 1.6 };
  }

  window.addEventListener("resize", resize);
  window.addEventListener("pointermove", function (e) { mouse.x = e.clientX; mouse.y = e.clientY; mouse.on = true; }, { passive: true });
  window.addEventListener("pointerdown", function (e) { mouse.x = e.clientX; mouse.y = e.clientY; mouse.on = true; }, { passive: true });
  document.addEventListener("pointerleave", function () { mouse.on = false; });
  window.addEventListener("blur", function () { mouse.on = false; });
  document.addEventListener("visibilitychange", function () {
    running = !document.hidden;
    if (running) requestAnimationFrame(frame);
  });

  function frame() {
    if (!running) return;
    ctx.clearRect(0, 0, W, H);

    // glow follows the pointer with a little lag
    if (mouse.on) {
      if (mouse.gx < -9000) { mouse.gx = mouse.x; mouse.gy = mouse.y; }
      mouse.gx += (mouse.x - mouse.gx) * 0.18; mouse.gy += (mouse.y - mouse.gy) * 0.18;
    }

    for (var i = 0; i < dots.length; i++) {
      var d = dots[i];
      if (mouse.on) {
        var dx = d.x - mouse.x, dy = d.y - mouse.y, dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < RANGE && dist > 0.1) {
          var f = (1 - dist / RANGE) * PUSH * 0.32;
          d.vx += (dx / dist) * f; d.vy += (dy / dist) * f;
        }
      }
      d.vx *= 0.965; d.vy *= 0.965;
      d.vx += (Math.random() - 0.5) * 0.018; d.vy += (Math.random() - 0.5) * 0.018;
      d.x += d.vx; d.y += d.vy;
      if (d.x < 0) { d.x = 0; d.vx = Math.abs(d.vx); } else if (d.x > W) { d.x = W; d.vx = -Math.abs(d.vx); }
      if (d.y < 0) { d.y = 0; d.vy = Math.abs(d.vy); } else if (d.y > H) { d.y = H; d.vy = -Math.abs(d.vy); }
    }

    ctx.lineWidth = 0.8;
    for (var a = 0; a < dots.length; a++) {
      for (var b = a + 1; b < dots.length; b++) {
        var p = dots[a], q = dots[b], ddx = p.x - q.x, ddy = p.y - q.y;
        if (Math.abs(ddx) > LINK || Math.abs(ddy) > LINK) continue;
        var dd = Math.sqrt(ddx * ddx + ddy * ddy);
        if (dd < LINK) {
          ctx.strokeStyle = "rgba(" + LINE + "," + ((1 - dd / LINK) * 0.35).toFixed(3) + ")";
          ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.stroke();
        }
      }
    }

    if (mouse.on) {
      var gx = mouse.gx, gy = mouse.gy;
      for (var k = 0; k < dots.length; k++) {
        var m = dots[k], md = Math.hypot(m.x - gx, m.y - gy);
        if (md < RANGE * 1.4) {
          ctx.strokeStyle = "rgba(" + GLOW + "," + ((1 - md / (RANGE * 1.4)) * 0.7).toFixed(3) + ")";
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(m.x, m.y); ctx.lineTo(gx, gy); ctx.stroke();
        }
      }
      var halo = ctx.createRadialGradient(gx, gy, 0, gx, gy, 130);
      halo.addColorStop(0, "rgba(" + GLOW + ",0.22)");
      halo.addColorStop(1, "rgba(" + GLOW + ",0)");
      ctx.fillStyle = halo;
      ctx.beginPath(); ctx.arc(gx, gy, 130, 0, Math.PI * 2); ctx.fill();
    }

    ctx.fillStyle = DOT;
    for (var n = 0; n < dots.length; n++) {
      ctx.beginPath(); ctx.arc(dots[n].x, dots[n].y, dots[n].r, 0, Math.PI * 2); ctx.fill();
    }

    if (mouse.on) {
      ctx.save();
      ctx.shadowColor = "rgba(" + GLOW + ",0.9)"; ctx.shadowBlur = 16;
      ctx.strokeStyle = "rgba(" + GLOW + ",0.9)"; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(mouse.gx, mouse.gy, 10, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = "rgba(" + GLOW + ",1)";
      ctx.beginPath(); ctx.arc(mouse.gx, mouse.gy, 3.2, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
    requestAnimationFrame(frame);
  }

  resize();
  requestAnimationFrame(frame);
})();
