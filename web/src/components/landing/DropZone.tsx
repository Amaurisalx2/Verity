import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A keyboard-operable file target: a real button that opens the picker, and a drop area for the mouse. */
export function DropZone({ label, hint, accept, icon, disabled, disabledReason, onFiles, className }: {
  label: string;
  hint: string;
  accept?: string;
  icon: ReactNode;
  disabled?: boolean;
  disabledReason?: string;
  onFiles: (files: File[]) => void;
  className?: string;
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
        className="flex w-full cursor-pointer flex-col items-center gap-1 rounded-xl border-0 bg-transparent text-foreground px-4 py-5 text-center disabled:cursor-not-allowed"
      >
        <span aria-hidden="true" className="text-primary">{icon}</span>
        <span className="text-sm font-medium">{label}</span>
        <span id={describedBy} className="text-xs text-muted-foreground">{disabled && disabledReason ? disabledReason : hint}</span>
      </button>
    </div>
  );
}
