<script setup lang="ts">
// A link to a Support Desk page. In that app it is a route; from Contracts the desk app is opened.
import { RouterLink, useRouter } from "vue-router";

defineProps<{ to: string }>();
const inDesk = useRouter().hasRoute("desk-ticket");
</script>

<template>
  <RouterLink
    v-if="inDesk"
    :to="to"
  >
    <slot />
  </RouterLink>
  <a
    v-else
    :href="`/desk${to}`"
  ><slot /></a>
</template>
