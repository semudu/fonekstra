import { useState } from "react";
import { Lock } from "lucide-react";
import { FonekstraLogo } from "./ui/FonekstraLogo";

interface LockScreenProps {
  onUnlock: (password: string) => Promise<void>;
}

export function LockScreen({ onUnlock }: LockScreenProps) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password) return;
    setBusy(true);
    setErr(null);
    try {
      await onUnlock(password);
      setPassword("");
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Parola hatalı");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] text-[var(--fg)] p-4">
      <div className="card w-full max-w-sm p-7 shadow-xl space-y-5">
        <div className="flex flex-col items-center text-center gap-2.5">
          <div className="relative">
            <FonekstraLogo size={48} className="drop-shadow-sm" />
            <span className="absolute -bottom-1 -right-1 w-5 h-5 rounded-full bg-[var(--surface)] border border-[var(--border)] flex items-center justify-center text-[var(--accent)] shadow-xs">
              <Lock className="w-2.5 h-2.5" />
            </span>
          </div>
          <h1 className="text-lg font-semibold tracking-tight">fonekstra Kasa Kilitli</h1>
          <p className="text-xs text-[var(--fg-muted)] leading-relaxed">
            Kişisel portföy verileriniz yalnızca bu cihazda <b>AES-256-GCM</b> ile şifrelidir.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <input
            type="password"
            className="input text-center"
            placeholder="Parolanız"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoFocus
            required
          />
          {err && <div className="text-xs text-[var(--negative)] text-center">{err}</div>}
          <button type="submit" disabled={busy} className="btn-primary w-full justify-center py-2">
            {busy ? "Açılıyor…" : "Kilidi Aç"}
          </button>
        </form>
      </div>
    </div>
  );
}
