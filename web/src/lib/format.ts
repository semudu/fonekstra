import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const tlFormatter = new Intl.NumberFormat("tr-TR", {
  style: "currency",
  currency: "TRY",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const tlCompactFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const numFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

export function formatTL(val: number | null | undefined, masked = false): string {
  if (masked) return "₺••••••";
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return tlFormatter.format(val);
}

export function formatTLParts(
  val: number | null | undefined,
  masked = false
): { main: string; dec: string } {
  if (masked) return { main: "••••••", dec: " ₺" };
  if (val === null || val === undefined || Number.isNaN(val)) return { main: "—", dec: "" };
  const sign = val < 0 ? "-" : "";
  const abs = Math.abs(val);
  const fixed = abs.toFixed(2);
  const [intRaw, decRaw] = fixed.split(".");
  const intFmt = Number(intRaw).toLocaleString("tr-TR");
  return { main: `${sign}${intFmt}`, dec: `,${decRaw} ₺` };
}

export function formatTLCompact(val: number | null | undefined, masked = false): string {
  if (masked) return "₺••••";
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${tlCompactFormatter.format(val)} ₺`;
}

export function formatPct(val: number | null | undefined, withSign = true): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = withSign && val > 0 ? "+" : "";
  return `${sign}%${val.toFixed(2).replace(".", ",")}`;
}

export function formatUnits(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return numFormatter.format(val);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} sn`;
  const m = Math.floor(s / 60);
  const remS = s % 60;
  if (m < 60) return remS > 0 ? `${m} dk ${remS} sn` : `${m} dk`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return remM > 0 ? `${h} sa ${remM} dk` : `${h} sa`;
}

export function formatHoldingDays(days: number | null | undefined): string {
  if (days === null || days === undefined || Number.isNaN(days)) return "—";
  if (days < 0) return "—";
  if (days === 0) return "Aynı gün";
  if (days < 1) return "< 1 gün";
  const d = Math.round(days);
  if (d < 30) return `${d} gün`;
  if (d < 365) {
    const months = Math.floor(d / 30);
    const remDays = d % 30;
    return remDays > 0 ? `${months} ay ${remDays} gün` : `${months} ay`;
  }
  const years = Math.floor(d / 365);
  const remMonths = Math.floor((d % 365) / 30);
  return remMonths > 0 ? `${years} yıl ${remMonths} ay` : `${years} yıl`;
}

export function pnlColorClass(val: number | null | undefined): string {
  if (val === null || val === undefined || Math.abs(val) < 0.005) {
    return "text-[var(--fg-muted)]";
  }
  return val > 0 ? "text-[var(--positive)]" : "text-[var(--negative)]";
}

export const TAX_SOURCE_LABELS: Record<string, string> = {
  tx_override: "İşlem özel",
  portfolio_override: "Portföy özel",
  fund_override: "Fon özel",
  auto_rule: "CBK kuralı",
  default_fallback: "Varsayılan",
};

export const BENCHMARK_META: Record<string, { label: string; color: string }> = {
  PORTFOLIO: { label: "Portföy (TWR)", color: "#0f766e" },
  CPI_TR: { label: "TÜFE (TCMB)", color: "#6366f1" },
  DEPOSIT_TRY: { label: "TL Mevduat", color: "#10b981" },
  USD_TRY: { label: "USD / TRY", color: "#2563eb" },
  EUR_TRY: { label: "EUR / TRY", color: "#0891b2" },
  GOLD_TRY: { label: "Gram Altın", color: "#d97706" },
  BIST100: { label: "BIST 100", color: "#e11d48" },
};

export function formatAumShort(val: number | null | undefined, masked = false): string {
  if (masked) return "•••• ₺";
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1e12) return `${sign}${(abs / 1e12).toFixed(2).replace(".", ",")} trn ₺`;
  if (abs >= 1e9) return `${sign}${(abs / 1e9).toFixed(2).replace(".", ",")} mlr ₺`;
  if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(1).replace(".", ",")} mn ₺`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(0)} bin ₺`;
  return formatTLCompact(val, masked);
}

export function formatSignedFlowShort(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : val < 0 ? "-" : "";
  return `${sign}${formatAumShort(Math.abs(val))}`;
}

export const STOPAJ_LABELS: Record<string, string> = {
  "0": "%0 (HSYF)",
  "17.5": "%17,5",
  bes: "Stopajsız (BES)",
};
