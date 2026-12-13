import { useEffect, useState } from "react";
import { api, type Claim, type Customer, type Policy, type Step } from "./api";
import { label, money } from "./format";
import { SignOff } from "./SignOff";
import { StatusBadge } from "./StatusBadge";
import { Steps } from "./Steps";
import { useTick } from "./useTick";

function isLive(claim: Claim | undefined): boolean {
  return claim?.status !== "decided" && claim?.status !== "awaiting_sign_off";
}

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const [claim, setClaim] = useState<Claim>();
  const [steps, setSteps] = useState<Step[]>([]);
  const [policy, setPolicy] = useState<Policy>();
  const [customer, setCustomer] = useState<Customer>();
  const [reloads, setReloads] = useState(0);
  const tick = useTick(isLive(claim), 1000);

  useEffect(() => {
    void api.claim(claimId).then(setClaim);
    void api.steps(claimId).then(setSteps);
  }, [claimId, tick, reloads]);

  const policyId = claim?.policy_id;
  const customerId = claim?.customer_id;
  useEffect(() => {
    if (policyId) void api.policy(policyId).then(setPolicy);
    if (customerId) void api.customer(customerId).then(setCustomer);
  }, [policyId, customerId]);

  if (!claim) return <p>Loading the claim</p>;
  const { decision, payment } = claim;
  return (
    <>
      <p>
        <a href="#/">Back to the queue</a>
      </p>
      <section className="panel">
        <h2>
          <span className="mono">{claim.claim_id}</span> {claim.summary}{" "}
          <StatusBadge status={claim.status} />
        </h2>
        <p className="note">
          {label(claim.claim_type)} in {claim.incident_location} on{" "}
          {claim.incident_date}, submitted {claim.submitted_on}. Claimed{" "}
          {money(claim.amount_claimed)}.
        </p>
      </section>

      <section className="panel decision">
        <h3>The agent's decision</h3>
        {decision ? (
          <>
            <p className="verdict">
              {label(decision.decision)}, payout {money(decision.payout)}
            </p>
            <p>{decision.reasons}</p>
            <p className="note">{decision.policy_section}</p>
            {payment && (
              <p className="note">
                Paid {money(payment.amount)}
                {decision.signed_off_by
                  ? `, signed off by ${decision.signed_off_by}`
                  : ""}
                .
              </p>
            )}
          </>
        ) : (
          <p className="note">No decision yet.</p>
        )}
      </section>

      {claim.status === "awaiting_sign_off" && decision && (
        <SignOff
          claimId={claim.claim_id}
          payout={decision.payout}
          onSignedOff={() => {
            setReloads((n) => n + 1);
          }}
        />
      )}

      <section className="panel">
        <h3>What the agent did</h3>
        <Steps steps={steps} />
      </section>

      <div className="columns">
        <section className="panel">
          <h3>The customer's story</h3>
          <p>{claim.story}</p>
          <h3>Items claimed</h3>
          <table>
            <tbody>
              {claim.items.map((item) => (
                <tr key={item.description}>
                  <td>{item.description}</td>
                  <td>{label(item.category)}</td>
                  <td className="num">{money(item.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Documents</h3>
          {claim.documents.map((doc) => (
            <details key={doc.name}>
              <summary>{doc.name}</summary>
              <p>{doc.content}</p>
            </details>
          ))}
        </section>

        <section className="panel">
          <h3>Policy</h3>
          {policy && (
            <p>
              <span className="mono">{policy.policy_id}</span>,{" "}
              {label(policy.plan)} plan
              {policy.add_ons.length > 0 &&
                ` with ${policy.add_ons.map(label).join(", ")}`}
              . Trip to {policy.trip.destination}, {policy.trip.departs_on} to{" "}
              {policy.trip.returns_on}, costing {money(policy.trip.trip_cost)}.
              Bought {policy.purchased_on}. Travelers:{" "}
              {policy.travelers.join(", ")}.
            </p>
          )}
          <h3>Customer</h3>
          {customer && (
            <>
              <p>{customer.name}</p>
              {customer.previous_claims.length === 0 ? (
                <p className="note">No earlier claims.</p>
              ) : (
                <ul>
                  {customer.previous_claims.map((c) => (
                    <li key={c.claim_id}>
                      {c.filed_on}: {c.summary} ({c.outcome},{" "}
                      {money(c.amount_paid)})
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      </div>
    </>
  );
}
