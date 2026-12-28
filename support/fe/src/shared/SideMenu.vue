<script setup lang="ts">
// The app's own menu (round 0): its title, the items the person may open, grouped, and "Collapse".
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { t, type TextKey } from "@/i18n";

import AppIcon from "./AppIcon.vue";
import { PAGES, type AppId, type IconName, type MenuItem } from "./nav";

const props = defineProps<{ app: AppId; items: MenuItem[]; collapsed: boolean; canCollapse: boolean }>();
defineEmits<{ toggle: [] }>();

// Each item's tile colour, from the design's area colours. Full class names, so Tailwind finds them.
const TILE: Partial<Record<IconName, string>> = {
  dashboard: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  contracts: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  tickets: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  renewals: "bg-fv-area-orange-bg text-fv-area-orange-ink",
  billing: "bg-fv-area-green-bg text-fv-area-green-ink",
  import: "bg-fv-area-green-bg text-fv-area-green-ink",
  clients: "bg-fv-area-teal-bg text-fv-area-teal-ink",
  distributors: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  settings: "bg-fv-area-violet-bg text-fv-area-violet-ink",
  decisions: "bg-fv-area-violet-bg text-fv-area-violet-ink",
  faults: "bg-fv-area-pink-bg text-fv-area-pink-ink",
};

const GROUPS: { id: MenuItem["group"]; labelKey: TextKey | null }[] = [
  { id: undefined, labelKey: null },
  { id: "directory", labelKey: "menu.directory" },
  { id: "setup", labelKey: "menu.setup" },
];

const route = useRoute();
const openItem = computed(() => PAGES[props.app].find((p) => p.name === route.name)?.menu ?? route.name);
const primary = computed(() => props.items.filter((i) => i.primary));
const groups = computed(() =>
  GROUPS.map((g) => ({ ...g, items: props.items.filter((i) => !i.primary && i.group === g.id) })).filter(
    (g) => g.items.length > 0,
  ),
);
</script>

<template>
  <nav
    :aria-label="t(app === 'contracts' ? 'menu.contractsLabel' : 'menu.deskLabel')"
    :class="[
      'flex shrink-0 flex-col gap-1 overflow-y-auto border-r border-fv-line bg-surface px-3 py-4.5',
      collapsed ? 'w-15' : 'w-58',
    ]"
    :data-collapsed="collapsed ? 'true' : 'false'"
  >
    <div
      v-if="!collapsed"
      class="mb-3 px-2"
    >
      <p class="font-head text-xl font-bold tracking-title text-ink-strong">
        {{ t(app === "contracts" ? "contracts.title" : "desk.title") }}
      </p>
      <p class="text-xs text-ink-muted">
        {{ t(app === "contracts" ? "contracts.subtitle" : "desk.subtitle") }}
      </p>
    </div>
    <RouterLink
      v-for="item in primary"
      :key="item.name"
      :to="{ name: item.name }"
      :title="collapsed ? t(item.labelKey) : undefined"
      :data-menu="item.name"
      class="btn btn-fill mb-2"
    >
      <AppIcon :name="item.icon" />
      <span :class="collapsed ? 'sr-only' : ''">{{ t(item.labelKey) }}</span>
    </RouterLink>
    <template
      v-for="group in groups"
      :key="group.id ?? 'main'"
    >
      <p
        v-if="group.labelKey"
        :class="['mt-3 mb-1 px-2 text-xs font-semibold text-ink-muted', collapsed ? 'sr-only' : '']"
      >
        {{ t(group.labelKey) }}
      </p>
      <RouterLink
        v-for="item in group.items"
        :key="item.name"
        v-slot="{ href, navigate, isExactActive }"
        :to="{ name: item.name }"
        custom
      >
        <a
          :href="href"
          :data-menu="item.name"
          :title="collapsed ? t(item.labelKey) : undefined"
          :aria-current="isExactActive ? 'page' : item.name === openItem ? 'true' : undefined"
          :class="[
            'flex min-h-9 items-center gap-2.5 rounded-tile px-1.5 py-1 tracking-menu max-md:min-h-11 focus-visible:outline-2 focus-visible:outline-accent',
            item.name === openItem ? 'bg-brand-tint font-semibold text-brand-ink' : 'font-medium text-ink-body hover:bg-brand-wash',
          ]"
          @click="navigate"
        >
          <span :class="['grid size-6 shrink-0 place-items-center rounded-md', TILE[item.icon] ?? '']">
            <AppIcon :name="item.icon" />
          </span>
          <span :class="collapsed ? 'sr-only' : ''">{{ t(item.labelKey) }}</span>
        </a>
      </RouterLink>
    </template>
    <button
      v-if="canCollapse"
      type="button"
      class="mt-auto flex min-h-8 items-center gap-2 rounded-tile px-2 py-1 text-sm font-semibold text-ink-muted hover:bg-brand-wash focus-visible:outline-2 focus-visible:outline-accent"
      :aria-label="t(collapsed ? 'menu.expandLabel' : 'menu.collapseLabel')"
      :aria-expanded="collapsed ? 'false' : 'true'"
      data-testid="collapse"
      @click="$emit('toggle')"
    >
      <AppIcon
        name="chevron"
        :class="collapsed ? 'rotate-180' : ''"
      />
      <span v-if="!collapsed">{{ t("menu.collapse") }}</span>
    </button>
  </nav>
</template>
