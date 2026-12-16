import { useState } from "react";
import { fetchRuns } from "../api";
import { duration, money, when } from "../format";
import { useAsync } from "../useAsync";

export function RunList() {
  const [agent, setAgent] = useState("");
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const { data: runs, error } = useAsync(() => fetchRuns(agent, flaggedOnly), [agent, flaggedOnly]);
  const { data: allRuns } = useAsync(() => fetchRuns("", false), []);
  const agents = [...new Set((allRuns ?? []).map((run) => run.agent))].sort();

  const toggle = (id: number) =>
    setPicked((current) =>
      current.includes(id) ? current.filter((x) => x !== id) : [...current, id].slice(-2),
    );

  return (
    <section>
      <div className="toolbar">
        <label>
          Agent{" "}
          <select value={agent} onChange={(e) => setAgent(e.target.value)}>
            <option value="">all</option>
            {agents.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={flaggedOnly}
            onChange={(e) => setFlaggedOnly(e.target.checked)}
          />{" "}
          Flagged only
        </label>
        <a
          className={`button ${picked.length === 2 ? "" : "disabled"}`}
          href={picked.length === 2 ? `#/compare/${picked[0]}/${picked[1]}` : undefined}
        >
          Compare selected ({picked.length}/2)
        </a>
      </div>
      {error && <p className="error">{error}</p>}
      {runs && runs.length === 0 && <p className="muted">No runs yet.</p>}
      {runs && runs.length > 0 && (
        <table>
          <thead>
            <tr>
              <th />
              <th>Run</th>
              <th>Agent</th>
              <th>Task</th>
              <th>Status</th>
              <th>Started</th>
              <th className="num">Cost</th>
              <th className="num">Tokens in / out</th>
              <th>Flags</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.id}>
                <td>
                  <input
                    type="checkbox"
                    checked={picked.includes(run.id)}
                    onChange={() => toggle(run.id)}
                    aria-label={`select run ${run.id}`}
                  />
                </td>
                <td>
                  <a href={`#/run/${run.id}`}>#{run.id}</a>
                  {run.replay_of && <span className="muted"> replay of #{run.replay_of}</span>}
                </td>
                <td>{run.agent}</td>
                <td>{run.name}</td>
                <td>
                  <span className={`status ${run.status}`}>{run.status}</span>
                </td>
                <td>
                  {when(run.started_at)}
                  {run.ended_at && (
                    <span className="muted"> ({duration((run.ended_at - run.started_at) * 1000)})</span>
                  )}
                </td>
                <td className="num">{money(run.total_cost)}</td>
                <td className="num">
                  {run.tokens_in} / {run.tokens_out}
                </td>
                <td>
                  {[...new Set(run.flags)].map((flag) => (
                    <span key={flag} className="badge">
                      {flag}
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
