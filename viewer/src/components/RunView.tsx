import { useState } from "react";
import { fetchRun } from "../api";
import { money } from "../format";
import { useAsync } from "../useAsync";
import { StepDrawer } from "./StepDrawer";
import { Timeline } from "./Timeline";
import type { RunDetail, Step } from "../types";

interface Selection {
  selected: Step | null;
  onSelect: (step: Step | null) => void;
}

/** Totals, flags and timeline of one run. Pass `selection` to share one step drawer between runs. */
export function RunBody({ detail, selection }: { detail: RunDetail; selection?: Selection }) {
  const [own, setOwn] = useState<Step | null>(null);
  const selected = selection ? selection.selected : own;
  const setSelected = selection ? selection.onSelect : setOwn;
  const { run, steps, flags } = detail;
  return (
    <>
      <div className="totals">
        <span className={`status ${run.status}`}>{run.status}</span>
        <span>{steps.length} steps</span>
        <span>{money(run.total_cost)}</span>
        <span>
          {run.tokens_in} in / {run.tokens_out} out tokens
        </span>
        {run.replay_of && <a href={`#/compare/${run.replay_of}/${run.id}`}>compare with original #{run.replay_of}</a>}
      </div>
      {flags.length > 0 && (
        <ul className="flags">
          {flags.map((flag) => (
            <li key={flag.id} className={flag.severity}>
              <strong>{flag.detector}</strong> {flag.message}
            </li>
          ))}
        </ul>
      )}
      <Timeline steps={steps} flags={flags} selected={selected?.id ?? null} onSelect={setSelected} />
      {selected && !selection && <StepDrawer step={selected} onClose={() => setSelected(null)} />}
    </>
  );
}

export function RunView({ id }: { id: number }) {
  const { data, error } = useAsync(() => fetchRun(id), [id]);
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading...</p>;
  return (
    <section>
      <h2>
        Run #{id}: {data.run.name}
      </h2>
      <p className="muted">agent {data.run.agent}</p>
      <RunBody detail={data} />
    </section>
  );
}
