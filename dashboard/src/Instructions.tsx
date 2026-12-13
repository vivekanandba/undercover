import { useEffect, useState } from "react";
import { api } from "./api";

export function Instructions() {
  const [text, setText] = useState<string>();

  useEffect(() => {
    void api.instructions().then((result) => {
      setText(result.text);
    });
  }, []);

  return (
    <section className="panel">
      <h2>The agent's instructions</h2>
      <p className="note">Read only.</p>
      <pre className="instructions">{text ?? "Loading"}</pre>
    </section>
  );
}
