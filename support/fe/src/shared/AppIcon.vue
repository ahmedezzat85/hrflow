<script setup lang="ts">
// Line icons of the round 0 design. Decorative: the text next to each icon names it.
import type { IconName } from "./nav";

const PATHS: Record<IconName | "chevron" | "warning" | "lock" | "inbox" | "sun" | "moon" | "signOut" | "devices"
  | "menu" | "close" | "check" | "search" | "edit" | "box" | "info" | "move" | "clock" | "attach", string> = {
  contracts: "M6 2h9l5 5v15H6zM14 2v6h6M9 13h6M9 17h6",
  desk: "M4 14v-2a8 8 0 0 1 16 0v2M4 14h4v6H4zM16 14h4v6h-4z",
  finance: "M3 10l9-6 9 6M5 10v8M9 10v8M15 10v8M19 10v8M3 20h18",
  payroll: "M2 6h20v12H2zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
  hr: "M9 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8M2 21c0-4 3-6 7-6s7 2 7 6M17 4a4 4 0 0 1 0 8M18 15c3 .5 4 2.5 4 6",
  system: "M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z",
  dashboard: "M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z",
  renewals: "M20 11a8 8 0 0 0-14-5L3 9M3 4v5h5M4 13a8 8 0 0 0 14 5l3-3M21 20v-5h-5",
  billing: "M2 6h20v12H2zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
  clients: "M5 21V3h14v18M9 7h2M13 7h2M9 11h2M13 11h2M10 21v-5h4v5M3 21h18",
  distributors: "M3 6h11v10H3zM14 10h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4M17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4",
  import: "M12 16V4M7 9l5-5 5 5M4 20h16",
  settings: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
  plus: "M12 5v14M5 12h14",
  tickets: "M4 14v-2a8 8 0 0 1 16 0v2M4 14h4v6H4zM16 14h4v6h-4z",
  bell: "M6 9a6 6 0 0 1 12 0c0 6 2 8 2 8H4s2-2 2-8M10 20a2 2 0 0 0 4 0",
  faults: "M13 2 4 14h7l-1 8 9-12h-7z",
  decisions: "M12 3v18M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z",
  chevron: "M15 6l-6 6 6 6",
  warning: "M12 3 2 20h20zM12 10v4M12 17h.01",
  lock: "M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4",
  inbox: "M3 13l3-9h12l3 9v7H3zM3 13h5l2 3h4l2-3h5",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19",
  moon: "M20 14a8 8 0 1 1-10-10 7 7 0 0 0 10 10",
  signOut: "M10 4H5v16h5M15 8l4 4-4 4M19 12H9",
  devices: "M3 5h14v9H3zM7 18h6M21 9v10h-5V9z",
  menu: "M4 6h16M4 12h16M4 18h16",
  close: "M6 6l12 12M18 6 6 18",
  check: "M5 12l5 5 9-10",
  edit: "M4 20l1-5L16 4l4 4L9 19zM14 6l4 4",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M16 16l5 5",
  box: "M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8",
  move: "M5 12h14M13 6l6 6-6 6",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 11v5M12 8h.01",
  attach: "M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L14 7",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7v5l3 2",
};

defineProps<{ name: keyof typeof PATHS }>();
</script>

<template>
  <svg
    aria-hidden="true"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    class="size-4 shrink-0"
  >
    <path :d="PATHS[name]" />
  </svg>
</template>
