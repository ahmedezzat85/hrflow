// Archiving a site or a contact. The question shows the record as it was when it was asked, and exactly that version is
// archived. When someone changed it meanwhile, the question closes and the page says why: the person reads the new name, and
// whether it is the main contact now, before they ask again.
import { nextTick, ref, shallowRef, type Ref } from "vue";

import type ArchiveQuestion from "./ArchiveQuestion.vue";
import { useAction, type Answer } from "./change";
import type { ClientPage } from "./client";

interface ClientRecord { id: string; name: string; version: number }

export function useArchiving<R extends ClientRecord>(options: {
  question: Ref<InstanceType<typeof ArchiveQuestion> | null>;
  client: () => ClientPage;
  listOf: (client: ClientPage) => R[];
  send: (client: ClientPage, record: R) => Promise<Answer>;
  changed: (client: ClientPage) => void;
  /** It is archived and its row is gone: say so and give the focus a place. */
  archived: (name: string) => void;
}) {
  const { question } = options;
  const asked = shallowRef<R | null>(null);
  const notice = ref(""); // on the page
  let latest = options.client();
  const { busy, problem, run } = useAction((client) => {
    latest = client;
    options.changed(client);
  });

  function ask(record: R): void {
    asked.value = { ...record };
    notice.value = "";
    problem.value = "";
    void question.value?.open();
  }

  async function archive(): Promise<void> {
    const record = asked.value;
    if (!record || busy.value) return;
    const client = (latest = options.client());
    const done = await run(client.id, () => options.send(client, record), (now) => !options.listOf(now).some((one) => one.id === record.id));
    if (done) {
      question.value?.close();
      options.archived(record.name);
      return;
    }
    const now = options.listOf(latest).find((one) => one.id === record.id);
    if (now?.version === record.version && !latest.archived_at) return; // not changed: they can try again
    const why = problem.value;
    question.value?.close();
    await nextTick(); // the dialog gives the focus back first, then the message takes it
    notice.value = why;
  }

  return { asked, notice, busy, problem, ask, archive };
}
