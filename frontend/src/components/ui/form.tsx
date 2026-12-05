"use client";

import * as React from "react";
import { Check, ChevronDown, Minus } from "lucide-react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

/**
 * Form primitives.
 *
 * One control shape, one focus treatment, one way of attaching a label, a hint
 * and an error. The surface this replaces had inputs written inline in six
 * files with six different border/ring/padding combinations, and a `Checkbox`
 * that held its own state and so could not be controlled at all.
 */

/* ── Field ────────────────────────────────────────────────────────────────
   The label/hint/error wrapper. `htmlFor` is threaded through by the caller
   rather than generated, because most of these inputs already have ids that
   other code depends on. The hint is wired with `aria-describedby` at the
   call site via the `describedBy` helper below. */

export function Field({
  label,
  hint,
  error,
  htmlFor,
  required,
  className,
  children,
}: {
  label?: React.ReactNode;
  hint?: React.ReactNode;
  error?: React.ReactNode;
  htmlFor?: string;
  required?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("space-y-1.5", className)}>
      {label && (
        <label
          htmlFor={htmlFor}
          className="block text-sm font-medium text-ink"
        >
          {label}
          {required && (
            <span className="ml-1 text-danger" aria-hidden>
              *
            </span>
          )}
        </label>
      )}
      {children}
      {/* The error replaces the hint rather than stacking beneath it: two
          lines of guidance under one input is where forms start to feel
          cluttered, and the error is always the more urgent of the two. */}
      {error ? (
        <p id={htmlFor ? `${htmlFor}-msg` : undefined} className="text-xs text-danger">
          {error}
        </p>
      ) : hint ? (
        <p id={htmlFor ? `${htmlFor}-msg` : undefined} className="text-xs text-muted">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

/** The id a Field's hint or error is published under, for `aria-describedby`. */
export const describedBy = (id?: string) => (id ? `${id}-msg` : undefined);

/* ── Text inputs ─────────────────────────────────────────────────────────── */

const controlBase = [
  "w-full rounded-md border bg-surface text-ink",
  "placeholder:text-subtle",
  "transition-[border-color,box-shadow] duration-[--dur-fast] ease-[--ease]",
  "hover:border-line-strong",
  "focus-visible:outline-none focus-visible:border-accent",
  "focus-visible:ring-[3px] focus-visible:ring-accent/25",
  "disabled:cursor-not-allowed disabled:opacity-50 disabled:bg-surface-2",
].join(" ");

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
  /** Rendered inside the control on the leading edge, e.g. a search glyph. */
  icon?: React.ReactNode;
  inputSize?: "sm" | "md" | "lg";
}

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, invalid, icon, inputSize = "md", ...props }, ref) => {
    const height =
      inputSize === "sm" ? "h-8 text-xs" : inputSize === "lg" ? "h-12 text-body" : "h-9.5 text-sm";

    const control = (
      <input
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          controlBase,
          height,
          "px-3",
          icon && "pl-9",
          invalid && "border-danger focus-visible:border-danger focus-visible:ring-danger/25",
          className
        )}
        {...props}
      />
    );

    if (!icon) return control;

    return (
      <div className="relative">
        <span
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle [&_svg]:size-4"
          aria-hidden
        >
          {icon}
        </span>
        {control}
      </div>
    );
  }
);
Input.displayName = "Input";

export interface TextareaProps
  extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
  /** Monospace, for the line-oriented config fields (doc urls, column maps). */
  mono?: boolean;
}

const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ className, invalid, mono, ...props }, ref) => (
    <textarea
      ref={ref}
      aria-invalid={invalid || undefined}
      className={cn(
        controlBase,
        "min-h-20 resize-y px-3 py-2.5",
        mono ? "font-mono text-xs leading-relaxed" : "text-sm",
        invalid && "border-danger focus-visible:border-danger focus-visible:ring-danger/25",
        className
      )}
      {...props}
    />
  )
);
Textarea.displayName = "Textarea";

/* ── Select ───────────────────────────────────────────────────────────────
   A themed listbox with the native <select>'s API: `value`, an `onChange`
   that receives `{ target: { value } }`, and <option> children. Callers did
   not change when it replaced the native control.

   The native control was kept at first on the argument that only its chrome
   was wrong. That turned out not to be true: the open list is drawn by the
   operating system, in its own font, colours and light/dark mode, and no CSS
   reaches it in most browsers — so every dropdown in Settings opened as a
   grey system menu on top of a themed page. The behaviour the platform gave
   for free is reimplemented here: arrows, Home/End, Enter/Space, Escape,
   type-ahead, and closing on an outside press.

   The list is portalled and positioned from the trigger, because several
   selects sit inside `overflow-hidden` containers (the Advanced disclosure)
   that would clip an anchored list. */

