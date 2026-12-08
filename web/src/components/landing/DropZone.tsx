import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A keyboard-operable file target: a real button that opens the picker, and a drop area for the mouse. */
export function DropZone({ label, hint, accept, icon, disabled, disabledReason, onFiles, className, compact }: {
  label: string;
  hint: string;
  accept?: string;
  icon: ReactNode;
  disabled?: boolean;
  disabledReason?: string;
  onFiles: (files: File[]) => void;
  className?: string;
  /** A small box: the hint moves into the tooltip and the description for assistive technology. */
  compact?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const describedBy = `${label.replace(/\W+/g, "-")}-hint`;
  return (
    <div
      onDragOver={(e) => { if (disabled) return; e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!disabled) onFiles(Array.from(e.dataTransfer.files));
      }}
      className={cn("rounded-xl border border-dashed border-border bg-card/60 transition-colors", over && "border-primary bg-primary/10", disabled && "opacity-60", className)}
    >
      <input
        ref={input}
        type="file"
        multiple
        accept={accept}
        tabIndex={-1}
        aria-hidden="true"
        className="hidden"
        onChange={(e) => {
          const list = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (list.length) onFiles(list);
        }}
      />
      <button
        type="button"
        disabled={disabled}
        aria-describedby={describedBy}
        onClick={() => input.current?.click()}
        title={disabled && disabledReason ? disabledReason : hint}
        className={cn("flex w-full cursor-pointer flex-col items-center gap-1 rounded-xl border-0 bg-transparent px-4 py-5 text-center text-foreground disabled:cursor-not-allowed", compact && "h-full justify-center px-2 py-3")}
      >
        <span aria-hidden="true" className="text-primary">{icon}</span>
        <span className="text-sm font-medium">{label}</span>
        <span id={describedBy} className={compact ? "sr-only" : "text-xs text-muted-foreground"}>{disabled && disabledReason ? disabledReason : hint}</span>
        {compact && disabled && disabledReason ? <span aria-hidden="true" className="text-[11px] text-muted-foreground">{disabledReason}</span> : null}
      </button>
    </div>
  );
}
