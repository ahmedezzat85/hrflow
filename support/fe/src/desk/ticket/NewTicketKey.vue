<script setup lang="ts">
// The N key opens "New ticket" from any page of Support Desk, as C opens "Find a client". It draws nothing.
import { onBeforeUnmount, onMounted } from "vue";
import { useRouter } from "vue-router";

const router = useRouter();

function onKey(event: KeyboardEvent): void {
  if (event.code !== "KeyN" || event.repeat || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  const at = event.target instanceof Element ? event.target : null;
  if (at?.closest("input, textarea, select, [contenteditable], dialog") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  void router.push({ name: "desk-new" });
}
onMounted(() => document.addEventListener("keydown", onKey));
onBeforeUnmount(() => document.removeEventListener("keydown", onKey));
</script>

<template>
  <span hidden />
</template>