export interface SelectProps {
  id?: string;
  value?: string | number | readonly string[];
  onChange?: (event: { target: { value: string } }) => void;
  disabled?: boolean;
  className?: string;
  children?: React.ReactNode;
  selectSize?: "sm" | "md";
  "aria-label"?: string;
  "aria-describedby"?: string;
}

interface OptionItem {
  value: string;
  label: string;
  disabled: boolean;
}

/** Flattens an <option>'s children to the text the native control would show. */
const textOf = (node: React.ReactNode): string =>
  React.Children.toArray(node)
    .map((c) =>
      typeof c === "string" || typeof c === "number"
        ? String(c)
        : React.isValidElement<{ children?: React.ReactNode }>(c)
          ? textOf(c.props.children)
          : ""
    )
    .join("");

const optionsOf = (children: React.ReactNode): OptionItem[] =>
  React.Children.toArray(children).flatMap((child) => {
    if (!React.isValidElement<React.OptionHTMLAttributes<HTMLOptionElement>>(child))
      return [];
    if (child.type === React.Fragment)
      return optionsOf((child.props as { children?: React.ReactNode }).children);
    if (child.type !== "option") return [];
    const label = textOf(child.props.children);
    return [
      {
        value: child.props.value == null ? label : String(child.props.value),
        label,
        disabled: !!child.props.disabled,
      },
    ];
  });

