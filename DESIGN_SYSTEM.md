# Global Chatbot Design System

## Mood
Dark-first, premium, calm AI SaaS. Interfaces use deep near-black canvas surfaces, subtle hairline borders, restrained indigo/violet/cyan accents, and no decorative overload.

## Core tokens
- Canvas: `#07080c`
- Surface: `#0d0f16`
- Surface elevated: `#12151f`
- Text: `#f4f4f5`
- Muted: `#9b9fac`
- Indigo: `#6366f1`
- Violet: `#8b5cf6`
- Cyan: `#22d3ee`
- Green: `#22c55e`
- Amber: `#f59e0b`
- Red: `#ef4444`
- Radius: 16px cards, 12px controls, 999px pills
- Content width: 1440px

## Typography
- UI: Inter variable
- Code: JetBrains Mono
- Display tracking: `-0.02em`
- Body: 13–14px
- Eyebrows: 11px, 0.12em uppercase
- Numbers: tabular figures

## Surfaces
Glass cards use translucent surfaces, one-pixel hairline borders, soft shadows, and restrained backdrop blur. Hero areas use a CSS-only aurora; no raster assets or heavy canvas effects.

## Motion
Framer Motion page transitions use 8px rise and 160–220ms fade. Cards enter with short stagger, buttons use press feedback, and interactive surfaces lift 2px. Skeleton shimmer and chart transitions are disabled under `prefers-reduced-motion`.

## Responsive
- Desktop: 240px sidebar, top bar, 4/8px grid rhythm
- Tablet: collapsible drawer below 1024px
- Mobile: 360px minimum, 44px touch targets, no horizontal overflow

## Accessibility
WCAG AA color contrast, visible 2px focus glow, semantic landmarks, labels for every control, keyboard menu/route operation, and live regions for dynamic updates.
