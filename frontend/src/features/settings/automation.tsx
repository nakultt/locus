"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  ChevronDown,
  Copy,
  FileText,
  GitPullRequest,
  Mail,
  Play,
  Plus,
  Trash2,
  UserRound,
  Webhook,
  X,
} from "lucide-react";
import {
  analyzePR,
  getAgentRuntime,
  getAuthoringPresets,
  getPRAgentDefaults,
  getPRAgentSummary,
  listRepos,
  matchesPreset,
  registerRepo,
  savePRAgentDefaults,
  unregisterRepo,
  type AgentRuntimeResolved,
  type AuthoringPreset,
  type CapabilityStatus,
  type MergeMethod,
  type PRAgentDefaults,
  type PRAgentSummary,
  type RepoRegistration,
  type ServiceStatus,
} from "@/lib/api";
import { Badge, Chip } from "@/components/ui/badge";
import { Button, IconButton } from "@/components/ui/button";
import {
  CheckboxRow,
  Field,
  Input,
  Select,
  Textarea,
} from "@/components/ui/form";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";
import {
  EmptyState,
  Kicker,
  Notice,
  Panel,
  Section,
  Skeleton,
} from "@/components/ui/surface";
import { useToast } from "@/components/ui/toast";
import { FolderField } from "@/features/settings/folder-field";
import { cn } from "@/lib/utils";

/**
 * Automation settings, split into small pages.
 *
 * This used to be one form of roughly forty fields behind a single tab, later
 * folded into four accordions — still one long page, with the save button
 * at the bottom of whichever accordion happened to be open. It is now one
 * page per question a person actually arrives with: who writes the code, who
 * hears about it, what happens on merge, which repositories, the calendar.
 *
 * Every page edits the same account-wide defaults, so the form state lives in
 * `AutomationProvider` above all of them. Switching pages therefore keeps
 * unsaved edits, and a single save bar appears — on whatever page you are
 * on — as soon as anything differs from what is saved. Without the shared
 * state, moving between pages would silently throw edits away.
 *
 * Hints are written for the person filling in the form. The reasoning behind
 * each setting lives in CLAUDE.md and in the comments here, not in the UI.
 */

/* ── Shared form state ────────────────────────────────────────────────────── */

// The model dropdown's value meaning "type your own". A sentinel rather than
// an empty string, which already means "let the CLI decide" — the two are
// different answers, and collapsing them would make clearing a pinned model
// impossible.
const CUSTOM_MODEL = "__custom__";

const parseList = (raw: string) =>
  raw
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);

const parseLines = (raw: string) =>
  raw
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

interface AutomationState {
  loaded: boolean;
  values: PRAgentDefaults | null;
  set: <K extends keyof PRAgentDefaults>(key: K, value: PRAgentDefaults[K]) => void;
  setValues: (next: PRAgentDefaults) => void;
  emails: string;
  setEmails: (v: string) => void;
  reviewers: string;
  setReviewers: (v: string) => void;
  devops: string;
  setDevops: (v: string) => void;
  contacts: string;
  setContacts: (v: string) => void;
  docs: string;
  setDocs: (v: string) => void;
  presets: AuthoringPreset[];
  // What each blank runtime field currently resolves to. Rendered as the
  // placeholders, so "blank inherits" is checkable rather than a claim.
  resolved: AgentRuntimeResolved | null;
  summary: PRAgentSummary | null;
  repos: RepoRegistration[];
  reposLoading: boolean;
  refreshRepos: () => Promise<void>;
  dirty: boolean;
  saving: boolean;
  save: () => Promise<void>;
  discard: () => void;
}

const AutomationContext = createContext<AutomationState | null>(null);

export function useAutomation(): AutomationState {
  const ctx = useContext(AutomationContext);
  if (!ctx) throw new Error("useAutomation must be used inside AutomationProvider");
  return ctx;
}

/** The text-box form of the list fields, so "unchanged" compares like for like. */
const snapshotOf = (d: PRAgentDefaults) => ({
  values: d,
  emails: d.qa_emails.join(", "),
  reviewers: (d.reviewers ?? []).join(", "),
  contacts: d.reviewer_contacts ?? "",
  devops: (d.devops_contacts ?? []).join(", "),
  docs: (d.context_docs ?? []).join("\n"),
});

export function AutomationProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [loaded, setLoaded] = useState(false);
  const [saved, setSaved] = useState<ReturnType<typeof snapshotOf> | null>(null);
  const [values, setValuesState] = useState<PRAgentDefaults | null>(null);
  const [emails, setEmails] = useState("");
  const [reviewers, setReviewers] = useState("");
  const [contacts, setContacts] = useState("");
  const [docs, setDocs] = useState("");
  const [devops, setDevops] = useState("");
  const [presets, setPresets] = useState<AuthoringPreset[]>([]);
  const [resolved, setResolved] = useState<AgentRuntimeResolved | null>(null);
  const [summary, setSummary] = useState<PRAgentSummary | null>(null);
  const [repos, setRepos] = useState<RepoRegistration[]>([]);
  const [reposLoading, setReposLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const apply = useCallback((d: PRAgentDefaults) => {
    const snap = snapshotOf(d);
    setSaved(snap);
    setValuesState(d);
    setEmails(snap.emails);
    setReviewers(snap.reviewers);
    setContacts(snap.contacts);
    setDocs(snap.docs);
    setDevops(snap.devops);
  }, []);

  const refreshRepos = useCallback(async () => {
    try {
      const [s, r] = await Promise.all([getPRAgentSummary(), listRepos()]);
      setSummary(s);
      setRepos(r?.repos ?? []);
    } catch {
      // The pages degrade to their own empty states; a toast for a background
      // refresh would fire on every transient blip.
    } finally {
      setReposLoading(false);
    }
  }, []);

  useEffect(() => {
    getPRAgentDefaults()
      .then(apply)
      .catch(() => setValuesState(null))
      .finally(() => setLoaded(true));
    // A preset list that fails to load costs the shortcut, never the form.
    getAuthoringPresets()
      .then((rows) => setPresets(Array.isArray(rows) ? rows : []))
      .catch(() => setPresets([]));
    // Same rule: a failed resolve costs the placeholders, never the form.
    getAgentRuntime()
      .then(setResolved)
      .catch(() => setResolved(null));
    refreshRepos();
  }, [apply, refreshRepos]);

  const set = useCallback(
    <K extends keyof PRAgentDefaults>(key: K, value: PRAgentDefaults[K]) =>
      setValuesState((v) => (v ? { ...v, [key]: value } : v)),
    []
  );

  const dirty = useMemo(() => {
    if (!saved || !values) return false;
    return (
      JSON.stringify(values) !== JSON.stringify(saved.values) ||
      emails !== saved.emails ||
      reviewers !== saved.reviewers ||
      contacts !== saved.contacts ||
      docs !== saved.docs ||
      devops !== saved.devops
    );
  }, [saved, values, emails, reviewers, contacts, docs, devops]);

  const save = async () => {
    if (!values) return;
    setSaving(true);
    try {
      const next = await savePRAgentDefaults({
        ...values,
        qa_emails: parseList(emails).filter((e) => e.includes("@")),
        reviewers: parseList(reviewers).map((r) => r.replace(/^@/, "")),
        reviewer_contacts: contacts.trim() || null,
        context_docs: parseLines(docs),
        devops_contacts: parseList(devops).map((n) => n.replace(/^@/, "")),
      });
      apply(next);
      getAgentRuntime().then(setResolved).catch(() => {});
      toast.success("Settings saved");
    } catch (e) {
      toast.error("Could not save", e instanceof Error ? e.message : undefined);
    } finally {
      setSaving(false);
    }
  };

  const discard = () => {
    if (saved) apply(saved.values);
  };

  return (
    <AutomationContext.Provider
      value={{
        loaded,
        values,
        set,
        setValues: setValuesState,
        emails,
        setEmails,
        reviewers,
        setReviewers,
        contacts,
        setContacts,
        docs,
        setDocs,
        devops,
        setDevops,
        presets,
        resolved,
        summary,
        repos,
        reposLoading,
        refreshRepos,
        dirty,
        saving,
        save,
        discard,
      }}
    >
      {children}
    </AutomationContext.Provider>
  );
}

