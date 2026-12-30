export const ASSET_CLASS_LABELS: Record<string, string> = {
  equity_domestic: "Yerli Hisse",
  equity_foreign: "Yabancı Hisse",
  equity: "Hisse Senedi",
  bond_gov: "Devlet Tahvili",
  gov_bond: "Devlet Tahvili",
  bond_corp: "Özel Sektör Tahvili",
  corp_bond: "Özel Sektör Tahvili",
  bond: "Tahvil / Bono",
  t_bill: "Hazine Bonosu",
  eurobond: "Eurobond",
  repo: "Ters Repo",
  deposit: "Vadeli Mevduat",
  sukuk: "Kira Sertifikası",
  fund: "Yatırım Fonu",
  etf: "Borsa Yatırım Fonu",
  precious_metal: "Kıymetli Maden",
  gold: "Altın",
  commodity: "Emtia",
  fx_cash: "Döviz Nakit",
  cash: "Nakit",
  cash_collateral: "Nakit Teminat",
  money_market: "Para Piyasası",
  derivative: "Türev Araçlar",
  viop: "VİOP Teminat",
  other: "Diğer",
};

export function formatAssetClass(key: string | null | undefined): string {
  if (!key) return "Diğer";
  const normalized = key.trim().toLowerCase();
  if (!normalized) return "Diğer";
  const mapped = ASSET_CLASS_LABELS[normalized];
  if (mapped) return mapped;
  return normalized
    .split(/[_\s-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function isEquityAssetClass(key: string | null | undefined): boolean {
  if (!key) return false;
  const normalized = key.trim().toLowerCase();
  return normalized.startsWith("equity") || normalized === "stock";
}

export function isFixedIncomeOrCashClass(key: string | null | undefined): boolean {
  if (!key) return false;
  const normalized = key.trim().toLowerCase();
  return (
    normalized.startsWith("bond") ||
    normalized === "gov_bond" ||
    normalized === "corp_bond" ||
    normalized === "t_bill" ||
    normalized === "eurobond" ||
    normalized === "repo" ||
    normalized === "deposit" ||
    normalized === "sukuk" ||
    normalized.startsWith("cash") ||
    normalized === "fx_cash" ||
    normalized === "money_market"
  );
}
