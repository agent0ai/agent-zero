# Tooltip Components DOX

## Purpose

- Own shared tooltip state and behavior for WebUI controls.

## Ownership

- `tooltip-store.js` owns tooltip state, positioning, and actions.

## Local Contracts

- Keep tooltip positioning compatible with desktop and mobile layouts.
- Do not make tooltips required for completing a workflow.
- Cancel Bootstrap tooltip opening when the device reports no hover support; touch-generated hover events must not open a tooltip or interfere with the control's click action. Keep title normalization active to avoid native tooltip fallbacks.
- Use `disposeBootstrapTooltip` to finish pending tooltip fade callbacks before disposing controls, including detached sidebar rows and Files picker controls.
- Tooltip content wraps, including long unbroken strings such as file paths (`overflow-wrap: anywhere` on `.tooltip` in `webui/index.css`, inherited by `.tooltip-inner`); keep that rule when restyling.

## Work Guidance

- Bootstrap tooltips use the hover trigger only; surface toolbar controls also show them on keyboard focus (`:focus-visible`), so mouse-click focus never holds a tip open after the pointer leaves. Keep tooltips inside their owning dialog or popover and preserve visible tips when a control moves.
- Prefer concise tooltip text and stable positioning around icon-only controls.

## Verification

- Smoke-test hover/focus tooltip behavior after changes.

## Child DOX Index

No child DOX files.