/**
 * Shown on every page while anything differs from what is saved, and only
 * then — a permanent save button reads as "you must press this", and one
 * hidden at the bottom of a long page is how edits got lost.
 */
export function SaveBar() {
  const { dirty, saving, save, discard } = useAutomation();
  if (!dirty) return null;
  return (
    <div className="sticky bottom-0 z-10 -mx-1 mt-8 flex flex-wrap items-center gap-3 border-t border-line bg-bg/90 px-1 py-4 backdrop-blur">
      <span className="flex items-center gap-2 text-sm text-ink">
        <span className="size-2 rounded-pill bg-warning" aria-hidden />
        You have unsaved changes
      </span>
      <div className="ml-auto flex items-center gap-2">
        <Button variant="ghost" onClick={discard} disabled={saving}>
          Discard
        </Button>
        <Button onClick={save} loading={saving}>
          Save changes
        </Button>
      </div>
    </div>
  );
}

/* ── Layout pieces ────────────────────────────────────────────────────────── */

/** A titled card: one question, the fields that answer it. */
function Group({
  title,
  description,
  children,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Panel className="p-5">
      <h3 className="text-h3 text-ink">{title}</h3>
      {description && (
        <p className="mt-1 text-sm leading-relaxed text-muted">{description}</p>
      )}
      <div className="mt-5 space-y-5">{children}</div>
    </Panel>
  );
}

/**
 * Settings most people never need, closed by default. Everything inside has a
 * working default, which the placeholders show.
 */
function Advanced({
  title = "Advanced",
  description,
  children,
}: {
  title?: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <details className="group overflow-hidden rounded-xl border border-line bg-surface">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 p-5 transition-colors hover:bg-bg [&::-webkit-details-marker]:hidden">
        <span className="min-w-0">
          <span className="block text-h3 text-ink">{title}</span>
          {description && (
            <span className="mt-1 block text-sm text-muted">{description}</span>
          )}
        </span>
        <ChevronDown
          className="size-4 shrink-0 text-muted transition-transform group-open:rotate-180"
          aria-hidden
        />
      </summary>
      <div className="space-y-6 border-t border-line p-5">{children}</div>
    </details>
  );
}

/** A number box where blank means "use the default shown". */
function NumberField({
  id,
  label,
  hint,
  value,
  placeholder,
  min,
  max,
  onChange,
}: {
  id: string;
  label: string;
  hint?: string;
  value: number | null | undefined;
  placeholder?: number | string | null;
  min?: number;
  max?: number;
  onChange: (v: number | null) => void;
}) {
  return (
    <Field label={label} htmlFor={id} hint={hint}>
      <Input
        id={id}
        type="number"
        min={min}
        max={max}
        placeholder={placeholder == null ? "" : String(placeholder)}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
      />
    </Field>
  );
}

/** Loading and failure states shared by every page that reads the defaults. */
function useLoadedValues(): { gate: ReactNode | null; values: PRAgentDefaults | null } {
  const { loaded, values } = useAutomation();
  if (!loaded) {
    return {
      values: null,
      gate: (
        <div className="space-y-3">
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ),
    };
  }
  if (!values) {
    return {
      values: null,
      gate: (
        <Notice tone="danger" title="Could not load your settings">
          The backend did not answer. Try again once it is running.
        </Notice>
      ),
    };
  }
  return { values, gate: null };
}


/* ── Coding agent ─────────────────────────────────────────────────────────── */

