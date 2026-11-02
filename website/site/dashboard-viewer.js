/* Enlarge the same dashboard, preserving its camera, chart and playback state. */
import {t} from './i18n/runtime.mjs';
const copy = ['title', 'expand', 'close', 'zoom_in', 'fit'].map(key => t('viewer.' + key));
const figure = document.querySelector('.app-preview');
const frame = figure?.querySelector('#hero-demo-frame');
const caption = figure?.querySelector('.demo-caption');

if (figure && frame && caption && typeof HTMLDialogElement !== 'undefined'
    && typeof HTMLDialogElement.prototype.showModal === 'function') {
  const icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/></svg>';
  const expand = document.createElement('button');
  expand.type = 'button';
  expand.className = 'dashboard-expand';
  expand.setAttribute('aria-label', copy[1]);
  expand.title = copy[1];
  expand.setAttribute('aria-haspopup', 'dialog');
  expand.innerHTML = icon;
  caption.prepend(expand);
  frame.classList.add('dashboard-expandable');

  const dialog = document.createElement('dialog');
  dialog.className = 'dashboard-viewer';
  dialog.setAttribute('aria-label', copy[0]);
  const toolbar = document.createElement('div');
  toolbar.className = 'dashboard-viewer-toolbar';
  const title = document.createElement('span');
  title.className = 'dashboard-viewer-title';
  title.textContent = copy[0];
  const zoom = document.createElement('button');
  zoom.type = 'button';
  zoom.className = 'dashboard-viewer-action';
  zoom.textContent = copy[3];
  zoom.setAttribute('aria-pressed', 'false');
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'dashboard-viewer-action dashboard-viewer-close';
  close.textContent = copy[2];
  close.insertAdjacentHTML('beforeend', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>');
  toolbar.append(title, zoom, close);
  const viewport = document.createElement('div');
  viewport.className = 'dashboard-viewer-viewport';
  const stage = document.createElement('div');
  stage.className = 'dashboard-viewer-stage';
  viewport.append(stage);
  dialog.append(toolbar, viewport);
  document.body.append(dialog);

  let placeholder;
  let originFocus;
  let bodyOverflow;
  let rootOverflow;
  let touchStart;

  // Observers can receive an intermediate non-intersecting record while the
  // node changes parent. Consumers use this short-lived marker to ignore it.
  function reparent(destination, before = null) {
    figure.dataset.dashboardReparenting = 'true';
    destination.insertBefore(figure, before);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      delete figure.dataset.dashboardReparenting;
      figure.dispatchEvent(new Event('dashboardviewchange'));
    }));
  }

  function fit() {
    if (!dialog.open) return;
    const availableWidth = viewport.clientWidth - 32;
    const availableHeight = viewport.clientHeight - 32;
    // Keep the chart and controls together. The DOM keeps its original sizing
    // model; this width merely fits the original 4:3 recording plus caption.
    const captionHeight = Math.max(figure.querySelector('.demo-controls')?.offsetHeight || 46, 46);
    const fitWidth = Math.max(240, Math.min(1440, availableWidth, (availableHeight - captionHeight - 48) * 4 / 3));
    stage.style.setProperty('--dashboard-fit-width', `${fitWidth}px`);
  }

  function openViewer() {
    if (dialog.open) return;
    originFocus = expand;
    placeholder = document.createElement('div');
    placeholder.className = 'dashboard-viewer-placeholder';
    placeholder.style.height = `${figure.getBoundingClientRect().height}px`;
    figure.before(placeholder);
    bodyOverflow = document.body.style.overflow;
    rootOverflow = document.documentElement.style.overflow;
    document.body.style.overflow = 'hidden';
    document.documentElement.style.overflow = 'hidden';
    dialog.showModal();
    reparent(stage);
    fit();
    close.focus({preventScroll: true});
  }

  function restore() {
    if (!placeholder) return;
    reparent(placeholder.parentNode, placeholder);
    placeholder.remove();
    placeholder = null;
    dialog.classList.remove('is-zoomed');
    zoom.textContent = copy[3];
    zoom.setAttribute('aria-pressed', 'false');
    document.body.style.overflow = bodyOverflow;
    document.documentElement.style.overflow = rootOverflow;
    if (originFocus instanceof HTMLElement && originFocus.isConnected) originFocus.focus({preventScroll: true});
  }

  expand.addEventListener('click', () => dialog.open ? dialog.close() : openViewer());
  frame.addEventListener('click', event => {
    if (!dialog.open && !event.target.closest('button, a, input, select, textarea, [contenteditable]')) openViewer();
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', restore);
  dialog.addEventListener('pointerdown', event => { touchStart = event.target === dialog; });
  dialog.addEventListener('click', event => {
    if (touchStart && event.target === dialog) dialog.close();
    touchStart = false;
  });
  dialog.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    const controls = [...dialog.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
      .filter(element => !element.disabled && !element.hidden && element.getClientRects().length);
    const first = controls[0], last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  zoom.addEventListener('click', () => {
    const zoomed = dialog.classList.toggle('is-zoomed');
    zoom.textContent = copy[zoomed ? 4 : 3];
    zoom.setAttribute('aria-pressed', String(zoomed));
    viewport.scrollTo({left: 0, top: 0});
    if (!zoomed) fit();
  });
  new ResizeObserver(fit).observe(viewport);
  window.addEventListener('pagehide', () => { if (dialog.open) dialog.close(); });
}