const Select = React.forwardRef<HTMLButtonElement, SelectProps>(
  (
    {
      id,
      value,
      onChange,
      disabled,
      className,
      children,
      selectSize = "md",
      "aria-label": ariaLabel,
      "aria-describedby": ariaDescribedBy,
    },
    ref
  ) => {
    const options = optionsOf(children);
    const current = value == null ? "" : String(value);
    const selectedIndex = options.findIndex((o) => o.value === current);
    const selected = options[selectedIndex] ?? options[0];

    const [open, setOpen] = React.useState(false);
    const [active, setActive] = React.useState(0);
    const [rect, setRect] = React.useState<DOMRect | null>(null);
    const triggerRef = React.useRef<HTMLButtonElement | null>(null);
    const listRef = React.useRef<HTMLUListElement | null>(null);
    const typed = React.useRef({ text: "", at: 0 });
    const listId = React.useId();

    const setRefs = (el: HTMLButtonElement | null) => {
      triggerRef.current = el;
      if (typeof ref === "function") ref(el);
      else if (ref) ref.current = el;
    };

    const openList = () => {
      if (disabled) return;
      setRect(triggerRef.current?.getBoundingClientRect() ?? null);
      setActive(Math.max(0, selectedIndex));
      setOpen(true);
    };

    const close = (refocus = true) => {
      setOpen(false);
      if (refocus) triggerRef.current?.focus();
    };

    const choose = (i: number) => {
      const opt = options[i];
      if (!opt || opt.disabled) return;
      if (opt.value !== current) onChange?.({ target: { value: opt.value } });
      close();
    };

    const step = (from: number, dir: 1 | -1) => {
      for (let n = 1; n <= options.length; n++) {
        const i = (from + dir * n + options.length) % options.length;
        if (!options[i].disabled) return i;
      }
      return from;
    };

    // Typing a letter jumps to the next option starting with what was typed,
    // the way a native select does; the buffer resets after a pause.
    const typeAhead = (key: string) => {
      const now = Date.now();
      typed.current.text =
        now - typed.current.at > 600 ? key : typed.current.text + key;
      typed.current.at = now;
      const needle = typed.current.text.toLowerCase();
      const i = options.findIndex(
        (o) => !o.disabled && o.label.toLowerCase().startsWith(needle)
      );
      return i;
    };

    const onKeyDown = (e: React.KeyboardEvent) => {
      if (disabled) return;
      if (!open) {
        if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) {
          e.preventDefault();
          openList();
        } else if (e.key.length === 1) {
          const i = typeAhead(e.key);
          if (i >= 0) onChange?.({ target: { value: options[i].value } });
        }
        return;
      }
      switch (e.key) {
        case "ArrowDown":
          e.preventDefault();
          setActive((a) => step(a, 1));
          break;
        case "ArrowUp":
          e.preventDefault();
          setActive((a) => step(a, -1));
          break;
        case "Home":
          e.preventDefault();
          setActive(step(-1, 1));
          break;
        case "End":
          e.preventDefault();
          setActive(step(options.length, -1));
          break;
        case "Enter":
        case " ":
          e.preventDefault();
          choose(active);
          break;
        case "Escape":
          e.preventDefault();
          close();
          break;
        case "Tab":
          close(false);
          break;
        default:
          if (e.key.length === 1) {
            const i = typeAhead(e.key);
            if (i >= 0) setActive(i);
          }
      }
    };

    // Outside press closes; scrolling or resizing closes too, rather than
    // leaving a list floating where the trigger used to be.
    React.useEffect(() => {
      if (!open) return;
      const onDown = (e: MouseEvent) => {
        const t = e.target as Node;
        if (!triggerRef.current?.contains(t) && !listRef.current?.contains(t))
          close(false);
      };
      const onMove = (e: Event) => {
        if (listRef.current?.contains(e.target as Node)) return;
        close(false);
      };
      document.addEventListener("mousedown", onDown);
      window.addEventListener("scroll", onMove, true);
      window.addEventListener("resize", onMove);
      return () => {
        document.removeEventListener("mousedown", onDown);
        window.removeEventListener("scroll", onMove, true);
        window.removeEventListener("resize", onMove);
      };
    }, [open]);

    React.useEffect(() => {
      if (!open) return;
      listRef.current
        ?.querySelector<HTMLElement>(`[data-index="${active}"]`)
        ?.scrollIntoView({ block: "nearest" });
    }, [open, active]);

    // Opens upwards when there is not room below, as the native list does.
    const maxHeight = 280;
    const below = rect ? window.innerHeight - rect.bottom - 8 : maxHeight;
    const flip = rect ? below < Math.min(maxHeight, 160) && rect.top > below : false;

    return (
      <div className="relative">
        <button
          ref={setRefs}
          id={id}
          type="button"
          role="combobox"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          aria-activedescendant={open ? `${listId}-${active}` : undefined}
          aria-label={ariaLabel}
          aria-describedby={ariaDescribedBy}
          disabled={disabled}
          onClick={() => (open ? close() : openList())}
          onKeyDown={onKeyDown}
          className={cn(
            controlBase,
            "flex cursor-pointer items-center pr-9 text-left",
            selectSize === "sm" ? "h-8 px-2.5 text-xs" : "h-9.5 px-3 text-sm",
            open && "border-accent ring-[3px] ring-accent/25",
            className
          )}
        >
          <span className="truncate">{selected?.label ?? ""}</span>
        </button>
        <ChevronDown
          className={cn(
            "pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle transition-transform",
            open && "rotate-180"
          )}
          aria-hidden
        />

        {open &&
          rect &&
          createPortal(
            <ul
              ref={listRef}
              id={listId}
              role="listbox"
              aria-label={ariaLabel}
              style={{
                position: "fixed",
                left: rect.left,
                minWidth: rect.width,
                maxWidth: Math.max(rect.width, 360),
                maxHeight,
                ...(flip
                  ? { bottom: window.innerHeight - rect.top + 6 }
                  : { top: rect.bottom + 6 }),
              }}
              className="z-50 overflow-y-auto rounded-lg border border-line bg-surface p-1.5 shadow-pop"
            >
              {options.map((opt, i) => {
                const isSelected = opt.value === current;
                return (
                  <li
                    key={`${opt.value}-${i}`}
                    id={`${listId}-${i}`}
                    data-index={i}
                    role="option"
                    aria-selected={isSelected}
                    aria-disabled={opt.disabled || undefined}
                    onMouseEnter={() => !opt.disabled && setActive(i)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => choose(i)}
                    className={cn(
                      "flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-sm text-ink",
                      i === active && "bg-surface-2",
                      isSelected && "font-medium",
                      opt.disabled && "cursor-not-allowed opacity-45"
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{opt.label}</span>
                    {isSelected && (
                      <Check className="size-4 shrink-0 text-accent-strong" aria-hidden />
                    )}
                  </li>
                );
              })}
            </ul>,
            document.body
          )}
      </div>
    );
  }
);
Select.displayName = "Select";

/* ── Checkbox ─────────────────────────────────────────────────────────────
   Fully controlled. The version this replaces kept `checked` in its own
   `useState` and ignored the prop entirely, so the "remember me" box on the
   login page could be ticked visually while the form read `false`. */

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "size"> {
  onCheckedChange?: (checked: boolean) => void;
  indeterminate?: boolean;
}

const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  ({ className, onCheckedChange, onChange, indeterminate, checked, ...props }, ref) => (
    <span className="relative inline-flex size-[18px] shrink-0 items-center justify-center">
      <input
        ref={ref}
        type="checkbox"
        checked={checked}
        onChange={(e) => {
          onChange?.(e);
          onCheckedChange?.(e.target.checked);
        }}
        className="peer absolute inset-0 z-10 m-0 cursor-pointer opacity-0 disabled:cursor-not-allowed"
        {...props}
      />
      <span
        aria-hidden
        className={cn(
          "pointer-events-none flex size-[18px] items-center justify-center rounded-[6px] border border-line-strong bg-surface text-primary-fg",
          "transition-colors duration-[--dur-fast]",
          "peer-hover:border-accent",
          "peer-checked:border-primary peer-checked:bg-primary",
          "peer-focus-visible:ring-[3px] peer-focus-visible:ring-accent/30",
          "peer-disabled:opacity-50",
          // The glyph is a descendant of this span, not a sibling of the
          // input, so `peer-checked:` has to be applied here and reach down
          // into it. Writing it on the icon itself silently does nothing.
          "[&>svg]:scale-50 [&>svg]:opacity-0 [&>svg]:transition",
          "peer-checked:[&>svg]:scale-100 peer-checked:[&>svg]:opacity-100",
          // Indeterminate is a third state, not "unchecked": it has to paint
          // whatever the input's own checked value happens to be.
          indeterminate &&
            "border-primary bg-primary [&>svg]:scale-100 [&>svg]:opacity-100",
          className
        )}
      >
        {indeterminate ? (
          <Minus className="size-3" strokeWidth={3} />
        ) : (
          <Check className="size-3" strokeWidth={3.5} />
        )}
      </span>
    </span>
  )
);
Checkbox.displayName = "Checkbox";

