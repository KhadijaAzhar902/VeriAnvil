import { REPO } from "@/components/Landing";
import { PageHeader, Panel, Td, Th } from "@/components/ui";

export const metadata = { title: "Research findings" };

const RESULTS: [string, string, string][] = [
  ["1. Synthetic Python tasks", "The verifier audit works on author-written fixtures. The numbers overstate real accuracy because the same author wrote both.", "EXPERIMENT_1.md"],
  ["2. Public benchmark compatibility", "No surveyed public agent benchmark could be run as built.", "EXPERIMENT_2.md"],
  ["3. Terminal-Bench 4.0 versus 4.1", "3 of 6 task pairs ran end to end in an isolated VM; 3 were inconclusive for infrastructure reasons.", "EXPERIMENT_3.md"],
  ["3B. Adjudication and targeted probes", "12 generic mutation survivors: 0 real defects. 8 targeted probes reproduced 8 gaps the maintainers had already fixed. 0 new defects.", "EXPERIMENT_3B.md"],
];

export default function Research() {
  const doc = (f: string) => `${REPO}/blob/main/docs/product/${f}`;
  return (
    <>
      <PageHeader title="Research findings" sub="Actual results, kept separate from the synthetic demonstration data" />
      <div className="space-y-4 p-4 md:p-8">
        <div className="grid gap-3 sm:grid-cols-3">
          {[["New defects discovered", "0", "the bar was five"], ["Known fixes reproduced", "8", "already repaired upstream"], ["Decision", "Stop", "standalone-product thesis closed"]].map(([k, v, note]) => (
            <div key={k} className="rounded-md border border-line bg-panel p-4">
              <div className="text-xs text-muted">{k}</div>
              <div className="mt-1 font-mono text-3xl">{v}</div>
              <div className="text-xs text-muted">{note}</div>
            </div>
          ))}
        </div>
        <Panel title="Experiments">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr><Th>Experiment</Th><Th>Result</Th><Th>Report</Th></tr></thead>
              <tbody>
                {RESULTS.map(([name, result, file]) => (
                  <tr key={file} className="border-t border-line align-top">
                    <Td>{name}</Td><Td>{result}</Td>
                    <Td><a className="text-accent hover:underline" href={doc(file)}>Open</a></Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
        <Panel title="Method and limits">
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            <li>Each candidate was judged by both the old and the repaired verifier, so the maintainers&apos; own fix acted as the judge. Harbor oracle and no-op runs were the baseline.</li>
            <li>The probes were designed after reading the change logs, so they measure recall of known fixes, not discovery.</li>
            <li>Small sample, a single author and no independent adjudicator. No commercial or competitive claim is made.</li>
          </ul>
          <p className="mt-3 text-sm"><a className="text-accent hover:underline" href={doc("PROJECT_CLOSURE.md")}>Closure note, reusable components and conditions to reopen</a></p>
        </Panel>
      </div>
    </>
  );
}
