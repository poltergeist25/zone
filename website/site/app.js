"use strict";
import {t} from './i18n/runtime.mjs';

// Language links remain native navigation, including with JavaScript disabled.
// Close the small footer menu like a regular desktop menu.
for(const picker of document.querySelectorAll('.language-picker')){
  document.addEventListener('click',event=>{if(!picker.contains(event.target))picker.open=false;});
  picker.addEventListener('keydown',event=>{if(event.key==='Escape'){picker.open=false;picker.querySelector('summary').focus();}});
}

// Prerecorded playback stays local. The opt-in camera demo has its own lifecycle.
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
for (const video of document.querySelectorAll("video")) {
  const figure = video.closest("figure");
  if (!figure || video.id === "demo-camera") continue;
  const toggle = figure.querySelector(".film-toggle");
  const status = figure.querySelector(".video-status");
  const mediaName = video.dataset.mediaName || "film";
  if (!toggle) continue;
  let inView = false;
  let userPaused = false;
  let userStarted = false;
  let failed = false;
  video.muted = true;
  toggle.hidden = false;
  const syncButton = () => {
    if (figure.classList.contains("demo-active")) return;
    toggle.classList.toggle("is-playing", !video.paused);
    toggle.setAttribute("aria-label", t(`playback.${video.paused ? 'play' : 'pause'}_${mediaName === 'demo' ? 'demo' : 'film'}`));
  };
  const updatePlayback = () => {
    const allowed = (inView || figure.closest('dialog[open]')) && !document.hidden && !userPaused && !failed && !figure.classList.contains("demo-active")
      && (!reducedMotion.matches || userStarted);
    if (allowed) video.play().catch(syncButton);
    else video.pause();
  };
  toggle.addEventListener("click", () => {
    if (figure.classList.contains("demo-active")) return;
    userPaused = !video.paused;
    userStarted = !userPaused;
    updatePlayback();
  });
  video.addEventListener("play", syncButton);
  video.addEventListener("pause", syncButton);
  const showMissingVideo = () => {
    failed = true;
    toggle.hidden = true;
    if (status) {
      status.textContent = t(`playback.missing_${mediaName === 'demo' ? 'demo' : 'film'}`);
      status.hidden = false;
    }
  };
  video.addEventListener("error", showMissingVideo);
  video.querySelector("source")?.addEventListener("error", showMissingVideo);
  document.addEventListener("visibilitychange", updatePlayback);
  figure.addEventListener("demostatechange", updatePlayback);
  figure.addEventListener("dashboardviewchange", updatePlayback);
  reducedMotion.addEventListener("change", () => {
    userStarted = false;
    updatePlayback();
  });
  new IntersectionObserver(([entry]) => {
    inView = entry.isIntersecting;
    updatePlayback();
  }, { threshold: 0.15 }).observe(video);
}
