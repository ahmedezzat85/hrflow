<script setup lang="ts">
// The two facts side by side: the invoice and the payment, with a reversed payment said under them.
import { t } from "@/i18n";

import { INVOICE_CHIP, invoiceText, PAYMENT_CHIP, paymentText, type Money } from "./money";

defineProps<{ money: Money }>();
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-4 gap-y-1">
    <span><span class="text-sm text-ink-muted">{{ `${t("billing.invoice")}: ` }}</span>
      <span :class="['pill', INVOICE_CHIP[money.invoice]]">{{ invoiceText(money.invoice) }}</span></span>
    <span><span class="text-sm text-ink-muted">{{ `${t("billing.payment")}: ` }}</span>
      <span :class="['pill', PAYMENT_CHIP[money.payment]]">{{ paymentText(money.payment) }}</span></span>
    <span
      v-if="money.reversed"
      class="text-sm font-semibold text-danger"
    >{{ t("billing.reversed") }}</span>
  </div>
</template>
