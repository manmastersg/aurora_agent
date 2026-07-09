# UI Change Guide — Aurora (Chainlit)

## Overview

The Aurora app is built on Chainlit with a custom frontend build. There are **two build directories** that need to be updated for any UI change:

| Priority      | Path                              | Purpose                                                  |
| ------------- | --------------------------------- | -------------------------------------------------------- |
| **Primary**   | `frontend/dist/`                  | Dev build — this is what `build_dir` in config points to |
| **Secondary** | `backend/chainlit/frontend/dist/` | Packaged build — sometimes served depending on config    |

When changing assets (favicon, logos, theme), update **both** directories.

---

## 1. Favicon

### Files to replace

- `frontend/dist/favicon.svg`
- `backend/chainlit/frontend/dist/favicon.svg`

### How to create a favicon SVG

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <!-- Your design here -->
  <rect width="32" height="32" rx="4" fill="#3b82f6"/>
  <text x="16" y="22" text-anchor="middle" font-family="sans-serif" font-size="18" fill="white" font-weight="bold">A</text>
</svg>
```

- Keep it simple — 32×32 viewBox works well
- Use a monogram or minimal icon
- Dark background with light letter works on tab bars

### Browser cache

Favicons are aggressively cached. After updating:

1. Do a **hard refresh**: Ctrl+F5 (Windows/Linux) or Cmd+Shift+R (Mac)
2. Or open DevTools → Network tab → check **"Disable cache"** → reload
3. Or open the favicon directly in a new tab to force re-download

---

## 2. Logos

### Files to replace

- `frontend/dist/logo_light.svg`
- `frontend/dist/logo_dark.svg`
- `backend/chainlit/frontend/dist/logo_light.svg`
- `backend/chainlit/frontend/dist/logo_dark.svg`

### To hide the logo (blank placeholder)

Use an empty SVG:

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>
```

This renders as a 0×0 invisible element while satisfying Chainlit's image loading.

### To replace with a custom logo

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 60">
  <text x="0" y="36" font-family="Inter, sans-serif" font-size="24" font-weight="600" fill="currentColor">Aurora</text>
