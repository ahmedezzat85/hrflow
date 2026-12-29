<script setup lang="ts">
// The start page of Contracts (CON-8). A number opens its list in this same page, so that Back returns here.
import { computed } from "vue";
import { useRoute } from "vue-router";

import { useSession } from "@/shared/session";
import NoAccessState from "@/shared/states/NoAccessState.vue";

import BehindList from "./BehindList.vue";
import { SHOWN, type Show } from "./dashboard";
import StartPage from "./StartPage.vue";

const route = useRoute();
const session = useSession();
const mayRead = computed(() => session.person?.permissions.has("contracts.agreement.read") ?? false);
const show = computed(() => SHOWN.find((one): one is Show => one === route.query.show) ?? null);
</script>

<template>
  <NoAccessState
    v-if="!mayRead"
    home-href="/"
  />
  <BehindList
    v-else-if="show"
    :key="show"
    :show="show"
  />
  <StartPage v-else />
</template>
