"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Copy, ExternalLink, MessagesSquare } from "lucide-react";
import {
  addTaskNote,
  answerAgent,
  decideSplit,
  deleteTaskNote,
  openTaskChat,
  type AgentInquiry,
  type TaskCard,
  type TaskMoment,
} from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { Badge, Dot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form";
import { Kicker, Panel, Section } from "@/components/ui/surface";
import { useToast } from "@/components/ui/toast";

/** What a task says about itself: where it stands, what is asked, and its record. */

/** Lines of history shown before someone asks for the rest. */
const SHOWN = 30;

const message = (e: unknown) => (e instanceof Error ? e.message : undefined);

/** Run one write, report it, and say whether it worked. */
function useAct() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const act = async (
    work: () => Promise<unknown>,
    done: string,
    failed: string
  ) => {
    setBusy(true);
    try {
      await work();
      if (done) toast.success(done);
      return true;
    } catch (e) {
      toast.error(failed, message(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { act, busy };
}

export function SummaryCard({
  card,
  history,
}: {
  card: TaskCard;
  history: TaskMoment[];
}) {
  const router = useRouter();
  const { act, busy } = useAct();
  const summary = card.summary;
  const latest = [...history]
    .reverse()
    .find((m) => !m.query && m.note_id == null && !m.failed);

  const chat = () =>
    act(
      async () => {
        const { conversation_id } = await openTaskChat(card.key);
        router.push(
          `/chatbot?id=${conversation_id}&task=${encodeURIComponent(card.key)}`
        );
      },
      "",
      "Could not open the chat"
    );

  const facts: [string, string][] = [
    ...(summary
      ? ([
          ["Waiting for", summary.waiting_for],
          ["Next", summary.next],
        ] as [string, string][])
      : []),
    ...(latest
      ? ([["Latest", `${latest.title}, ${formatDateTime(latest.at)}`]] as [
          string,
          string,
        ][])
      : []),
  ];

  return (
    <Panel tone="quiet" className="p-4">
      {summary && (
        <p className="flex items-start gap-2.5 text-body font-medium text-ink">
          <span className="mt-2">
            <Dot tone={summary.needs_you ? "warning" : "info"} />
          </span>
          {summary.now}
        </p>
      )}
      {facts.length > 0 && (
        <dl className="mt-3 space-y-1.5">
          {facts.map(([name, words]) => (
            <div key={name} className="flex gap-3 text-sm">
              <dt className="w-24 shrink-0 text-subtle">{name}</dt>
              <dd className="min-w-0 flex-1 text-ink">{words}</dd>
            </div>
          ))}
        </dl>
      )}
      <Button size="sm" className="mt-3" onClick={chat} loading={busy}>
        {!busy && <MessagesSquare aria-hidden />}
        Chat with the agent
      </Button>
    </Panel>
  );
}

/** The agent's question, or the split it proposes, and the way to answer. */
export function InquiryCard({
  taskKey,
  inquiry,
  onChanged,
}: {
  taskKey: string;
  inquiry: AgentInquiry;
  onChanged: () => void;
}) {
  const { act, busy } = useAct();
  const [answer, setAnswer] = useState("");

  const run = async (work: () => Promise<void>, done: string) => {
    if (await act(work, done, "That did not go through")) setAnswer("");
    // Also after a failure: "already answered" means the card is out of date.
    onChanged();
  };

  const parts = inquiry.parts ?? [];

  if (parts.length === 0) {
    return (
      <Panel tone="warning" className="p-4">
        <h3 className="text-h3 text-ink">The agent asks</h3>
        <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-ink">
          {inquiry.body}
        </p>
        <p className="mt-2 text-xs text-muted">
          Also asked on the issue and in Slack. The first answer counts, and the
          agent goes on with it.
        </p>
        <form
          className="mt-3 flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (answer.trim())
              run(
                () => answerAgent(taskKey, answer.trim()),
                "The agent goes on with your answer."
              );
          }}
        >
          <div className="min-w-0 flex-1">
            <Input
              aria-label="Your answer"
              placeholder="Your answer"
              maxLength={4000}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </div>
          <Button type="submit" loading={busy} disabled={!answer.trim()}>
            Answer
          </Button>
        </form>
      </Panel>
    );
  }

  return (
    <Panel tone="warning" className="p-4">
      <h3 className="text-h3 text-ink">The agent wants to split this</h3>
      <p className="mt-2 text-xs text-muted">
        Agreeing opens an issue for each part, assigned to you. The agent then
        writes them in order.
      </p>
      <ol className="mt-3 space-y-3">
        {parts.map((part, i) => (
          <li key={i} className="border-t border-line pt-2">
            <p className="text-sm font-medium text-ink">
              {i + 1}. {part.title}
            </p>
            <p className="text-xs text-subtle">
              {part.repo}
              {part.after?.length
                ? ` · after part ${part.after.map((n) => n + 1).join(", ")}`
                : ""}
            </p>
            <p className="mt-1 whitespace-pre-wrap text-sm text-muted">
              {part.body}
            </p>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          size="sm"
          disabled={busy}
          onClick={() =>
            run(
              () => decideSplit(taskKey, true),
              "Split. Each part is a task of its own now."
            )
          }
        >
          Split it
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={busy}
          onClick={() =>
            run(() => decideSplit(taskKey, false), "The agent writes it as one.")
          }
        >
          Write it as one
        </Button>
      </div>
    </Panel>
  );
}

/** The tasks this was split into, or the one it is a part of. */
export function PartsCard({
  card,
  onOpenTask,
}: {
  card: TaskCard;
  onOpenTask: (key: string) => void;
}) {
  const parent = card.part_of;
  const parts = card.parts ?? [];
  if (!parent && parts.length === 0) return null;

  return (
    <Panel tone="quiet" className="p-4">
      {parent ? (
        <p className="text-sm text-muted">
          This is a part of{" "}
          <Button variant="link" size="sm" onClick={() => onOpenTask(parent)}>
            {parent}
          </Button>
        </p>
      ) : (
        <>
          <Kicker>Parts</Kicker>
          <ul className="mt-2 space-y-1.5">
            {parts.map((part, i) => (
              <li key={i} className="flex items-center gap-2.5 text-sm">
                <Dot tone={part.finished ? "success" : "info"} />
                <span className="min-w-0 flex-1 text-ink">{part.title}</span>
                {part.task_key ? (
                  <Button
                    variant="link"
                    size="sm"
                    onClick={() => onOpenTask(part.task_key!)}
                  >
                    {part.task_key}
                    {part.finished && " · finished"}
                  </Button>
                ) : (
                  <span className="text-xs text-muted">
                    {part.repo} · not opened yet
                  </span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}

/** What the person wants remembered. */
export function NotesCard({
  taskKey,
  history,
  onChanged,
}: {
  taskKey: string;
  history: TaskMoment[];
  onChanged: () => void;
}) {
  const { act, busy } = useAct();
  const [text, setText] = useState("");
  const notes = history.filter((m) => m.note_id != null);

  return (
    <Section
      title="Your notes"
      description="The reviewer and the coding agent are given these. They are not posted or put in the report."
    >
      <div className="space-y-3">
        {notes.map((note) => (
          <div key={note.note_id} className="flex items-start gap-2">
            <p className="min-w-0 flex-1 whitespace-pre-wrap break-words text-sm text-ink">
              {note.body}
            </p>
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={async () => {
                if (
                  await act(
                    () => deleteTaskNote(note.note_id!),
                    "The note is gone.",
                    "Could not remove the note"
                  )
                )
                  onChanged();
              }}
            >
              Remove
            </Button>
          </div>
        ))}
        <form
          className="flex items-center gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!text.trim()) return;
            // Cleared only once saved, so a failed note is still there to retry.
            if (
              await act(
                () => addTaskNote(taskKey, text.trim()),
                "Noted.",
                "Could not save the note"
              )
            ) {
              setText("");
              onChanged();
            }
          }}
        >
          <div className="min-w-0 flex-1">
            <Input
              aria-label="Add a note"
              placeholder="A decision, a limit, who to ask…"
              maxLength={4000}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
          <Button
            type="submit"
            variant="secondary"
            loading={busy}
            disabled={!text.trim()}
          >
            Add
          </Button>
        </form>
      </div>
    </Section>
  );
}

/** Everything that happened to the task, the newest first. */
export function HistoryList({
  history,
  markdown,
}: {
  history: TaskMoment[];
  markdown: string;
}) {
  const toast = useToast();
  const [all, setAll] = useState(false);
  const newest = [...history].reverse();
  const shown = all ? newest : newest.slice(0, SHOWN);

  const copy = () =>
    navigator.clipboard.writeText(markdown).then(
      () => toast.success("The whole task is copied, as Markdown."),
      (e) => toast.error("Could not copy", message(e))
    );

  return (
    <Section
      title="History"
      actions={
        <Button variant="ghost" size="sm" onClick={copy} disabled={!markdown}>
          <Copy aria-hidden />
          Copy all
        </Button>
      }
    >
      {history.length === 0 ? (
        <p className="text-sm text-muted">
          Nothing has been recorded for this task yet.
        </p>
      ) : (
        <ol className="space-y-3">
          {shown.map((m, i) => (
            <li key={history.length - i} className="border-t border-line pt-2">
              <div className="flex items-start gap-2">
                <p className="min-w-0 flex-1 text-sm text-ink">{m.title}</p>
                {/* A message nobody received looks exactly like one nobody answered. */}
                {m.failed && <Badge tone="danger">Failed</Badge>}
                <span className="shrink-0 text-xs text-subtle">
                  {formatDateTime(m.at)}
                </span>
              </div>
              {m.query && (
                <p className="mt-1 break-words font-mono text-xs text-muted">
                  query {m.query}
                </p>
              )}
              {m.body?.trim() && (
                <p className="mt-1 max-h-48 overflow-y-auto whitespace-pre-wrap break-words text-sm text-muted">
                  {m.body}
                </p>
              )}
              {m.link?.startsWith("https://") && (
                <a
                  href={m.link}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-1 inline-flex items-center gap-1.5 text-xs text-accent-strong underline-offset-2 hover:underline"
                >
                  Open
                  <ExternalLink className="size-3" aria-hidden />
                </a>
              )}
            </li>
          ))}
        </ol>
      )}
      {newest.length > shown.length && (
        <Button
          variant="ghost"
          size="sm"
          className="mt-3"
          onClick={() => setAll(true)}
        >
          Show {newest.length - shown.length} older
        </Button>
      )}
    </Section>
  );
}
