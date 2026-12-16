import Link from "next/link";

export const REPO = "https://github.com/KhadijaAzhar902/VeriAnvil";

const TOUR: [string, string, string][] = [
  ["/overview", "Integrity dashboard", "Verdicts, severity and rule counts across the sample benchmarks."],
  ["/benchmarks", "Benchmark audits", "Versioned packages, tasks and their GO / REVIEW / NO-GO verdicts."],
  ["/findings", "Findings and evidence", "Filter by severity and search; open a run to see each finding's evidence and fix."],
  ["/executions", "Execution traces", "Oracle and negative-control runs from the network-less sandbox."],
  ["/evaluations", "Evaluation results", "Per-task scores, failure categories and side-by-side traces (mock models)."],
  ["/regression", "Regression comparison", "Baseline versus candidate, plus version-to-version diffs."],
];

const FLOW: [string, string][] = [
  ["Package", "ZIP with a versioned manifest, checksummed and immutable"],
  ["Static QC", "53 rules, evidence-carrying findings, deterministic verdict"],
  ["Sandbox", "Allow-listed fixtures only: no network, capped resources"],
  ["Evaluation", "Deterministic mock provider; paid providers off by default"],
  ["Regression and gates", "Stable fingerprints, baselines, PASS / FAIL / INCONCLUSIVE"],
];

const card = "rounded-md border border-line bg-panel p-4";

export default function Landing() {
  return (
    <div className="mx-auto max-w-5xl space-y-10 p-4 md:p-10">
      <section className="space-y-4">
        <p className="text-xs font-medium uppercase tracking-wide text-accent">Open-source AI engineering and research project</p>
        <h1 className="text-3xl font-semibold tracking-tight md:text-5xl">Test the tests. Trust the results.</h1>
        <p className="max-w-2xl text-base text-muted">VeriAnvil checks whether AI benchmark tasks, verifiers and rubrics are sound before anyone relies on the scores. It works alongside evaluation tools and does not replace them.</p>
        <div className="flex flex-wrap gap-3">
          <Link href="/overview" className="rounded bg-accent px-4 py-2 font-medium text-accent-fg hover:opacity-90">Explore the demo</Link>
          <Link href="/research" className="rounded border border-line px-4 py-2 font-medium hover:bg-line/60">Read the research findings</Link>
          <a href={REPO} className="rounded border border-line px-4 py-2 font-medium hover:bg-line/60">View on GitHub</a>
        </div>
        <p className="text-xs text-muted">A prototype, not a commercial product. Everything in this demo is synthetic sample data recorded from the real engine; nothing here can be uploaded, executed or billed.</p>
      </section>

      <section aria-labelledby="tour">
        <h2 id="tour" className="mb-3 text-lg font-semibold">What you can explore</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {TOUR.map(([href, title, text]) => (
            <Link key={href} href={href} className={`${card} hover:border-accent`}>
              <div className="font-medium">{title}</div>
              <div className="mt-1 text-sm text-muted">{text}</div>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="arch">
        <h2 id="arch" className="mb-3 text-lg font-semibold">Architecture of the full platform</h2>
        <ol className="grid gap-2 md:grid-cols-5">
          {FLOW.map(([title, text], i) => (
            <li key={title} className={card}>
              <div className="font-mono text-xs text-accent">{i + 1}</div>
              <div className="font-medium">{title}</div>
              <div className="mt-1 text-xs text-muted">{text}</div>
            </li>
          ))}
        </ol>
        <p className="mt-3 text-sm text-muted">Next.js and TypeScript in front of FastAPI, with PostgreSQL, Redis and Celery workers, Docker sandboxes and Prometheus metrics. This public demo ships only the web interface and recorded snapshots. <a className="text-accent hover:underline" href={`${REPO}/blob/main/docs/ARCHITECTURE.md`}>Architecture document</a></p>
      </section>
    </div>
  );
}
