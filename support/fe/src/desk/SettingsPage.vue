<script setup lang="ts">
// Settings of Support Desk: the versions of the supported products (SYS-1) and the price of a paid hour (PAY-1).
import VersionProducts from "@/releases/VersionProducts.vue";
import { useSession } from "@/shared/session";

import PaidHours from "./PaidHours.vue";

const session = useSession();
</script>

<template>
  <div class="flex flex-col gap-6">
    <PaidHours v-if="session.person?.permissions.has('contracts.trusted_client.manage')" />
    <VersionProducts home="/desk/" />
  </div>
</template>
