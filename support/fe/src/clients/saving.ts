// The save handling of every form about a client (D-086), so that each has the same rules:
// - The form keeps the client it started from. A newer one that reaches the page meanwhile does not change what the form
//   sends: old text would be saved under the new version, and undo what someone saved.
// - One save at a time. A later one waits, and is about what is typed by then.
// - After a refused save, only an answer to the conflict on the screen saves over it.
// - An answer that arrives after the form was closed updates the page, never the form.
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, type Ref } from "vue";

import { t } from "@/i18n";
import { keepMine, savedValuesBy } from "@/shared/conflict/keepMine";
import { useSession } from "@/shared/session";

import type { Outcome, SavedByOther } from "./change";
import type { ClientPage } from "./client";

export type Typed = Record<string, string>;

export interface SavingOptions<F extends Typed> {
  fieldsOf: (client: ClientPage) => F;
  /** The version of each record the form saves to; 0 for one that is not there. */
  versionsOf: (client: ClientPage) => number[];
  send: (form: F, from: ClientPage) => Promise<Outcome>;
  read: (from: ClientPage) => Promise<Outcome>;
  /** The client as it is now, for the page. */
  changed: (client: ClientPage) => void;
  /** Why nothing can be saved any more, such as "archived"; empty when it can. Asked before `fieldsOf`. */
  stop: (client: ClientPage) => string;
  /** For what is saved by itself: a save with nothing new to store asks nothing, unless the answer to an earlier one is
   *  missing: that one may be stored. */
  onlyChanges?: boolean;
}

export function useSaving<F extends Typed>(first: ClientPage, options: SavingOptions<F>) {
  const base = shallowRef(first);
  const stored = computed(() => options.fieldsOf(base.value));
  const form = ref({ ...stored.value }) as Ref<F>;
  const busy = ref(false);
  const problem = ref("");
  const other = shallowRef<SavedByOther | null>(null); // who saved first
  const valuesBy = ref<string | null>(null); // whose values are stored now, when that is certain
  const changed = shallowRef<(keyof F)[]>([]); // the fields they changed
  const stopped = ref(false);
  const session = useSession();
  let turn = 0; // which opening of the form
  let waiting = 0; // saves of this opening that are not finished
  let tried: F[] = []; // sent since the form last knew what is stored; their answers may be lost
  let last: Promise<unknown> = Promise.resolve();

  const holds = (now: F, typed: F) => Object.keys(now).every((key) => now[key] === typed[key]?.trim());
  const dirty = computed(() => !holds(stored.value, form.value));

  function forget(): void {
    problem.value = "";
    other.value = null;
    valuesBy.value = null;
    changed.value = [];
  }

  function leave(): void {
    turn += 1;
    waiting = 0;
    busy.value = false;
  }
  let gone = false;
  onBeforeUnmount(() => {
    leave();
    gone = true; // nothing is saved from a form that is no longer there
  });

  function start(client: ClientPage): void {
    leave();
    base.value = client;
    tried = [];
    form.value = { ...stored.value };
    stopped.value = false;
    forget();
  }

  /** The form now starts from `client`. What was typed after sending stays. */
  function saved(client: ClientPage, typed: F): true {
    base.value = client;
    tried = [];
    const now = { ...stored.value };
    for (const key of Object.keys(now) as (keyof F)[]) if (form.value[key] !== typed[key]) now[key] = form.value[key];
    form.value = now;
    stopped.value = false;
    return true;
  }

  async function run(mine: number, answered: SavedByOther | null): Promise<boolean> {
    if (gone || mine !== turn || (other.value && other.value !== answered)) return false;
    if (options.onlyChanges && !dirty.value && !stopped.value && tried.length === 0) {
      forget();
      return true;
    }
    if (session.savesBlocked) {
      problem.value = t("signIn.savesOff");
      return false;
    }
    const typed = { ...form.value };
    const from = base.value;
    tried.push(typed);
    const done = await options.send(typed, from);
    const now = "other" in done ? await options.read(from) : done;
    if ("client" in now) options.changed(now.client);
    if (mine !== turn) return false;
    forget();
    await nextTick(); // the banner is made again, so it is read out and takes the focus again
    if (mine !== turn) return false;
    if (!("client" in now)) {
      problem.value = "problem" in now ? now.problem : t("client.failed");
      return false;
    }
    if (!("other" in done)) return saved(now.client, typed);
    const why = options.stop(now.client);
    if (why) {
      stopped.value = true;
      problem.value = why;
      return false;
    }
    const theirs = options.fieldsOf(now.client);
    // Refused, but it holds what was sent: an earlier try was saved and only its answer was lost, or both chose the same.
    if (holds(theirs, typed)) return saved(now.client, typed);
    const kept = keepMine(stored.value, theirs, form.value);
    // A field that was sent with another text and then set back is the person's choice too: the first text may be stored.
    for (const key of Object.keys(typed) as (keyof F)[]) {
      if (tried.some((one) => one[key] !== form.value[key])) kept.form[key] = form.value[key];
    }
    tried = [];
    form.value = kept.form;
    changed.value = kept.changed;
    // Each record is compared by itself: in a sum, one that went away would hide saves of another.
    const after = options.versionsOf(now.client);
    const steps = options.versionsOf(from).map((version, at) => (after[at] ?? 0) - version).filter((step) => step !== 0);
    valuesBy.value = steps.length === 1 ? savedValuesBy(done.other, 0, steps[0]!) : null;
    other.value = done.other;
    stopped.value = false;
    base.value = now.client;
    return false;
  }

  /** True: what was typed at that moment is stored. `again`: the person answers the conflict they see now. */
  async function save(again: boolean): Promise<boolean> {
    const mine = turn;
    const answered = again ? other.value : null;
    waiting += 1;
    busy.value = true;
    const result = last.then(() => run(mine, answered));
    last = result.catch(() => undefined);
    try {
      return await result;
    } finally {
      if (mine === turn) {
        waiting -= 1;
        busy.value = waiting > 0;
      }
    }
  }

  return { base, form, stored, busy, problem, other, valuesBy, changed, stopped, dirty, start, leave, forget, save };
}
