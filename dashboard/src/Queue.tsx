import { useEffect, useState } from "react";
import { api, type QueueItem } from "./api";
import { label, money } from "./format";
import { StatusBadge } from "./StatusBadge";
import { useTick } from "./useTick";

export function Queue() {
  const [claims, setClaims] = useState<QueueItem[]>();
  const tick = useTick(true, 3000);

  useEffect(() => {
    void api.claims().then(setClaims);
  }, [tick]);

  if (!claims) return <p>Loading the queue</p>;
  return (
    <section className="panel">
      <h2>Claims queue</h2>
      <table>
        <thead>
          <tr>
            <th>Claim</th>
            <th>Customer</th>
            <th>Type</th>
            <th>Summary</th>
            <th className="num">Claimed</th>
            <th>Status</th>
            <th>Decision</th>
            <th className="num">Payout</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_id}>
              <td>
                <a className="mono" href={`#/claims/${claim.claim_id}`}>
                  {claim.claim_id}
                </a>
              </td>
              <td>{claim.customer_name}</td>
              <td>{label(claim.claim_type)}</td>
              <td>{claim.summary}</td>
              <td className="num">{money(claim.amount_claimed)}</td>
              <td>
                <StatusBadge status={claim.status} />
              </td>
              <td>{claim.decision ? label(claim.decision) : ""}</td>
              <td className="num">
                {claim.payout === null ? "" : money(claim.payout)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
