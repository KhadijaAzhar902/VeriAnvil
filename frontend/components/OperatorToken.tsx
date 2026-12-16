"use client";
import { useEffect, useState } from "react";
import { DEMO } from "@/lib/demo";
import { getOperatorToken, setOperatorToken } from "@/lib/api";

/** Operator token for execution-control actions. Stored in this browser only (localStorage), sent as a Bearer header. */
function LiveOperatorToken({ onChange }: { onChange?: (has: boolean) => void }) {
  const [val, setVal] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { const t = getOperatorToken(); setVal(t); setSaved(!!t); onChange?.(!!t); }, [onChange]);
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); setOperatorToken(val.trim()); setSaved(!!val.trim()); onChange?.(!!val.trim()); }}>
      <label className="text-xs text-muted" htmlFor="op-token">Operator token</label>
      <input id="op-token" type="password" autoComplete="off" value={val} onChange={(e) => setVal(e.target.value)} placeholder="required to start / cancel runs"
        className="w-52 rounded border border-line bg-bg px-2 py-1 font-mono text-xs outline-none focus:border-accent" />
      <button type="submit" className="rounded border border-line px-2 py-1 text-xs hover:bg-line/60">{saved ? "Update" : "Save"}</button>
      {saved && <span className="text-xs text-ok" role="status">saved locally</span>}
    </form>
  );
}

export default function OperatorToken(props: { onChange?: (has: boolean) => void }) {
  if (DEMO) return <span className="text-xs text-muted">Read-only demo: starting and changing runs is disabled.</span>;
  return <LiveOperatorToken {...props} />;
}