export function AgentSettings() {
  const { values, gate } = useLoadedValues();
  const { set, setValues, presets, resolved } = useAutomation();
  if (gate || !values) return gate;

  const autonomous = values.authoring_mode === "autonomous";

  // Model and reasoning are per driver, because neither value carries across:
  // a model name is one provider's catalogue entry, and the three CLIs spell
  // reasoning three different ways. Only the selected driver's fields are
  // shown; the others stay in form state and are saved untouched, so
  // switching driver and back does not quietly wipe what you set.
  const selectedDriver = values.authoring_driver ?? resolved?.driver ?? "none";
  const capability = (resolved?.drivers ?? []).find(
    (d) => d.name === selectedDriver
  );
  const driverOptions = capability
    ? values.authoring_driver_options?.[capability.name] ?? {}
    : {};
  const setDriverOption = (key: "model" | "effort", value: string) => {
    if (!capability) return;
    set("authoring_driver_options", {
      ...(values.authoring_driver_options ?? {}),
      [capability.name]: { ...driverOptions, [key]: value || null },
    });
  };

  return (
    <div className="space-y-5">
      {/* A preset writes these dials into the form and nothing else. Every one
          of them stays visible and editable below, and the backend resolver
          remains the only thing that decides what a run does. */}
      <Group
        title="Who writes the code?"
        description="The default for new tickets. You can still switch any single ticket from its card on the Work page."
      >
        {presets.length > 0 ? (
          <div className="grid gap-3 sm:grid-cols-2">
            {presets.map((preset) => {
              const active = values.authoring_mode === preset.values.authoring_mode;
              const modified = active && !matchesPreset(preset, values);
              return (
                <button
                  key={preset.name}
                  type="button"
                  aria-pressed={active}
                  onClick={() =>
                    setValues({
                      ...values,
                      ...preset.values,
                      preset_label: preset.name,
                    })
                  }
                  className={cn(
                    "rounded-lg border p-4 text-left transition-colors",
                    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    active
                      ? "border-accent bg-accent-soft"
                      : "border-line bg-surface hover:border-line-strong"
                  )}
                >
                  <span className="flex items-center gap-2">
                    {preset.values.authoring_mode === "autonomous" ? (
                      <Bot className="size-4 shrink-0 text-accent-strong" aria-hidden />
                    ) : (
                      <UserRound className="size-4 shrink-0 text-subtle" aria-hidden />
                    )}
                    <span className="text-h3 text-ink">{preset.label}</span>
                    {active && !modified && (
                      <Check className="ml-auto size-4 text-accent-strong" aria-hidden />
                    )}
                    {modified && (
                      <span className="ml-auto text-xs font-normal text-muted">
                        customised
                      </span>
                    )}
                  </span>
                  <span className="mt-1.5 block text-sm leading-relaxed text-muted">
                    {preset.description}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="text-sm text-muted">
            Currently:{" "}
            <strong className="text-ink">
              {autonomous ? "the agent writes it" : "you write it"}
            </strong>
            .
          </p>
        )}

        {/* The one claim a user must not find in a changelog. */}
        {autonomous && (
          <Notice
            tone="warning"
            icon={<AlertTriangle aria-hidden />}
            title="Your code leaves this machine"
          >
            Code review and security checks run on your local model. The coding
            agent does not: it sends the ticket, the Slack discussion and your
            source to its own online model. Check that provider&apos;s data terms
            before using it on private code.
          </Notice>
        )}
      </Group>

      {/* Both switches are checked: a work item in "You write it" stays
          untouched however many of these are on. Review and testing default
          on because both fired automatically before they were settings;
          assignment defaults off. */}
      <Group
        title="When should the agent start on its own?"
        description={
          autonomous
            ? "Turn all three on and nobody needs to press a button between a ticket being assigned and the testers signing off."
            : "These only apply to tickets set to “Agent writes it”."
        }
      >
        <CheckboxRow
          id="auto-start-assignment"
          checked={values.auto_start_on_assignment}
          onCheckedChange={(v) => set("auto_start_on_assignment", v)}
          label="When a ticket is assigned to me"
          hint="Picks up one new ticket every few minutes, so a big batch doesn't open a pile of pull requests at once."
        />
        <CheckboxRow
          id="auto-start-review"
          checked={values.auto_start_on_review}
          onCheckedChange={(v) => set("auto_start_on_review", v)}
          label="When a reviewer asks for changes"
          hint="Pushes the fix to the same pull request. Off: the ticket card shows a “Rework” button instead."
        />
        <CheckboxRow
          id="auto-start-qa"
          checked={values.auto_start_on_qa}
          onCheckedChange={(v) => set("auto_start_on_qa", v)}
          label="When testers report it's broken"
          hint="Opens a new pull request with the tester's feedback. Off: the card shows a “Fix after testing” button instead."
        />
        <CheckboxRow
          id="auto-start-checks"
          checked={values.auto_start_on_checks}
          onCheckedChange={(v) => set("auto_start_on_checks", v)}
          label="Its checks fail, or it conflicts"
          hint="Up to three repairs to the same pull request. Then it is yours."
        />
        <CheckboxRow
          id="auto-start-deploy"
          checked={values.auto_start_on_deploy}
          onCheckedChange={(v) => set("auto_start_on_deploy", v)}
          label="A deployment fails"
          hint="Reads the log and opens a pull request with the fix."
        />
        <CheckboxRow
          id="split-without-asking"
          checked={values.split_without_asking}
          onCheckedChange={(v) => set("split_without_asking", v)}
          label="Split large tasks without asking me"
          hint="Opens an issue for each part. Off, it shows you the parts first."
        />
      </Group>

      <Group
        title="Coding tool"
        description="Which tool writes the code. It uses its own login on this machine (for example claude login), so no API key is stored here."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tool" htmlFor="rt-driver">
            <Select
              id="rt-driver"
              value={values.authoring_driver ?? ""}
              onChange={(e) => set("authoring_driver", e.target.value || null)}
            >
              <option value="">
                Default{resolved ? ` (${resolved.driver})` : ""}
              </option>
              <option value="claude">Claude Code</option>
              <option value="codex">Codex</option>
              <option value="opencode">OpenCode</option>
              <option value="none">None — never write code</option>
            </Select>
          </Field>

          <Field
            label="What it may see"
            htmlFor="rt-context"
            hint="“Ticket only” leaves out Slack discussion. Results are usually worse."
          >
            <Select
              id="rt-context"
              value={values.authoring_context ?? ""}
              onChange={(e) => set("authoring_context", e.target.value || null)}
            >
              <option value="">
                Default{resolved ? ` (${resolved.context_mode === "ticket_only" ? "ticket only" : "ticket + discussion"})` : ""}
              </option>
              <option value="full">Ticket + Slack discussion</option>
              <option value="ticket_only">Ticket only</option>
            </Select>
          </Field>
        </div>

        {capability && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Model"
              htmlFor="rt-driver-model"
              hint={`Leave on default unless you want every attempt to use the same model.`}
            >
              {/* A dropdown of what the CLI actually offers, plus a custom
                  entry: a model id that does not exist is a failed attempt,
                  and a stale list must not be a dead end. */}
              <Select
                id="rt-driver-model"
                value={
                  !driverOptions.model
                    ? ""
                    : capability.model_choices.includes(driverOptions.model)
                      ? driverOptions.model
                      : CUSTOM_MODEL
                }
                onChange={(e) =>
                  setDriverOption(
                    "model",
                    e.target.value === CUSTOM_MODEL ? " " : e.target.value
                  )
                }
              >
                <option value="">Default ({capability.label} decides)</option>
                {capability.model_choices.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
                <option value={CUSTOM_MODEL}>Other…</option>
              </Select>
              {driverOptions.model != null &&
                driverOptions.model !== "" &&
                !capability.model_choices.includes(driverOptions.model) && (
                  <Input
                    aria-label={`Custom model id for ${capability.label}`}
                    className="mt-2 font-mono text-xs"
                    placeholder="model id, exactly as the tool spells it"
                    value={driverOptions.model.trim()}
                    onChange={(e) => setDriverOption("model", e.target.value)}
                    spellCheck={false}
                  />
                )}
            </Field>

            <Field
              label="Thinking effort"
              htmlFor="rt-driver-effort"
              hint={
                capability.effort_levels.length
                  ? "Higher is slower but more careful."
                  : "This tool has no effort setting."
              }
            >
              <Select
                id="rt-driver-effort"
                value={driverOptions.effort ?? ""}
                disabled={!capability.effort_levels.length}
                onChange={(e) => setDriverOption("effort", e.target.value)}
              >
                <option value="">Default</option>
                {capability.effort_levels.map((level) => (
                  <option key={level} value={level}>
                    {level}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        )}
      </Group>

      <Group
        title="Before a pull request opens"
        description="Checks the agent's work must pass, and who is asked to review it."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Setup command"
            htmlFor="prepare"
            hint="Runs first, e.g. to install dependencies."
          >
            <Input
              id="prepare"
              className="font-mono text-xs"
              placeholder="uv sync"
              value={values.prepare_command ?? ""}
              onChange={(e) => set("prepare_command", e.target.value || null)}
            />
          </Field>
          <Field
            label="Test command"
            htmlFor="test"
            hint="Must pass before the pull request opens. Leave blank to skip."
          >
            <Input
              id="test"
              className="font-mono text-xs"
              placeholder="uv run pytest -q"
              value={values.test_command ?? ""}
              onChange={(e) => set("test_command", e.target.value || null)}
            />
          </Field>
        </div>

        <NumberField
          id="rounds"
          label="Tries before handing back to you"
          hint={`1 first attempt + ${values.autonomous_max_rounds} rework${values.autonomous_max_rounds === 1 ? "" : "s"}. Failed runs count too.`}
          min={0}
          max={10}
          value={values.autonomous_max_rounds}
          onChange={(v) => set("autonomous_max_rounds", v ?? 0)}
        />

        {/* Deliberately not the reviewer list on the Notifications page: that
            one addresses Slack pings, and turning it into a GitHub request
            would notify people who only agreed to be mentioned in a channel. */}
        <Field
          label="Ask these people to review on GitHub"
          htmlFor="rt-pr-reviewers"
          hint="One GitHub username per line. Leave blank to request nobody."
        >
          <Textarea
            id="rt-pr-reviewers"
            mono
            rows={2}
            placeholder={
              resolved?.pr_reviewers?.length
                ? resolved.pr_reviewers.join("\n")
                : "senior-dev\ntech-lead"
            }
            value={values.autonomous_pr_reviewers ?? ""}
            onChange={(e) => set("autonomous_pr_reviewers", e.target.value || null)}
            spellCheck={false}
          />
        </Field>
      </Group>

      <Advanced
        title="Advanced"
        description="Size limits, commit author and the raw command. The defaults work for most teams."
      >
        {/* Reviewer attention is what this mode spends; a run over any of
            these is refused and recorded, not retried smaller. */}
        <div>
          <Kicker>Limits</Kicker>
          <p className="mt-1.5 text-sm text-muted">
            A run that goes over any limit is stopped and handed back to you.
          </p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <NumberField
              id="rt-at-once"
              label="Tasks at the same time"
              min={1}
              max={8}
              placeholder={2}
              value={values.authoring_at_once}
              onChange={(v) => set("authoring_at_once", v)}
            />
            <NumberField
              id="rt-timeout"
              label="Time limit (seconds)"
              min={60}
              max={7200}
              placeholder={resolved?.timeout_seconds}
              value={values.authoring_timeout_seconds}
              onChange={(v) => set("authoring_timeout_seconds", v)}
            />
            <NumberField
              id="rt-files"
              label="Max files changed"
              min={1}
              max={500}
              placeholder={resolved?.max_changed_files}
              value={values.max_changed_files}
              onChange={(v) => set("max_changed_files", v)}
            />
            <NumberField
              id="rt-lines"
              label="Max lines changed"
              min={1}
              max={100000}
              placeholder={resolved?.max_changed_lines}
              value={values.max_changed_lines}
              onChange={(v) => set("max_changed_lines", v)}
            />
            <NumberField
              id="rt-open"
              label="Open PRs per repo"
              min={0}
              max={50}
              placeholder={resolved?.max_open_prs}
              value={values.max_open_autonomous_prs}
              onChange={(v) => set("max_open_autonomous_prs", v)}
            />
          </div>
        </div>

        {/* Also how a person's commits are told apart from a previous
            attempt's — a human commit hands the work item back. */}
        <div className="border-t border-line pt-5">
          <Kicker>Commit author</Kicker>
          <p className="mt-1.5 text-sm text-muted">
            The name on the agent&apos;s commits. Don&apos;t change it while the
            agent is working on a ticket.
          </p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="Name" htmlFor="rt-agent-name">
              <Input
                id="rt-agent-name"
                placeholder={resolved?.agent_name}
                value={values.agent_commit_name ?? ""}
                onChange={(e) => set("agent_commit_name", e.target.value || null)}
              />
            </Field>
            <Field label="Email" htmlFor="rt-agent-email">
              <Input
                id="rt-agent-email"
                className="font-mono text-xs"
                placeholder={resolved?.agent_email}
                value={values.agent_commit_email ?? ""}
                onChange={(e) => set("agent_commit_email", e.target.value || null)}
                spellCheck={false}
              />
            </Field>
          </div>
        </div>

        <div className="space-y-4 border-t border-line pt-5">
          <Kicker>Command</Kicker>
          <Field
            label="Model override (all tools)"
            htmlFor="rt-model"
            hint="Older setting. Prefer the Model box above."
          >
            <Input
              id="rt-model"
              className="font-mono text-xs"
              placeholder={resolved?.model || "the tool's own"}
              value={values.authoring_model ?? ""}
              onChange={(e) => set("authoring_model", e.target.value || null)}
              spellCheck={false}
            />
          </Field>
          <Field
            label="Custom command"
            htmlFor="rt-command"
            hint="{prompt} and {workspace} are filled in. Ignored if it runs a different tool from the one selected."
          >
            <Input
              id="rt-command"
              className="font-mono text-xs"
              placeholder={resolved?.command || "opencode run --prompt-file {prompt}"}
              value={values.authoring_command ?? ""}
              onChange={(e) => set("authoring_command", e.target.value || null)}
              spellCheck={false}
            />
          </Field>
        </div>
      </Advanced>
    </div>
  );
}

/* ── Notifications ────────────────────────────────────────────────────────── */

export function PeopleSettings() {
  const { values, gate } = useLoadedValues();
  const {
    set,
    emails,
    setEmails,
    reviewers,
    setReviewers,
    contacts,
    setContacts,
    devops,
    setDevops,
  } = useAutomation();
  if (gate || !values) return gate;

  /**
   * Contact lines whose first field is not one of the configured reviewers.
   *
   * The parser reads that field as the GitHub login, so a line starting with
   * an address is stored against a "login" that matches nobody. Nothing
   * errors; the reviewer just silently shows as having no contact.
   */
  const reviewerLogins = new Set(
    parseList(reviewers).map((r) => r.replace(/^@/, "").toLowerCase())
  );
  const unmatched = contacts
    .split("\n")
    .map((line) => line.split(",")[0]?.trim().replace(/^@/, "") ?? "")
    .filter((login) => login && !reviewerLogins.has(login.toLowerCase()));

  return (
    <div className="space-y-5">
      <Group
        title="Slack"
        description="Where Locus posts updates. A repository can use its own channel instead."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Updates channel"
            htmlFor="slack-channel"
            hint="Analysis summaries and merges."
          >
            <Input
              id="slack-channel"
              placeholder="#dev-updates"
              value={values.slack_channel ?? ""}
              onChange={(e) => set("slack_channel", e.target.value)}
            />
          </Field>
          <Field
            label="Review requests channel"
            htmlFor="review-channel"
            hint="Leave blank to use the updates channel."
          >
            <Input
              id="review-channel"
              placeholder="#code-review"
              value={values.review_slack_channel ?? ""}
              onChange={(e) => set("review_slack_channel", e.target.value)}
            />
          </Field>
        </div>
      </Group>

      <Group
        title="Reviewers"
        description="Who gets pinged when a pull request needs a review."
      >
        <Field
          label="Reviewers' GitHub usernames"
          htmlFor="reviewers"
          hint="Separate with commas. Reviews from anyone else are still recorded."
        >
          <Input
            id="reviewers"
            placeholder="senior-dev, tech-lead"
            value={reviewers}
            onChange={(e) => setReviewers(e.target.value)}
          />
        </Field>

        {/* A GitHub login is not a Slack handle and not an address. Without
            this the dashboard can say a review was requested but not who was
            actually reached. */}
        <Field
          label="How to reach them (optional)"
          htmlFor="contacts"
          hint="One line per reviewer: GitHub username, @slack-handle, email."
        >
          <Textarea
            id="contacts"
            mono
            rows={3}
            placeholder={"senior-dev, @sr-dev, sr@company.com\ntech-lead, @lead, lead@company.com"}
            value={contacts}
            onChange={(e) => setContacts(e.target.value)}
          />
        </Field>

        {unmatched.length > 0 && (
          <Notice tone="warning" icon={<AlertTriangle aria-hidden />}>
            {unmatched.map((c) => `“${c}”`).join(", ")}{" "}
            {unmatched.length === 1 ? "isn't" : "aren't"} in the reviewer list
            above, so {unmatched.length === 1 ? "it" : "they"} will be ignored.
            Each line must start with a reviewer&apos;s GitHub username, e.g.{" "}
            <strong className="font-mono">
              {(parseList(reviewers)[0] || "login").trim()}, {unmatched[0]}
            </strong>
            .
          </Notice>
        )}
      </Group>

      <Group
        title="Testing team"
        description="Emailed after every merge and asked whether the change works."
      >
        <Field
          label="Tester emails"
          htmlFor="qa-emails"
          hint="Separate with commas."
        >
          <Input
            id="qa-emails"
            placeholder="qa@company.com, lead@company.com"
            value={emails}
            onChange={(e) => setEmails(e.target.value)}
          />
        </Field>
      </Group>

      <Group
        title="DevOps team"
        description="Asked to deploy once the testers pass a change. A task is then done when it is live."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="DevOps channel"
            htmlFor="devops-channel"
            hint="Blank if nothing is deployed."
          >
            <Input
              id="devops-channel"
              placeholder="#deploys"
              value={values.devops_slack_channel ?? ""}
              onChange={(e) =>
                set("devops_slack_channel", e.target.value || null)
              }
            />
          </Field>
          <Field
            label="Names"
            htmlFor="devops-names"
            hint="Separate with commas."
          >
            <Input
              id="devops-names"
              placeholder="asha, ravi"
              value={devops}
              onChange={(e) => setDevops(e.target.value)}
            />
          </Field>
        </div>
      </Group>

      <Group
        title="Environments"
        description="The names under Deployments on GitHub."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Staging environment"
            htmlFor="staging-env"
            hint="The testers are asked once it is there."
          >
            <Input
              id="staging-env"
              placeholder="None"
              value={values.staging_environment ?? ""}
              onChange={(e) =>
                set("staging_environment", e.target.value || null)
              }
            />
          </Field>
          <Field
            label="Production environment"
            htmlFor="production-env"
            hint="Locus checks that the change is live."
          >
            <Input
              id="production-env"
              placeholder="production"
              value={values.production_environment ?? ""}
              onChange={(e) =>
                set("production_environment", e.target.value || null)
              }
            />
          </Field>
        </div>
      </Group>

      <Group title="Colleagues">
        <CheckboxRow
          id="answer-questions"
          checked={values.answer_questions}
          onCheckedChange={(v) => set("answer_questions", v)}
          label="Answer questions about my tasks"
          hint="When someone tags you or writes to you in Slack about a ticket. Your notes and private messages stay out."
        />
      </Group>
    </div>
  );
}

/* ── Review & merge ───────────────────────────────────────────────────────── */

export function MergeSettings() {
  const { values, gate } = useLoadedValues();
  const { set, docs, setDocs, summary } = useAutomation();
  if (gate || !values) return gate;
  const docsConnected = !!summary?.docs_connected;

  return (
    <div className="space-y-5">
      <Group
        title="When a review approves"
      >
        <CheckboxRow
          id="auto-merge"
          checked={values.auto_merge_on_approval}
          onCheckedChange={(v) => set("auto_merge_on_approval", v)}
          label="Merge automatically"
          hint="Only when CI is green, there are no conflicts and no confirmed security issue. If held, the reason is posted to Slack."
        >
          <Select
            selectSize="sm"
            aria-label="Merge method"
            value={values.merge_method}
            disabled={!values.auto_merge_on_approval}
            onChange={(e) => set("merge_method", e.target.value as MergeMethod)}
            className="w-28"
          >
            <option value="squash">squash</option>
            <option value="merge">merge</option>
            <option value="rebase">rebase</option>
          </Select>
        </CheckboxRow>
      </Group>

      <Group title="After merging">
        <CheckboxRow
          id="close-issues"
          checked={values.close_issues_on_merge}
          onCheckedChange={(v) => set("close_issues_on_merge", v)}
          label="Close linked GitHub issues"
          hint="Only issues the pull request says it closes."
        />
        <CheckboxRow
          id="qa-signoff"
          checked={values.close_on_qa_signoff}
          onCheckedChange={(v) => set("close_on_qa_signoff", v)}
          label="Wait for testers before closing the ticket"
          hint="The ticket closes when a tester confirms it works. If nobody replies for 3 days, it shows up under Needs you."
        />
        <Field
          label="Move Jira tickets to"
          htmlFor="jira-status"
          hint="Tickets only ever move forward."
          className="max-w-xs"
        >
          <Input
            id="jira-status"
            placeholder="Done"
            value={values.jira_done_status}
            onChange={(e) => set("jira_done_status", e.target.value)}
          />
        </Field>
      </Group>

      <Group title="Keep everyone in the loop">
        <CheckboxRow
          id="export-docs"
          checked={values.export_to_docs}
          disabled={!docsConnected}
          onCheckedChange={(v) => set("export_to_docs", v)}
          label={
            <>
              Write a full report to Google Docs
              {!docsConnected && (
                <span className="ml-1.5 font-normal text-subtle">
                  connect Google Docs first
                </span>
              )}
            </>
          }
          hint="Linked from the review request and the tester email."
        />
        <div className="space-y-3">
          <CheckboxRow
            id="board-sync"
            checked={values.project_board_sync}
            onCheckedChange={(v) => set("project_board_sync", v)}
            label="Move GitHub Projects cards as work progresses"
            hint="Needs the “project” permission when you connect GitHub."
          />
          {values.project_board_sync && (
            <div className="pl-8">
              <Field
                label="Custom column names (optional)"
                htmlFor="column-map"
                hint="One “stage: column” per line. Leave blank for the default columns."
              >
                <Textarea
                  id="column-map"
                  mono
                  rows={3}
                  placeholder={"in_review: In review\ntesting: QA\ndone: Done"}
                  value={values.project_column_map ?? ""}
                  onChange={(e) => set("project_column_map", e.target.value || null)}
                />
              </Field>
            </div>
          )}
        </div>
      </Group>

      <Group
        title="Team guidelines"
        description="Documents every review is checked against, such as a style guide or security policy."
      >
        <Field
          label="Google Docs links"
          htmlFor="context-docs"
          hint={
            docsConnected
              ? "One per line. A repository's own documents are added to these."
              : "Connect Google Docs to use this."
          }
        >
          <Textarea
            id="context-docs"
            mono
            rows={3}
            disabled={!docsConnected}
            placeholder={"https://docs.google.com/document/d/.../edit"}
            value={docs}
            onChange={(e) => setDocs(e.target.value)}
          />
        </Field>
      </Group>
    </div>
  );
}

/* ── Calendar ─────────────────────────────────────────────────────────────── */

export function CalendarSettings() {
  const { values, gate } = useLoadedValues();
  const { set, resolved } = useAutomation();
  if (gate || !values) return gate;

  // Per-user dials on a per-user agent. The loop still ticks on its own
  // clock; a user is swept when their own interval has elapsed.
  return (
    <Group
      title="Conflict checks"
      description="How often your calendar is checked for clashes, and how far ahead."
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <NumberField
          id="rt-sweep"
          label="Check every (minutes)"
          min={5}
          max={1440}
          placeholder={resolved?.calendar_sweep_minutes}
          value={values.calendar_sweep_minutes}
          onChange={(v) => set("calendar_sweep_minutes", v)}
        />
        <NumberField
          id="rt-lookahead"
          label="Look ahead (days)"
          min={1}
          max={90}
          placeholder={resolved?.calendar_lookahead_days}
          value={values.calendar_lookahead_days}
          onChange={(v) => set("calendar_lookahead_days", v)}
        />
      </div>
    </Group>
  );
}

/* ── Readiness ────────────────────────────────────────────────────────────── */

function Capability({ cap }: { cap: CapabilityStatus }) {
  return (
    <li className="flex items-start gap-2 text-sm" title={cap.hint}>
      {cap.available ? (
        <Check className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden />
      ) : (
        <X className="mt-0.5 size-3.5 shrink-0 text-subtle" aria-hidden />
      )}
      <span className={cap.available ? "text-ink" : "text-subtle"}>
        {cap.label}
      </span>
    </li>
  );
}

/**
 * One service and the individual capabilities it provides.
 *
 * A flat "connected" pill is too coarse: Slack with only a bot token can post
 * but cannot search, and that is exactly the case that silently produces thin
 * results. Each capability is listed so the gap is visible.
 */
function ServicePanel({ service }: { service: ServiceStatus }) {
  const missing = service.capabilities.filter((c) => !c.available);
  // Amber means something a run needs is unavailable — not merely that an
  // optional capability is off. Toning every partially-configured service as a
  // warning turned the whole section yellow and made the one real problem
  // indistinguishable from two ordinary ones.
  const missingRequired = missing.some((c) => c.required);
  const tone = !service.connected
    ? service.required
      ? "danger"
      : "quiet"
    : missingRequired
      ? "warning"
      : "default";

  return (
    <Panel tone={tone} className="p-4">
      <div className="flex items-center gap-2">
        {!service.connected ? (
          <X
            className={cn(
              "size-4 shrink-0",
              service.required ? "text-danger" : "text-subtle"
            )}
            aria-hidden
          />
        ) : missingRequired ? (
          <AlertTriangle className="size-4 shrink-0 text-warning" aria-hidden />
        ) : (
          <Check className="size-4 shrink-0 text-success" aria-hidden />
        )}
        <h4 className="text-h3 text-ink">{service.label}</h4>
        {service.required && <Badge tone="outline">required</Badge>}
        {service.connected && missing.length > 0 && !missingRequired && (
          <span className="ml-auto text-xs text-subtle">
            {missing.length} optional off
          </span>
        )}
      </div>
      <ul className="mt-2.5 space-y-1.5">
        {service.capabilities.map((cap) => (
          <Capability key={cap.key} cap={cap} />
        ))}
      </ul>
    </Panel>
  );
}

/* ── Repositories ─────────────────────────────────────────────────────────── */

function RegisterDialog({
  open,
  onClose,
  onDone,
}: {
  open: boolean;
  onClose: () => void;
  onDone: (reg: RepoRegistration) => void;
}) {
  const toast = useToast();
  const [repo, setRepo] = useState("");
  const [channel, setChannel] = useState("");
  const [devopsChannel, setDevopsChannel] = useState("");
  const [devopsNames, setDevopsNames] = useState("");
  const [staging, setStaging] = useState("");
  const [production, setProduction] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!repo.trim()) return;
    setBusy(true);
    try {
      // Only the fields that are genuinely per-repo. Everything else
      // inherits from the defaults above — the old form asked for all twenty
      // again here, which implied they had to be re-entered per repository.
      const reg = await registerRepo({
        repo: repo.trim(),
        slackChannel: channel.trim() || undefined,
        devopsSlackChannel: devopsChannel.trim() || undefined,
        devopsContacts: parseList(devopsNames).map((n) => n.replace(/^@/, "")),
        stagingEnvironment: staging.trim() || undefined,
        productionEnvironment: production.trim() || undefined,
      });
      onDone(reg);
      setRepo("");
      setChannel("");
      setDevopsChannel("");
      setDevopsNames("");
      setStaging("");
      setProduction("");
    } catch (err) {
      toast.error(
        "Could not register",
        err instanceof Error ? err.message : undefined
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Add a repository"
      description="GitHub will notify Locus about this repository so every pull request is reviewed automatically. Your settings already apply to it."
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="register-repo"
            loading={busy}
            disabled={!repo.trim()}
          >
            Add
          </Button>
        </>
      }
    >
      <form id="register-repo" onSubmit={submit} className="space-y-4">
        <Field label="Repository" htmlFor="repo" required>
          <Input
            id="repo"
            data-autofocus
            placeholder="owner/repo"
            className="font-mono"
            spellCheck={false}
            value={repo}
            onChange={(e) => setRepo(e.target.value)}
            required
          />
        </Field>
        <Field
          label="Slack channel"
          htmlFor="repo-channel"
          hint="Overrides your default summary channel for this repository only."
        >
          <Input
            id="repo-channel"
            placeholder="#team-api"
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
          />
        </Field>
        <details className="space-y-4">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Deployment (blank follows your settings)
          </summary>
          {(
            [
              ["repo-devops", "DevOps channel", devopsChannel, setDevopsChannel],
              ["repo-names", "DevOps names", devopsNames, setDevopsNames],
              ["repo-staging", "Staging environment", staging, setStaging],
              ["repo-production", "Production environment", production, setProduction],
            ] as const
          ).map(([id, label, value, change]) => (
            <Field key={id} label={label} htmlFor={id} className="mt-3">
              <Input id={id} value={value} onChange={(e) => change(e.target.value)} />
            </Field>
          ))}
        </details>
      </form>
    </Dialog>
  );
}

/**
 * The webhook credentials, shown once.
 *
 * A secret that is displayed once and then unavailable forever needs to be
 * unmissable, so it is a dialog rather than a strip that can be scrolled past.
 */
function WebhookDialog({
  registration,
  onClose,
}: {
  registration: RepoRegistration;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState<string | null>(null);

  const copy = (value: string, key: string) => {
    navigator.clipboard.writeText(value).then(() => {
      setCopied(key);
      setTimeout(() => setCopied(null), 2000);
    });
  };

  const rows: [string, string][] = [
    ["Payload URL", registration.webhook_url ?? ""],
    ["Secret", registration.webhook_secret ?? ""],
  ];

  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title="Add this webhook in GitHub"
      description={`${registration.repo} is registered. The secret below is shown once and cannot be retrieved afterwards.`}
      footer={
        <Button data-autofocus onClick={onClose}>
          I have added it
        </Button>
      }
    >
      <div className="space-y-4">
        {rows.map(([label, value]) => (
          <div key={label}>
            <Kicker>{label}</Kicker>
            <div className="mt-1.5 flex gap-2">
              <code className="scroll-x flex-1 whitespace-nowrap rounded-md border border-line bg-surface-2 px-3 py-2.5 font-mono text-xs text-ink">
                {value}
              </code>
              <IconButton
                label={copied === label ? "Copied" : `Copy ${label.toLowerCase()}`}
                variant="secondary"
                onClick={() => copy(value, label)}
              >
                {copied === label ? (
                  <Check className="text-success" />
                ) : (
                  <Copy />
                )}
              </IconButton>
            </div>
          </div>
        ))}

        <Notice tone="info" icon={<Webhook aria-hidden />}>
          In GitHub: <strong>Settings → Webhooks → Add webhook</strong>. Content
          type <strong className="font-mono">application/json</strong>, and
          select the <strong>Pull requests</strong> and{" "}
          <strong>Pull request reviews</strong> events.
        </Notice>
      </div>
    </Dialog>
  );
}

function RepoRow({
  repo,
  onRemove,
}: {
  repo: RepoRegistration;
  onRemove: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-3.5">
      <span className="font-mono text-sm font-medium text-ink">{repo.repo}</span>

      <div className="flex flex-wrap items-center gap-1.5">
        {repo.slack_channel && <Chip>{repo.slack_channel}</Chip>}
        {(repo.qa_emails?.length ?? 0) > 0 && (
          <Chip mono={false} icon={<Mail />}>
            {repo.qa_emails?.length} QA
          </Chip>
        )}
        {(repo.context_docs?.length ?? 0) > 0 && (
          <Chip mono={false} icon={<FileText />}>
            {repo.context_docs?.length} doc
            {(repo.context_docs?.length ?? 0) === 1 ? "" : "s"}
          </Chip>
        )}
        {repo.export_to_docs && (
          <Chip mono={false} icon={<FileText />}>
            exports
          </Chip>
        )}
        {repo.auto_merge_on_approval && (
          <Badge tone="warning">auto-merge</Badge>
        )}
        {repo.authoring_mode === "autonomous" && (
          <Badge tone="info">autonomous</Badge>
        )}
      </div>

      <IconButton
        label={`Unregister ${repo.repo}`}
        variant="danger-ghost"
        size="sm"
        className="ml-auto"
        onClick={onRemove}
      >
        <Trash2 />
      </IconButton>
    </div>
  );
}

export function RepositorySettings() {
  const toast = useToast();
  const { values, set, resolved, repos, reposLoading, refreshRepos } =
    useAutomation();
  const [registerOpen, setRegisterOpen] = useState(false);
  const [justRegistered, setJustRegistered] = useState<RepoRegistration | null>(
    null
  );
  const [removing, setRemoving] = useState<RepoRegistration | null>(null);

  const confirmRemove = async () => {
    if (!removing) return;
    const target = removing;
    setRemoving(null);
    try {
      await unregisterRepo(target.repo);
      toast.success(`${target.repo} removed`);
      refreshRepos();
    } catch (e) {
      toast.error("Could not remove", e instanceof Error ? e.message : undefined);
    }
  };

  return (
    <div className="space-y-5">
      <Section
        title="Your repositories"
        description="Locus reviews every pull request on these automatically."
        actions={
          <Button size="sm" onClick={() => setRegisterOpen(true)}>
            <Plus aria-hidden />
            Add repository
          </Button>
        }
      >
        {reposLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : repos.length === 0 ? (
          <EmptyState
            compact
            icon={<GitPullRequest aria-hidden />}
            title="No repositories yet"
            description="Add one and Locus will start reviewing its pull requests."
            action={
              <Button size="sm" onClick={() => setRegisterOpen(true)}>
                <Plus aria-hidden />
                Add repository
              </Button>
            }
          />
        ) : (
          <Panel className="divide-y divide-line">
            {repos.map((repo) => (
              <RepoRow key={repo.id} repo={repo} onRemove={() => setRemoving(repo)} />
            ))}
          </Panel>
        )}
      </Section>

      <ManualAnalysis />

      {/* Where the code is and where the agent may write are two different
          questions. A path resolving to Locus's own tree, to something that
          is not a git repository, or to a repo whose origin does not match is
          refused whatever is typed here. */}
      {values && (
        <Advanced
          title="Where your code lives"
          description="Only needed for the coding agent. It always works on a separate copy, never in your own folder."
        >
          <FolderField
            id="rt-code-root"
            label="Folder with your repositories"
            hint="The agent looks for each repo inside this folder."
            placeholder={resolved?.code_root || "E:/Github"}
            value={values.code_root ?? ""}
            onChange={(path) => set("code_root", path)}
          />
          <FolderField
            id="rt-ws-root"
            label="Scratch folder"
            hint="Where the agent's temporary copies go. Blank uses the system temp folder."
            placeholder={resolved?.workspace_root || "system temp"}
            value={values.workspace_root ?? ""}
            onChange={(path) => set("workspace_root", path)}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Work directly in my folder"
              htmlFor="rt-in-place"
              hint="Not recommended: the agent could overwrite your uncommitted work."
            >
              <Select
                id="rt-in-place"
                value={
                  values.allow_in_place == null
                    ? ""
                    : values.allow_in_place
                      ? "on"
                      : "off"
                }
                onChange={(e) =>
                  set(
                    "allow_in_place",
                    e.target.value === "" ? null : e.target.value === "on"
                  )
                }
              >
                <option value="">
                  Default
                  {resolved ? ` (${resolved.allow_in_place ? "on" : "off"})` : ""}
                </option>
                <option value="off">Off — use a separate copy</option>
                <option value="on">On — write in my folder</option>
              </Select>
            </Field>
            <NumberField
              id="rt-ttl"
              label="Keep failed copies for (days)"
              hint="Useful for debugging a failed run."
              min={0}
              max={90}
              placeholder={resolved?.workspace_ttl_days}
              value={values.workspace_ttl_days}
              onChange={(v) => set("workspace_ttl_days", v)}
            />
          </div>
        </Advanced>
      )}

      <RegisterDialog
        open={registerOpen}
        onClose={() => setRegisterOpen(false)}
        onDone={(reg) => {
          setRegisterOpen(false);
          setJustRegistered(reg);
          refreshRepos();
        }}
      />

      {justRegistered?.webhook_secret && (
        <WebhookDialog
          registration={justRegistered}
          onClose={() => setJustRegistered(null)}
        />
      )}

      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        onConfirm={confirmRemove}
        title={`Remove ${removing?.repo ?? ""}?`}
        description="Locus stops acting on its pull requests. Remove the webhook in GitHub too. Past analyses are kept."
        confirmLabel="Remove"
      />
    </div>
  );
}

/* ── Connections page: what each service lets the pipeline do ─────────────── */

export function PipelineReadiness() {
  const { summary, reposLoading } = useAutomation();
  return (
    <Section
      title="What the pipeline can do"
      description="Each connected service and the steps it unlocks. A missing tick means that step is skipped."
    >
      {reposLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {(summary?.services ?? []).map((service) => (
            <ServicePanel key={service.key} service={service} />
          ))}
        </div>
      )}
    </Section>
  );
}

/* ── Repositories page: run one analysis by hand ──────────────────────────── */

function ManualAnalysis() {
  const toast = useToast();
  const [manualRepo, setManualRepo] = useState("");
  const [manualPr, setManualPr] = useState("");
  const [analysing, setAnalysing] = useState(false);

  const runManual = async () => {
    if (!manualRepo.trim() || !manualPr.trim()) return;
    setAnalysing(true);
    try {
      await analyzePR(manualRepo.trim(), Number(manualPr.trim()));
      toast.success(
        "Analysis queued",
        `${manualRepo.trim()}#${manualPr.trim()} will appear under Work when it finishes.`
      );
      setManualPr("");
    } catch (e) {
      toast.error(
        "Could not queue the analysis",
        e instanceof Error ? e.message : undefined
      );
    } finally {
      setAnalysing(false);
    }
  };

  return (
    <Section
      title="Review one pull request now"
      description="Run an analysis without waiting for GitHub. Works on any repository you can read."
    >
      <Panel className="p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <Field label="Repository" htmlFor="manual-repo" className="flex-1">
            <Input
              id="manual-repo"
              placeholder="owner/repo"
              className="font-mono"
              spellCheck={false}
              value={manualRepo}
              onChange={(e) => setManualRepo(e.target.value)}
            />
          </Field>
          <Field label="PR number" htmlFor="manual-pr" className="sm:w-32">
            <Input
              id="manual-pr"
              type="number"
              inputMode="numeric"
              placeholder="412"
              value={manualPr}
              onChange={(e) => setManualPr(e.target.value)}
            />
          </Field>
          <Button
            onClick={runManual}
            loading={analysing}
            disabled={!manualRepo.trim() || !manualPr.trim()}
          >
            {!analysing && <Play aria-hidden />}
            Analyse
          </Button>
        </div>
      </Panel>
    </Section>
  );
}
