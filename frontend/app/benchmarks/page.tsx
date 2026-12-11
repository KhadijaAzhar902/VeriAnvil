"use client";
import { useState } from "react";
import { get, post, type Benchmark } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Empty, ErrorBanner, PageHeader, Panel, Td, Th, fmt } from "@/components/ui";

export default function Benchmarks() {
  const { data, error, reload } = useApi(() => get<Benchmark[]>("/api/v1/benchmarks"));
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try { await post("/api/v1/benchmarks", { name }); setName(""); setMsg(null); reload(); }
    catch (err) { setMsg(String((err as Error).message)); }
  }
  async function queue(id: string) {
    try { await post("/api/v1/runs", { benchmark_id: id, kind: "qc" }); reload(); }
    catch (err) { setMsg(String((err as Error).message)); }
  }

  if (error) return <ErrorBanner error={error} />;
  return (
    <>
      <PageHeader title="Benchmarks" sub="Benchmark packages and their tasks">
        <form onSubmit={create} className="flex gap-2">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New benchmark name" required
            className="w-56 rounded border border-line bg-bg px-3 py-1.5 outline-none focus:border-accent" />
          <button className="rounded bg-accent px-3 py-1.5 font-medium text-black hover:opacity-90">Create</button>
        </form>
      </PageHeader>
      <div className="p-8">
        {msg && <p className="mb-3 text-red-300">Request failed: {msg}</p>}
        <Panel>
          {!data?.length ? <Empty>No benchmarks. Create one above (package upload arrives in Phase 2).</Empty> : (
            <table className="w-full">
              <thead><tr><Th>Name</Th><Th>Version</Th><Th>Source</Th><Th>Tasks</Th><Th>Runs</Th><Th>Verdict</Th><Th>Created</Th><Th> </Th></tr></thead>
              <tbody className="divide-y divide-line">
                {data.map((b) => (
                  <tr key={b.id}>
                    <Td>{b.name}</Td><Td mono>{b.version}</Td><Td mono>{b.source}</Td><Td mono>{b.task_count}</Td>
                    <Td mono>{b.run_count}</Td><Td mono>{b.verdict ?? "—"}</Td><Td>{fmt(b.created_at)}</Td>
                    <Td><button onClick={() => queue(b.id)} className="text-accent hover:underline">Queue QC run</button></Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