/**
 * A checkbox with its label and explanation, as one clickable row.
 *
 * Most of the settings in this product are a boolean plus a paragraph saying
 * what it costs. Writing that inline every time is how the settings form ended
 * up with four different arrangements of the same two elements.
 */
export function CheckboxRow({
  id,
  label,
  hint,
  checked,
  onCheckedChange,
  disabled,
  children,
}: {
  id: string;
  label: React.ReactNode;
  hint?: React.ReactNode;
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  disabled?: boolean;
  /** Trailing control on the label row, e.g. the merge-method select. */
  children?: React.ReactNode;
}) {
  return (
    <div className={cn("flex gap-3", disabled && "opacity-60")}>
      <span className="mt-0.5">
        <Checkbox
          id={id}
          checked={checked}
          disabled={disabled}
          aria-describedby={hint ? `${id}-hint` : undefined}
          onCheckedChange={onCheckedChange}
        />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <label
            htmlFor={id}
            className={cn(
              "text-sm font-medium text-ink",
              !disabled && "cursor-pointer"
            )}
          >
            {label}
          </label>
          {children}
        </div>
        {hint && (
          <p id={`${id}-hint`} className="mt-1 text-xs leading-relaxed text-muted">
            {hint}
          </p>
        )}
      </div>
    </div>
  );
}

/* ── Switch ───────────────────────────────────────────────────────────────
   For settings that take effect immediately. A checkbox is for something you
   confirm with a Save; a switch is for something already done by the time you
   let go — the theme toggle, not a form field. */

export function Switch({
  checked,
  onCheckedChange,
  label,
  disabled,
  id,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  label: string;
  disabled?: boolean;
  id?: string;
}) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-pill border transition-colors duration-[--dur] ease-[--ease]",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        "disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-primary bg-primary" : "border-line-strong bg-surface-2"
      )}
    >
      <span
        aria-hidden
        className={cn(
          "pointer-events-none block size-4.5 rounded-pill bg-surface shadow-sm transition-transform duration-[--dur] ease-[--ease]",
          checked ? "translate-x-[22px]" : "translate-x-[3px]"
        )}
      />
    </button>
  );
}

export { Input, Textarea, Select, Checkbox };
