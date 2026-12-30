// The list a ticket was opened from, for "previous" and "next". Kept in memory only: after a reload there is none.
import { ref } from "vue";

const list = ref<{ ids: string[]; label: string }>({ ids: [], label: "" });

export function rememberList(ids: string[], label: string): void {
  list.value = { ids: [...ids], label };
}

export function placeIn(id: string) {
  const at = list.value.ids.indexOf(id);
  if (at < 0) return null;
  const { ids, label } = list.value;
  return { label, at: at + 1, total: ids.length, previous: ids[at - 1] ?? null, next: ids[at + 1] ?? null };
}
