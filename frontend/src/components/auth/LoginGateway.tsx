import { useState, type FormEvent } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { useApp } from "../../store";

const DEMO_USER = {
  name: "Analyst",
  email: "demo@billos.app",
  department: "Billing Team",
};

export default function LoginGateway() {
  const { login } = useApp();
  const [email, setEmail] = useState(DEMO_USER.email);
  const [busy, setBusy] = useState(false);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!email.trim() || busy) return;
    setBusy(true);
    setTimeout(() => {
      login({
        ...DEMO_USER,
        email: email.trim(),
      });
    }, 350);
  };

  return (
    <div className="relative flex h-full items-center justify-center overflow-hidden bg-bg px-4">
      <div className="pointer-events-none absolute left-1/2 top-1/3 h-[420px] w-[640px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary/12 blur-[140px]" />
      <div className="pointer-events-none absolute bottom-0 right-0 h-[260px] w-[420px] rounded-full bg-primary/6 blur-[120px]" />

      <div className="animate-fade-up relative w-full max-w-[420px] border border-line bg-surface shadow-2xl shadow-black/30">
        <div className="border-b border-line px-7 pb-5 pt-7">
          <div className="font-heading mt-2 text-[22px] font-semibold tracking-tight text-ink">
            BillOS
          </div>
          <div className="mt-1 text-[12px] leading-relaxed text-ink-3">
            Multi-agent contract intelligence tool
          </div>
        </div>

        <form onSubmit={submit} className="space-y-4 px-7 py-6">
          <div className="relative">
            <input
              id="demo-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder=" "
              autoComplete="off"
              className="peer w-full border border-line bg-surface-2 px-3 pb-2 pt-5 font-mono text-[12.5px] text-ink outline-none transition-colors duration-150 focus:border-primary"
            />
            <label
              htmlFor="demo-email"
              className="pointer-events-none absolute left-3 top-1.5 font-mono text-[9px] uppercase tracking-[0.14em] text-ink-3 peer-focus:text-primary"
            >
              Email
            </label>
          </div>

          <button
            type="submit"
            disabled={busy || !email.trim()}
            className="group flex w-full items-center justify-center gap-2 bg-primary px-4 py-2.5 text-[12px] font-semibold uppercase tracking-wider text-primary-ink transition-all duration-150 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <>
                Enter Workspace
                <ArrowRight
                  size={13}
                  className="transition-transform duration-150 group-hover:translate-x-0.5"
                />
              </>
            )}
          </button>
        </form>

        <div className="flex items-center justify-between border-t border-line px-7 py-3">
          <span className="font-mono text-[9px] uppercase tracking-wider text-ink-3">
            Synthetic Data Only
          </span>
          <span className="font-mono text-[9px] text-ink-3">v1.0 Demo</span>
        </div>
      </div>
    </div>
  );
}
