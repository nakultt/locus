import { redirect } from "next/navigation";

/**
 * Connections moved into Settings (`/settings?tab=connections`), but this path
 * stays: it is the URL the backend redirects an OAuth round trip back to
 * (`app/core/frontend_links.py`), carrying its outcome in the query string,
 * and older links and bookmarks point here too.
 *
 * The query string is forwarded whole. Dropping it would lose the
 * `success`/`error` the consent flow reported, and a connection that worked
 * would arrive with no confirmation — or one that failed, with no error.
 */
export default async function IntegrationsPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const incoming = await searchParams;
  const query = new URLSearchParams({ tab: "connections" });
  for (const [key, value] of Object.entries(incoming)) {
    if (key === "tab" || value === undefined) continue;
    for (const v of Array.isArray(value) ? value : [value]) query.append(key, v);
  }
  redirect(`/settings?${query.toString()}`);
}
