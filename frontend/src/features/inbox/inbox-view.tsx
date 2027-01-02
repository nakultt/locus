"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Inbox as InboxIcon,
  Plug,
  RefreshCw,
} from "lucide-react";
import {
  getInbox,
  setInboxDone,
  syncInbox,
  type Inbox,
  type InboxEntry,
} from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { PageHeader, PageShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  EmptyState,
  Notice,
  Panel,
  SkeletonRows,
} from "@/components/ui/surface";
import { useToast } from "@/components/ui/toast";

/** What colleagues wrote to you in Slack, and what Locus answered. */

const message = (e: unknown) =>
  e instanceof Error ? e.message : "The backend did not answer.";

/** Slack's `<...>` codes, shown as words. */
const readable = (text: string) =>
  text
    .replace(/<([^<>]*)>/g, (_, code: string) => {
      const [target, name] = code.split("|", 2);
      if (target.startsWith("@")) return name ? `@${name}` : target;
      if (target.startsWith("#")) return name ? `#${name}` : target;
      if (target.startsWith("!"))
        return `@${(name ?? target.slice(1)).replace(/^@/, "")}`;
      return name ?? target;
    })
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");

export default function InboxView() {
  const toast = useToast();
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [all, setAll] = useState(false);

  // A failure keeps the list that is already on screen.
  const load = useCallback(async () => {
    try {
      setInbox(await getInbox());
      setError(null);
    } catch (e) {
      setError(message(e));
    }
  }, []);

  useEffect(() => {
    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
  }, [load]);

  const sync = async () => {
    setSyncing(true);
    try {
      setInbox(await syncInbox());
      setError(null);
    } catch (e) {
      toast.error("Could not check again", message(e));
    } finally {
      setSyncing(false);
    }
  };

  const finish = async (entry: InboxEntry, done: boolean) => {
    try {
      await setInboxDone(entry.id, done);
      toast.success(done ? "Moved to done." : "Back with what waits.");
      await load();
    } catch (e) {
      toast.error("Could not save", message(e));
    }
  };

  const entries = inbox?.entries ?? [];
  const waiting = entries.filter((e) => e.state === "waiting").length;
  const shown = all ? entries : entries.filter((e) => e.state === "waiting");

  // Not read is not the same as nothing there.
  const about = !inbox
    ? "What colleagues wrote to you in Slack."
    : waiting === 0
      ? inbox.readable
        ? "Nobody is waiting for you."
        : "Locus cannot read your Slack messages yet."
      : waiting === 1
        ? "1 message waits for you."
        : `${waiting} messages wait for you.`;

  return (
    <PageShell width="narrow">
      <PageHeader
        title="Inbox"
        description={about}
        actions={
          <>
            <Button variant="ghost" onClick={() => setAll((v) => !v)}>
              {all ? "Only what waits" : "Show everything"}
            </Button>
            <Button variant="secondary" onClick={sync} loading={syncing}>
              {!syncing && <RefreshCw aria-hidden />}
              Check again
            </Button>
          </>
        }
      />

      {error && (
        <Notice
          tone="danger"
          className="mt-4"
          icon={<AlertTriangle aria-hidden />}
          title="Could not read your inbox"
        >
          {error}
        </Notice>
      )}

      <div className="mt-6 space-y-3">
        {!inbox ? (
          !error && <SkeletonRows rows={3} />
        ) : !inbox.readable && shown.length === 0 ? (
          <EmptyState
            icon={<Plug aria-hidden />}
            title={
              inbox.slack_connected
                ? "One more Slack token is needed"
                : "Slack is not connected"
            }
            description={
              inbox.slack_connected
                ? "Locus can post to Slack, but the bot token cannot see your messages. Add your own user token, which starts with xoxp-."
                : "Connect it to see the messages people send you."
            }
            action={
              <Button asChild size="sm">
                <Link href="/settings?tab=connections">Open integrations</Link>
              </Button>
            }
          />
        ) : shown.length === 0 ? (
          <EmptyState
            icon={<InboxIcon aria-hidden />}
            title="Nothing waits"
            description="Direct messages to you and messages that tag you appear here. Locus answers questions about your tasks."
          />
        ) : (
          shown.map((entry) => (
            <Message key={entry.id} entry={entry} onFinish={finish} />
          ))
        )}
      </div>
    </PageShell>
  );
}

function Message({
  entry,
  onFinish,
}: {
  entry: InboxEntry;
  onFinish: (entry: InboxEntry, done: boolean) => void;
}) {
  const place = entry.private
    ? "to you"
    : entry.place
      ? `in #${entry.place.replace(/^#/, "")}`
      : "in a channel";
  const waits = entry.state === "waiting";

  return (
    <Panel className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="min-w-0 flex-1 text-sm font-medium text-ink">
          {entry.who} {place}
        </p>
        <Badge tone={waits ? "warning" : "neutral"}>
          {waits
            ? "Waiting for you"
            : entry.state === "answered"
              ? "Locus answered"
              : "Done"}
        </Badge>
        <span className="text-xs text-subtle">{formatDateTime(entry.at)}</span>
      </div>
      <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-relaxed text-ink">
        {readable(entry.text)}
      </p>
      {entry.told && (
        <p className="mt-2 whitespace-pre-wrap break-words rounded-md bg-surface-2 p-3 text-sm text-muted">
          {readable(entry.told)}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {(entry.task_keys ?? []).map((key) => (
          <Button key={key} asChild variant="secondary" size="sm">
            <Link href={`/tasks?task=${encodeURIComponent(key)}`}>
              Open {key}
            </Link>
          </Button>
        ))}
        {entry.link?.startsWith("https://") && (
          <Button asChild variant="secondary" size="sm">
            <a href={entry.link} target="_blank" rel="noreferrer">
              Reply in Slack
              <ArrowUpRight aria-hidden />
            </a>
          </Button>
        )}
        {entry.state !== "answered" && (
          <Button variant="ghost" size="sm" onClick={() => onFinish(entry, waits)}>
            {waits ? "Done" : "Not done yet"}
          </Button>
        )}
      </div>
    </Panel>
  );
}
