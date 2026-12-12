# Strawcas HR — Brand and Design

## Brand Identity

Strawcas HR is a modern, agentic AI-powered Applicant Tracking System.

The brand should feel warm, approachable, professional, and trustworthy. Use cream backgrounds, charcoal text, sun yellow accents, and rounded sans-serif headings.

Tagline: Recruitment, simplified.

## Design Principles

- Classy, minimal, and sophisticated.
- Warm, neutral backgrounds with sun yellow accents.
- Generous whitespace and clear visual hierarchy.
- Prioritize readability and usability.
- Avoid bright corporate colors, excessive gradients, heavy shadows, and unnecessary animations.
- Use current product screenshots and relevant photography on the public site.

## Color Palette

| Purpose              | Color        | Hex       |
| -------------------- | ------------ | --------- |
| Primary              | Sun Yellow   | `#FFCC40` |
| Primary Hover        | Gold         | `#F5BB29` |
| Selected and Accent  | Pale Honey   | `#FFEDB6` |
| Background           | Cream        | `#FBF5E9` |
| Surface              | Warm White   | `#FFFDF9` |
| Primary Text         | Charcoal     | `#332D25` |
| Secondary Text       | Warm Taupe   | `#665E51` |
| Border               | Sand         | `#E9DCC7` |
| Form Control Border  | Dark Sand    | `#8D7B61` |
| Focus Outline        | Deep Gold    | `#805710` |
| Success              | Forest Green | `#426B50` |
| Warning              | Amber        | `#946315` |
| Error                | Muted Red    | `#A43B3B` |
| Information          | Slate        | `#526579` |

Use sun yellow for primary actions and the HR wordmark badge. Use pale honey for active navigation and icon backgrounds. Use charcoal for primary text, including text on yellow and honey, and warm taupe for supporting text.

Semantic colors should be muted and used only where they communicate meaningful information.

## Typography

- Nunito — The wordmark, page titles, prominent headings, and dashboard counts.
- Inter — Body text, tables, forms, buttons, and application components.

Both variable fonts are bundled with the frontend. Set the visible wordmark in heavy lowercase Nunito with uppercase HR in a rounded yellow badge. Use “Strawcas HR” in prose and accessible names.

## Logo

Use the supplied [logo.png](../frontend/public/logo.png) as the brand mark and browser favicon. The shared frontend brand pairs the mark with the wordmark on public pages, staff sign-in, the recruiter workspace, and public job applications.

## Layout

Use a desktop-first layout with a persistent sidebar and a main content area.

- Warm white navigation sidebar with pale honey for the active item.
- Warm white cards and content surfaces.
- Subtle borders and moderate corner radii.
- Spacious, well-organized dashboards.
- Clean tables and Kanban-style recruitment pipelines.
- Responsive layouts for smaller screens.

Only display navigation items and functionality supported by the current build.

## Components

- Tailwind CSS for styling.
- Lucide for outline icons.
- Consistent border radii between 6px and 12px.
- Subtle shadows where necessary.
- Clear loading, empty, error, and success states.
- Accessible forms, tables, dialogs, and controls.

## AI Interface

Integrate AI capabilities naturally into existing recruitment workflows.

Clearly identify AI-generated assessments, supporting evidence, automated activities, and actions requiring human approval.

Avoid making the application feel like a generic AI chatbot.

## Accessibility

Follow WCAG 2.2 AA accessibility principles.

Maintain sufficient contrast, keyboard accessibility, visible focus indicators, and readable typography. Do not communicate important information through color alone.

## Theme

Light mode is the default theme. Dark mode may be introduced in a future build.

## Design References

Use [reference.png](../frontend/public/reference.png) as the visual reference for the yellow and charcoal logo, lowercase wordmark, HR badge, and cream background. Functional requirements remain defined in the product specifications.
