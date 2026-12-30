import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { api, type CatalogFund } from "../../lib/api";

interface FundPickerInputProps {
  value: string;
  onSelect: (code: string, title?: string) => void;
  placeholder?: string;
  className?: string;
}

export function FundPickerInput({
  value,
  onSelect,
  placeholder = "Fon kodu veya adı…",
  className,
}: FundPickerInputProps) {
  const [text, setText] = useState(value);
  const [hits, setHits] = useState<CatalogFund[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setText(value);
  }, [value]);

  useEffect(() => {
    const q = text.trim();
    if (!open || !q) {
      setHits([]);
      return;
    }
    let alive = true;
    const t = window.setTimeout(() => {
      api
        .searchFunds(q, 8)
        .then((res) => {
          if (alive) setHits(res.funds);
        })
        .catch(() => {
          if (alive) setHits([]);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [text, open]);

  return (
    <div className={`relative ${className ?? ""}`}>
      <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2" />
      <input
        className="input pl-8 uppercase font-mono font-semibold text-xs"
        placeholder={placeholder}
        value={text}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          window.setTimeout(() => setOpen(false), 180);
          const clean = text.trim().toUpperCase();
          if (clean && clean !== value) onSelect(clean);
        }}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
      />
      {open && hits.length > 0 && (
        <div className="absolute left-0 right-0 mt-1 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-xl z-30 max-h-56 overflow-y-auto p-1">
          {hits.map((h) => (
            <button
              key={h.fund_code}
              type="button"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                setText(h.fund_code);
                setOpen(false);
                onSelect(h.fund_code, h.title);
              }}
              className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-[var(--surface-subtle)] text-xs flex items-center gap-2 cursor-pointer"
            >
              <span className="font-mono font-semibold shrink-0">{h.fund_code}</span>
              <span className="text-[var(--fg-muted)] truncate">{h.title}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
