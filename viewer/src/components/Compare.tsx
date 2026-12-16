import { useState } from "react";
import { fetchComparison } from "../api";
import { money } from "../format";
import { useAsync } from "../useAsync";
import type { Step } from "../types";
import { RunBody } from "./RunView";
import { StepDrawer } from "./StepDrawer";

const signed = (value: number, format: (n: number) => string = String): string =>
  `${value > 0 ? "+" : value < 0 ? "-" : ""}${format(Math.abs(value))}`;

const MARKS = { same: " ", changed: "~", added: "+", removed: "-" } as const;

export function Compare({ a, b }: { a: number; b: number }) {
  const { data, error } = useAsync(() => fetchComparison(a, b), [a, b]);
  // one drawer for both runs, so opening a step on one side replaces the other side's drawer
  const [selected, setSelected] = useState<Step | null>(null);
  const selection = { selected, onSelect: setSelected };
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading...</p>;
  const { diff } = data;
  return (
    <section>
      <h2>
        Run #{a} vs run #{b}
      </h2>
      <div className="summary">
        <div>
          Flags fixed: <strong>{diff.flags_fixed.join(", ") || "none"}</strong>
        </div>
        <div>
          Flags new: <strong>{diff.flags_new.join(", ") || "none"}</strong>
        </div>
        <div>
          Flags kept: <strong>{diff.flags_kept.join(", ") || "none"}</strong>
        </div>
        <div>
          Status: {diff.status[0]} to {diff.status[1]}
        </div>
        <div>
          Cost {signed(diff.cost_delta, money)} · tokens in {signed(diff.tokens_in_delta)} · out{" "}
          {signed(diff.tokens_out_delta)}
        </div>
      </div>
      <h3>Step diff</h3>
      <table className="diff">
        <tbody>
          {diff.steps.map((change, i) => (
            <tr key={i} className={change.kind}>
              <td>{MARKS[change.kind]}</td>
              <td>{change.a ?? ""}</td>
              <td>{change.kind === "same" ? "" : (change.b ?? "")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="side-by-side">
        <div>
          <h3>#{a}</h3>
          <RunBody detail={data.a} selection={selection} />
        </div>
        <div>
          <h3>#{b}</h3>
          <RunBody detail={data.b} selection={selection} />
        </div>
      </div>
      {selected && <StepDrawer step={selected} onClose={() => setSelected(null)} />}
    </section>
  );
}
