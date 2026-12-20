import { Link } from "react-router";
import { api, type Run } from "../api";
import { time } from "../format";
import { claimLink } from "../routes";
import { REFRESH_MS, useLoad } from "../useLoad";
import { TodoChip } from "./Chips";
import { Message } from "./Message";

export function RunPanel() {
  const { data: run, error } = useLoad(api.getCurrentRun, REFRESH_MS);

  return (
    <section className="panel run" aria-labelledby="run-title">
      <h2 id="run-title">Current run</h2>
      {run === undefined && <Message error={error} />}
      {run === null && (
        <p className="muted">
          No runs yet. Start one with <code>uv run -m agent --cap 5</code>.
        </p>
      )}
      {run && <RunDetails run={run} />}
    </section>
  );
}

function RunDetails({ run }: Readonly<{ run: Run }>) {
  const done = run.todos.filter((todo) => todo.status === "done").length;
  return (
    <>
      <p className="run-facts small muted">
        Started {time(run.started_at)}, capped at {run.cap} claims. {done} of{" "}
        {run.todos.length} done.
        {run.finished_at && ` Finished ${time(run.finished_at)}.`}
      </p>
      {run.todos.length === 0 ? (
        <p className="muted">The agent hasn't written its to-do list yet.</p>
      ) : (
        <ol className="todos" aria-label="To-do list">
          {run.todos.map((todo) => (
            <li className="todo" key={todo.claim_id}>
              <TodoChip status={todo.status} />
              <Link className="mono" to={claimLink(todo.claim_id)}>
                {todo.claim_id}
              </Link>
              <span>{todo.content}</span>
            </li>
          ))}
        </ol>
      )}
      {run.summary && (
        <pre className="run-summary" aria-label="Summary">
          {run.summary}
        </pre>
      )}
    </>
  );
}
