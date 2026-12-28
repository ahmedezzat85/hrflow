// What the product screens share: the type from the API and the words for a product and its settings.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type Product = components["schemas"]["Product"];

/** The three settings, as the window edits them; "" means "itself". */
export interface Settings {
  supported: boolean;
  included: boolean;
  invoiceAs: string;
}

export function settingsOf(product: Product): Settings {
  return {
    supported: product.is_supported,
    included: product.included_in_subscription,
    invoiceAs: product.invoice_as?.id ?? "",
  };
}

/** HRFlow may hold a product without a name; its code, or a plain text, stands in. */
export function nameOf(product: { name: string; code: string }): string {
  return product.name.trim() || product.code.trim() || t("products.noName");
}

export function yesNo(value: boolean): string {
  return value ? t("products.yes") : t("products.no");
}
