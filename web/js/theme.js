/* HomeLab Manager: the theme (Settings → Appearance), set before the page draws so it never flashes
   the other one. The saved choice comes from /api/brand; this is the last one this browser saw. */
"use strict";
try { const t = localStorage.getItem("homelabmgr-theme"); if (t && t !== "default") document.documentElement.dataset.theme = t; } catch {}