</svg>
```

- `light` variant = visible on dark backgrounds, `dark` variant = visible on light backgrounds
- Use `currentColor` for the fill so it adapts to the theme
- Chainlit renders logos inside the sidebar header

### CSS backup (hides logo even if SVGs aren't loaded)

File: `backend/public/custom.css`

```css
/* Hides the logo image element */
a[href='/'] img,
header img,
.MuiToolbar-root img {
  display: none !important;
}
```

---

## 3. Theme Colors (theme.json)

### File

`backend/public/theme.json`

Chainlit uses **CSS custom properties** injected before the UI renders. All values are **HSL** with `%` signs — missing `%` causes the browser to silently fall back to Chainlit defaults (brown).

### Structure

```json
{
  "light": {
    "primary": "hsl(215 30% 35%)",
    "background": "hsl(210 20% 98%)",
    "muted": "hsl(215 15% 88%)",
    "border": "hsl(215 12% 78%)",
    "sidebar_bg": "hsl(210 15% 94%)",
    "sidebar_text": "hsl(215 25% 25%)",
    "sidebar_selected_bg": "hsl(215 25% 85%)",
    "error": "hsl(0 60% 50%)",
    "success": "hsl(150 40% 45%)",
    "warning": "hsl(35 60% 50%)",
    "chat_bg": "hsl(210 20% 98%)",
    "chat_text": "hsl(215 30% 15%)",
    "chat_user_bg": "hsl(215 15% 88%)",
    "chat_user_text": "hsl(215 30% 15%)",
    "chat_assistant_bg": "hsl(210 15% 94%)",
    "chat_assistant_text": "hsl(215 30% 15%)",
    "input_bg": "hsl(210 20% 98%)",
    "input_text": "hsl(215 30% 15%)"
  },
  "dark": {
    "primary": "hsl(215 35% 55%)",
    "background": "hsl(220 15% 10%)",
    "muted": "hsl(220 12% 22%)",
    "border": "hsl(220 12% 22%)",
    "sidebar_bg": "hsl(220 18% 12%)",
    "sidebar_text": "hsl(215 15% 75%)",
    "sidebar_selected_bg": "hsl(215 20% 25%)",
    "error": "hsl(0 50% 50%)",
    "success": "hsl(150 40% 45%)",
    "warning": "hsl(35 50% 50%)",
    "chat_bg": "hsl(220 15% 10%)",
    "chat_text": "hsl(215 15% 80%)",
    "chat_user_bg": "hsl(220 12% 22%)",
    "chat_user_text": "hsl(215 15% 80%)",
    "chat_assistant_bg": "hsl(220 18% 15%)",
    "chat_assistant_text": "hsl(215 15% 80%)",
    "input_bg": "hsl(220 15% 14%)",
    "input_text": "hsl(215 15% 80%)"
  }
}
```

### Color palette reference (HSL)

| Color family      | Hue range | Use                       |
| ----------------- | --------- | ------------------------- |
| Blue-gray (slate) | 210–225   | Primary backgrounds, text |
| Cool gray         | 215–220   | Muted surfaces, borders   |
| Red               | 0         | Errors                    |
| Green             | 150       | Success                   |
| Amber             | 35        | Warnings                  |

### ⚠️ Gotchas

1. **Every value MUST include `%`** — `hsl(215 30% 35%)` works, `hsl(215 30 35)` silently falls back to brown defaults
2. **No hex values** — Chainlit's theme parser only handles `hsl()` strings
3. **Restart the app** to pick up changes (Chainlit reads `theme.json` at startup)
4. Check the server logs for `GET /public/theme.json → 200` to confirm it's being served

---

## 4. App Name & Branding Text

### File

`.chainlit/config.toml`

| Key                      | Value                 | Effect                                   |
| ------------------------ | --------------------- | ---------------------------------------- |
| `name`                   | `"Aurora"`            | Sets browser tab title and header text   |
| `hide_logo`              | `true`                | Hides the default Chainlit infinity logo |
| `hide_chainlit_branding` | `true`                | Removes "Made with Chainlit" footer      |
| `custom_css`             | `"public/custom.css"` | Extra CSS file for overrides             |

---

## 5. Custom CSS Overrides

### File

`backend/public/custom.css`

Use this for any visual tweaks that theme.json can't handle:

- Hiding DOM elements (`display: none !important`)
- Adjusting spacing or layout
- Changing fonts
- Animation overrides

Example:

```css
/* Hide the sidebar logo entirely */
a[href='/'] img[alt='Logo'] {
  display: none !important;
}

/* Remove the "Aurora" header text if desired */
header .MuiTypography-h6 {
  display: none !important;
}
```

---

## 6. Verifying Changes

After making changes and restarting:

1. **Open DevTools** → Network tab → filter by the asset name (`favicon`, `theme.json`, `logo`)
2. Confirm the server returns **200** status for each
3. For favicon: look at the browser tab — does the icon match the SVG you wrote?
4. For colors: inspect a UI element → Computed styles → check the CSS variable value
5. For logos: inspect the sidebar `<img>` element → check `src` attribute

---

## Quick Reference — File Locations

```
/home/user/projects/acexpert/
├── .chainlit/
│   └── config.toml              ← App name, branding toggles
├── frontend/
│   └── dist/                    ← PRIMARY build dir (server uses this)
│       ├── favicon.svg
│       ├── logo_light.svg
│       └── logo_dark.svg
├── backend/
│   ├── public/
│   │   ├── theme.json           ← Color scheme (HSL, must use %)
│   │   └── custom.css           ← Extra CSS overrides
│   └── chainlit/
│       └── frontend/
│           └── dist/            ← SECONDARY build dir (backup)
│               ├── favicon.svg
│               ├── logo_light.svg
│               └── logo_dark.svg
└── docs/
    └── ui-change-skills.md      ← This file
```
