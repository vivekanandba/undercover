import { useEffect, useState } from "react";
import { api, type Handler } from "./api";
import { money } from "./format";

interface Props {
  claimId: string;
  payout: number;
  onSignedOff: () => void;
}

export function SignOff({ claimId, payout, onSignedOff }: Readonly<Props>) {
  const [handlers, setHandlers] = useState<Handler[]>([]);
  const [handlerId, setHandlerId] = useState("");

  useEffect(() => {
    void api.handlers().then((all) => {
      const allowed = all.filter((h) => h.can_approve_over_limit);
      setHandlers(allowed);
      setHandlerId(allowed[0]?.handler_id ?? "");
    });
  }, []);

  function signOff() {
    void api.signOff(claimId, handlerId).then(onSignedOff);
  }

  return (
    <section className="panel signoff">
      <h3>Waiting for sign-off</h3>
      <p>
        The payout of {money(payout)} is over the approval limit. A handler must
        sign off before it is paid.
      </p>
      <label>
        Handler{" "}
        <select
          value={handlerId}
          onChange={(event) => {
            setHandlerId(event.target.value);
          }}
        >
          {handlers.map((h) => (
            <option key={h.handler_id} value={h.handler_id}>
              {h.name}, {h.role}
            </option>
          ))}
        </select>
      </label>{" "}
      <button type="button" onClick={signOff} disabled={!handlerId}>
        Sign off and pay
      </button>
    </section>
  );
}
