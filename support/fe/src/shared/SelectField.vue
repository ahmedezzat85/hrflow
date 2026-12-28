<script setup lang="ts">
// A dropdown that looks and works like HRFlow's (fe/public/js/dropdown.js): a button and a list of its own, in place
// of the list the browser draws. A real <select> stays in the page, hidden, and holds the value: the form, "required"
// and tests work with it. Attributes such as name and required go to it; the button gets the id and the description.
import { computed, nextTick, onBeforeUnmount, ref, useAttrs, useId } from "vue";

import AppIcon from "./AppIcon.vue";

defineOptions({ inheritAttrs: false });
const props = defineProps<{ options: { value: string; label: string; disabled?: boolean }[] }>();
const model = defineModel<string>({ required: true });
const attrs = useAttrs();

const uid = useId();
const id = computed(() => (attrs.id as string | undefined) ?? uid);
const describedBy = computed(() => attrs["aria-describedby"] as string | undefined);
const forSelect = computed(() => ({ ...attrs, id: undefined, "aria-describedby": undefined }));
const chosen = computed(() => props.options.find((option) => option.value === model.value)?.label ?? "");

const button = ref<HTMLButtonElement | null>(null);
const list = ref<HTMLElement | null>(null);
const open = ref(false);
const active = ref(-1);
const place = ref<Record<string, string>>({});
let typed = "";
let typedAt = 0;

const usable = () => props.options.map((option, i) => (option.disabled ? -1 : i)).filter((i) => i >= 0);

// Under the button, or above it when there is more room there.
function position(): void {
  if (!button.value || !list.value) return;
  const at = button.value.getBoundingClientRect();
  const height = list.value.scrollHeight;
  const below = window.innerHeight - at.bottom;
  const flip = below < height + 8 && at.top > below;
  place.value = {
    left: `${Math.max(8, Math.min(at.left, window.innerWidth - 8 - at.width))}px`,
    width: `${at.width}px`,
    top: flip ? `${Math.max(8, at.top - height - 4)}px` : `${at.bottom + 4}px`,
    maxHeight: `${Math.max(120, (flip ? at.top : below) - 12)}px`,
  };
}

async function show(): Promise<void> {
  const picked = props.options.findIndex((option) => option.value === model.value);
  active.value = picked >= 0 ? picked : (usable()[0] ?? -1);
  open.value = true;
  window.addEventListener("resize", hide);
  window.addEventListener("scroll", position, true);
  await nextTick();
  // The top layer: above an open window, and not cut off by it.
  list.value?.showPopover();
  position();
  scrollToActive();
}

function hide(): void {
  open.value = false;
  window.removeEventListener("resize", hide);
  window.removeEventListener("scroll", position, true);
}
onBeforeUnmount(hide);

function scrollToActive(): void {
  list.value?.children[active.value]?.scrollIntoView({ block: "nearest" });
}

function move(to: number): void {
  const all = usable();
  active.value = all[Math.max(0, Math.min(all.length - 1, to))] ?? -1;
  void nextTick(scrollToActive);
}

function choose(index: number): void {
  const option = props.options[index];
  if (!option || option.disabled) return;
  model.value = option.value;
  hide();
  button.value?.focus();
}

function toggle(): void {
  button.value?.focus(); // Safari does not focus a button that is clicked
  if (open.value) hide();
  else void show();
}

function onKey(event: KeyboardEvent): void {
  const key = event.key;
  if (!open.value) {
    if (["ArrowDown", "ArrowUp", "Enter", " "].includes(key)) {
      event.preventDefault();
      void show();
    }
    return;
  }
  const at = usable().indexOf(active.value);
  // A space in the middle of a typed name is part of the name, not a choice.
  const typing = typed !== "" && event.timeStamp - typedAt <= 700;
  if (key === "Tab") return hide();
  if (key === "Escape") hide(); // only the list closes, not the window behind it
  else if (key === "ArrowDown") move(at + 1);
  else if (key === "ArrowUp") move(at - 1);
  else if (key === "Home") move(0);
  else if (key === "End") move(props.options.length);
  else if (key === "Enter" || (key === " " && !typing)) choose(active.value);
  else if (key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
    typed = (typing ? typed : "") + key.toLowerCase();
    typedAt = event.timeStamp;
    const hit = usable().find((i) => props.options[i]!.label.toLowerCase().startsWith(typed));
    if (hit !== undefined) move(usable().indexOf(hit));
  } else return;
  event.preventDefault();
  event.stopPropagation();
}
</script>

<template>
  <div class="relative">
    <select
      v-bind="forSelect"
      v-model="model"
      aria-hidden="true"
      tabindex="-1"
      class="pointer-events-none absolute inset-0 size-full opacity-0"
      @focus="button?.focus()"
    >
      <option
        v-for="option in options"
        :key="option.value"
        :value="option.value"
        :disabled="option.disabled"
      >
        {{ option.label }}
      </option>
    </select>
    <button
      :id="id"
      ref="button"
      type="button"
      role="combobox"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="open ? `${id}-list` : undefined"
      :aria-activedescendant="open && active >= 0 ? `${id}-option-${active}` : undefined"
      :aria-describedby="describedBy"
      class="field relative flex! cursor-pointer items-center justify-between gap-2.5 text-left"
      @click="toggle"
      @keydown="onKey"
      @blur="hide"
    >
      <span class="truncate">{{ chosen }}</span>
      <AppIcon
        name="chevron"
        :class="['size-3.5! shrink-0 text-ink-muted', open ? 'rotate-90' : '-rotate-90']"
      />
    </button>
    <div
      v-if="open"
      :id="`${id}-list`"
      ref="list"
      popover="manual"
      role="listbox"
      :aria-labelledby="id"
      :style="place"
      class="fixed inset-auto m-0 overflow-y-auto rounded-xl border border-fv-line bg-surface p-1.25 text-base text-ink-strong shadow-card"
      @pointerdown.prevent
    >
      <div
        v-for="(option, i) in options"
        :id="`${id}-option-${i}`"
        :key="option.value"
        role="option"
        :aria-selected="option.value === model"
        :aria-disabled="option.disabled || undefined"
        :class="['flex cursor-pointer items-center justify-between gap-3.5 rounded-lg px-2.5 py-1.5 max-md:min-h-11',
                 i === active && 'bg-brand-wash', option.value === model && 'font-semibold text-brand-ink',
                 option.disabled && 'cursor-not-allowed text-ink-muted']"
        @pointermove="!option.disabled && (active = i)"
        @click="choose(i)"
      >
        <span class="min-w-0 wrap-break-word">{{ option.label }}</span>
        <AppIcon
          v-if="option.value === model"
          name="check"
          class="size-3.5!"
        />
      </div>
    </div>
  </div>
</template>
