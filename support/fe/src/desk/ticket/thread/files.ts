// The files of a ticket (TKT-6): sending one, opening a checked one and deleting one for good.
import { api } from "@/api/client";

import type { Thread } from "./thread";

export type ThreadFile = NonNullable<Thread["team"][number]["file"]>;
export const MOST_BYTES = 20 * 1024 * 1024;

/** Where a file is added: the team discussion, or the client conversation with its direction. */
export type Place = { channel: "team" } | { channel: "client"; direction: "in" | "out" };

export function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  return bytes < 1024 * 1024 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** The file is the body and its name a header, so neither is part of the address. */
export const sendFile = (ticketId: string, entryId: string, place: Place, file: File) =>
  api.POST("/api/desk/tickets/{ticket_id}/files", {
    params: { path: { ticket_id: ticketId }, query: { ...place, id: entryId, no_patient_details: true },
      header: { "x-file-name": encodeURIComponent(file.name) } },
    body: file as unknown as string,
    bodySerializer: (body) => body,
    headers: { "Content-Type": "application/octet-stream" },
  });

/** Downloads the file; the server records it. False when it did not come. */
export async function openFile(ticketId: string, file: ThreadFile): Promise<boolean> {
  try {
    const { data } = await api.POST("/api/desk/tickets/{ticket_id}/files/{file_id}/open",
      { params: { path: { ticket_id: ticketId, file_id: file.id } }, parseAs: "blob" });
    if (!data) return false;
    const url = URL.createObjectURL(data as unknown as Blob);
    const link = Object.assign(document.createElement("a"), { href: url, download: file.name ?? "file" });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    return true;
  } catch {
    return false;
  }
}
