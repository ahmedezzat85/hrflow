<script setup lang="ts">
// Settings of Support Desk: the versions of the supported products (SYS-1), the price of a paid hour (PAY-1) and the
// trusted clients (PAY-2).
import VersionProducts from "@/releases/VersionProducts.vue";
import { useSession } from "@/shared/session";

import PaidHours from "./PaidHours.vue";
import TrustedClients from "./TrustedClients.vue";

const session = useSession();
</script>

<template>
  <div class="flex flex-col gap-6">
    <template v-if="session.person?.permissions.has('contracts.trusted_client.manage')">
      <PaidHours />
      <TrustedClients />
    </template>
    <VersionProducts
      v-if="session.person?.permissions.has('desk.release.manage')"
      home="/desk/"
    />
  </div>
</template>
