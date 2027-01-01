"use client";

import { useCallback, useRef, useState } from "react";
import { CornerLeftUp, Folder, FolderOpen } from "lucide-react";
import { browseFolders, type FolderListing } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { Notice, Skeleton } from "@/components/ui/surface";

/**
 * A folder path, typed or picked.
 *
 * The browser's own folder picker never tells a page where the folder is, and
 * the backend needs exactly that, so this draws a listing the backend makes of
 * the machine Locus runs on — which is why the dialog says whose folders these
 * are. The text box stays: a hidden folder or a network path is only reachable
 * by typing it.
 */
export function FolderField({
  id,
  label,
  hint,
  placeholder,
  value,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  placeholder: string;
  value: string;
  onChange: (path: string | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Only the newest request may draw: a slow drive answering late would
  // otherwise replace the folder opened after it.
  const latest = useRef(0);
  const list = useRef<HTMLUListElement>(null);

  const load = async (path: string, orHome = false) => {
    const request = ++latest.current;
    let problem: string | null = null;
    let next: FolderListing | null = null;
    try {
      next = await browseFolders(path);
    } catch (e) {
      problem = e instanceof Error ? e.message : "Could not open that folder.";
      // A saved path that no longer exists must still leave somewhere to
      // browse from.
      if (orHome) next = await browseFolders("").catch(() => null);
    }
    if (request !== latest.current) return;
    setError(problem);
    if (!next) return;
    setListing(next);
    // The row that was clicked is gone, and focus with it. Without this, Tab
    // would carry on in the page behind the dialog, and a long folder would
    // open scrolled to wherever the last one was.
    if (!orHome) {
      requestAnimationFrame(() => {
        list.current?.scrollTo({ top: 0 });
        list.current?.focus();
      });
    }
  };

  const start = () => {
    setOpen(true);
    setListing(null);
    setError(null);
    void load(value.trim(), true);
  };

  // Stable, because the dialog moves focus again whenever this changes.
  const close = useCallback(() => setOpen(false), []);

  return (
    <Field label={label} htmlFor={id} hint={hint}>
      <div className="flex gap-2">
        <Input
          id={id}
          className="font-mono text-xs"
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value || null)}
          spellCheck={false}
        />
        <Button
          type="button"
          variant="secondary"
          onClick={start}
          aria-label={`Browse for ${label.toLowerCase()}`}
        >
          <FolderOpen aria-hidden />
          Browse
        </Button>
      </div>

      <Dialog
        open={open}
        onClose={close}
        size="lg"
        title={label}
        description="Folders on the computer running Locus."
        footer={
          <>
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button
              type="button"
              disabled={!listing}
              onClick={() => {
                if (listing) onChange(listing.path);
                close();
              }}
            >
              Use this folder
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {error && <Notice tone="danger">{error}</Notice>}
          {listing ? (
            <>
              <div className="flex flex-wrap gap-2">
                {listing.roots.map((root) => (
                  <Button
                    key={root.path}
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() => void load(root.path)}
                  >
                    {root.name}
                  </Button>
                ))}
              </div>
              <p
                className="break-all font-mono text-xs text-ink"
                aria-live="polite"
              >
                {listing.path}
              </p>
              <ul
                ref={list}
                tabIndex={-1}
                aria-label={`Folders in ${listing.path}`}
                className="h-72 max-h-[45vh] divide-y divide-line overflow-y-auto overscroll-contain rounded-xl border border-line outline-none"
              >
                {listing.parent && (
                  <FolderRow
                    icon={<CornerLeftUp aria-hidden />}
                    name="Up one level"
                    onOpen={() => void load(listing.parent ?? "")}
                  />
                )}
                {listing.folders.map((folder) => (
                  <FolderRow
                    key={folder.path}
                    icon={<Folder aria-hidden />}
                    name={folder.name}
                    onOpen={() => void load(folder.path)}
                  />
                ))}
                {listing.folders.length === 0 && (
                  <li className="px-4 py-3 text-sm text-muted">
                    No folders in here.
                  </li>
                )}
              </ul>
              {listing.truncated && (
                <p className="text-xs text-muted">
                  Too many folders to show them all. Type the path instead if
                  yours is missing.
                </p>
              )}
            </>
          ) : (
            !error && <Skeleton className="h-72 w-full" />
          )}
        </div>
      </Dialog>
    </Field>
  );
}

function FolderRow({
  icon,
  name,
  onOpen,
}: {
  icon: React.ReactNode;
  name: string;
  onOpen: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm text-ink transition-colors hover:bg-surface-2 [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted"
      >
        {icon}
        <span className="min-w-0 truncate">{name}</span>
      </button>
    </li>
  );
}
