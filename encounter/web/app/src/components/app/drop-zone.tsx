// Multi-file drop zone (§14.6 Manual tasks, §7.2 uploads). Keyboard: the visible button opens the file picker.
import { FileUp, X } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";
import { Button } from "@/components/ui/button";
import { bytes } from "@/lib/format";
import { cn } from "@/lib/utils";

export function DropZone({
  files, onChange, accept, label = "Drop files here", hint, disabled, className,
}: {
  files: File[];
  onChange: (files: File[]) => void;
  accept?: string;
  label?: string;
  hint?: string;
  disabled?: boolean;
  className?: string;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const add = (list: FileList | null) => {
    if (!list?.length) return;
    const names = new Set(files.map((f) => f.name));
    onChange([...files, ...Array.from(list).filter((f) => !names.has(f.name))]);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!disabled) add(e.dataTransfer.files);
  };
  return (
    <div className={cn("space-y-2", className)}>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        data-testid="drop-zone"
        className={cn(
          "flex flex-col items-center justify-center gap-2 rounded-md border border-dashed px-4 py-6 text-center transition-colors select-none",
          over ? "border-brand bg-teal-soft" : "bg-muted/40",
          disabled && "opacity-60",
        )}
      >
        <FileUp aria-hidden className="size-5 text-muted-foreground" />
        <p className="text-sm">{label}</p>
        {hint && <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>}
        <input
          ref={input}
          id={id}
          type="file"
          multiple
          accept={accept}
          className="sr-only"
          aria-label={label}
          disabled={disabled}
          aria-describedby={hint ? `${id}-hint` : undefined}
          onChange={(e) => {
            add(e.target.files);
            e.target.value = "";
          }}
        />
        <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => input.current?.click()}>
          Choose files
        </Button>
      </div>
      {files.length > 0 && (
        <ul className="divide-y rounded-md border text-[13px]" aria-label="Selected files">
          {files.map((f) => (
            <li key={f.name} className="flex items-center gap-2 px-3 py-1.5">
              <span className="min-w-0 flex-1 truncate" title={f.name}>{f.name}</span>
              <span className="tnum text-xs text-muted-foreground">{bytes(f.size)}</span>
              <Button type="button" size="icon-xs" variant="ghost" aria-label={`Remove ${f.name}`} disabled={disabled} onClick={() => onChange(files.filter((x) => x !== f))}>
                <X aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
