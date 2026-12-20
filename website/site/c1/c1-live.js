// C1 production runtime. Language comes from the URL (root auto-detection is inline in <head>);
// playback is app.js and the camera demo is demo/demo.js. This file keeps only the approved
// heading/annotation clearance from c1-selected.js and brings the demo stage into view on start.
// It never starts the camera.
(() => {
  const heroBody = document.querySelector('.hero-body');
  const heading = document.querySelector('h1');
  const note = document.querySelector('.annot-text');

  // Keep translated headings clear of both the handwritten note and its visible arrow.
  function clearAnnotation() {
    if (!heroBody || !heading || !note || !document.createRange) return;
    heroBody.style.setProperty('--clear', '0px');
    const range = document.createRange();
    range.selectNodeContents(heading);
    const head = range.getBoundingClientRect();
    const boxes = [note, ...note.parentElement.querySelectorAll('svg')]
      .map(element => element.getBoundingClientRect());
    const bodyTop = heroBody.getBoundingClientRect().top;
    const paddingTop = parseFloat(getComputedStyle(heroBody).paddingTop) || 0;
    const overlap = Math.max(0, ...boxes.map(box => {
      const apart = box.right <= head.left || box.left >= head.right || box.width === 0;
      if (apart || box.bottom + 20 <= head.top) return 0;
      // Set a padding floor, rather than just adding the text-box overlap:
      // flex-end alignment can otherwise consume that addition as spare space.
      return Math.ceil(box.bottom + 20 - bodyTop - paddingTop);
    }));
    if (overlap > 0) heroBody.style.setProperty('--clear', `${overlap}px`);
  }
  let frame = 0;
  const scheduleClear = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(clearAnnotation); };
  addEventListener('resize', scheduleClear);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(scheduleClear);
  clearAnnotation();

  // The hero action starts the existing demo (demo.js owns permission, recovery and stop).
  // Starting from the hero scrolls the same stage into view; stopping does not move the page.
  const start = document.getElementById('demo-start');
  const stage = document.getElementById('hero-demo-frame');
  if (start && stage) {
    start.addEventListener('click', () => {
      if (stage.closest('figure')?.classList.contains('demo-active')) return;
      const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
      stage.scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' });
    }, { capture: true });
  }
})();
