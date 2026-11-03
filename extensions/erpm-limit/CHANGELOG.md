# Changelog

## 0.2.0

Add Keyboard Drive: focused WASD/arrows, hold Space, Escape latched Stop,
10 Hz commands, combined throttle/steering, zero on release/blur/hide/unmount,
and no automatic resume after stale status or key repeat. Manual enable stays
explicit. Both panels retain the module-only loader activation fix.

## 0.1.1

Fix activation with Foxglove's module-only CommonJS loader. Regression checks
now omit the global exports alias and can exercise the actual packaged file.

## 0.1.0

Shared forward/reverse ERPM slider with backend acknowledgement, session
ceiling, throttle lock and stale-status lock. No motion commands or automatic
publishing.
