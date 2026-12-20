# 0015 · React PWA instead of native mobile apps

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Owners approve from their phones; staff review documents on a PC. Building and publishing two native
apps per business is not justified.

## Decision
`web/` is a React + TypeScript app built with Vite and served by FastAPI. A handwritten manifest and
service worker make it installable; the service worker caches only the app shell and never API
responses, so approvals always act on live data. Owners can also approve money actions by replying
`YES <code>` on WhatsApp.

## Consequences
- One codebase, no app store.
- No push notifications in v1; WhatsApp carries the approval requests instead.

## Alternatives considered
- **Native apps:** better notifications, two more codebases.
- **Next.js:** needs a Node server next to the Python app.
