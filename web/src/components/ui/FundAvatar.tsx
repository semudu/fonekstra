import { cn } from "../../lib/format";

const CATEGORY_THEMES: Record<string, { fg: string; bg: string; border: string }> = {
  yabanci_hisse: { fg: "#38bdf8", bg: "rgba(56, 189, 248, 0.14)", border: "rgba(56, 189, 248, 0.30)" },
  hisse: { fg: "#818cf8", bg: "rgba(129, 140, 248, 0.15)", border: "rgba(129, 140, 248, 0.32)" },
  altin_gumus: { fg: "#f59e0b", bg: "rgba(245, 158, 11, 0.15)", border: "rgba(245, 158, 11, 0.32)" },
  para_piyasasi: { fg: "#14b8a6", bg: "rgba(20, 184, 166, 0.15)", border: "rgba(20, 184, 166, 0.32)" },
  borclanma: { fg: "#f43f5e", bg: "rgba(244, 63, 94, 0.14)", border: "rgba(244, 63, 94, 0.30)" },
  katilim: { fg: "#10b981", bg: "rgba(16, 185, 129, 0.14)", border: "rgba(16, 185, 129, 0.30)" },
  degisken: { fg: "#a855f7", bg: "rgba(168, 85, 247, 0.14)", border: "rgba(168, 85, 247, 0.30)" },
  fon_sepeti: { fg: "#c084fc", bg: "rgba(192, 132, 252, 0.14)", border: "rgba(192, 132, 252, 0.30)" },
  serbest: { fg: "#60a5fa", bg: "rgba(96, 165, 250, 0.14)", border: "rgba(96, 165, 250, 0.30)" },
  gsyf: { fg: "#06b6d4", bg: "rgba(6, 182, 212, 0.14)", border: "rgba(6, 182, 212, 0.30)" },
  gyf: { fg: "#0ea5e9", bg: "rgba(14, 165, 233, 0.14)", border: "rgba(14, 165, 233, 0.30)" },
  diger: { fg: "#94a3b8", bg: "rgba(148, 163, 184, 0.14)", border: "rgba(148, 163, 184, 0.28)" },
};

const LIGHT_FG: Record<string, string> = {
  yabanci_hisse: "#0284c7",
  hisse: "#4f46e5",
  altin_gumus: "#b45309",
  para_piyasasi: "#0d9488",
  borclanma: "#e11d48",
  katilim: "#059669",
  degisken: "#7e22ce",
  fon_sepeti: "#9333ea",
  serbest: "#2563eb",
  gsyf: "#0891b2",
  gyf: "#0284c7",
  diger: "#475569",
};

interface FundAvatarProps {
  code: string;
  category?: string;
  size?: "sm" | "md";
}

/** Tactile two-tone squircle monogram badge keyed by fund category. */
export function FundAvatar({ code, category, size = "md" }: FundAvatarProps) {
  const key = category && CATEGORY_THEMES[category] ? category : "diger";
  const theme = CATEGORY_THEMES[key];
  const label = (code || "FON").slice(0, 3).toUpperCase();

  return (
    <span
      className={cn(
        "shrink-0 inline-flex items-center justify-center font-mono font-semibold tracking-tight select-none",
        size === "sm"
          ? "w-7 h-7 rounded-lg text-[10px]"
          : "w-9 h-9 rounded-[11px] text-[11px]"
      )}
      style={{
        backgroundColor: theme.bg,
        border: `1px solid ${theme.border}`,
        color: theme.fg,
      }}
      data-light-fg={LIGHT_FG[key]}
      aria-hidden="true"
    >
      <span className="dark:hidden" style={{ color: LIGHT_FG[key] }}>
        {label}
      </span>
      <span className="hidden dark:inline" style={{ color: theme.fg }}>
        {label}
      </span>
    </span>
  );
}
