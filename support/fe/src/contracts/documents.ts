// The signed file of a contract (CON-10): what the server lists, sending a new version and opening one.
import { api } from "@/api/client";
import type { components } from "@/api/schema";

import { dateText } from "./contract";

export type Doc = components["schemas"]["Document"];
export const MOST_BYTES = 20 * 1024 * 1024;

/** The day in Cairo of a moment: "2 Dec 2026". */
export const addedText = (at: string): string =>
  dateText(new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(new Date(at)));

export const listFiles = (agreementId: string) =>
  api.GET("/api/agreements/{agreement_id}/files", { params: { path: { agreement_id: agreementId } } });

/** The file is the body and its name a header, so neither is part of the address. */
export const sendFile = (agreementId: string, file: File) =>
  api.POST("/api/agreements/{agreement_id}/files", {
    params: { path: { agreement_id: agreementId }, query: { no_patient_information: true },
      header: { "x-file-name": encodeURIComponent(file.name) } },
    body: file as unknown as string,
    bodySerializer: (body) => body,
    headers: { "Content-Type": "application/pdf" },
  });

/** Downloads the file; the server records it. False when it did not come. */
export async function openFile(agreementId: string, doc: Doc): Promise<boolean> {
  try {
    const { data } = await api.POST("/api/agreements/{agreement_id}/files/{file_id}/open",
      { params: { path: { agreement_id: agreementId, file_id: doc.id } }, parseAs: "blob" });
    if (!data) return false;
    const url = URL.createObjectURL(data as unknown as Blob);
    const link = Object.assign(document.createElement("a"), { href: url, download: doc.name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    return true;
  } catch {
    return false;
  }
}
