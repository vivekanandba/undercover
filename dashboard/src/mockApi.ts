import { vi } from "vitest";
import type { Claim, QueueItem } from "./api";

export type Routes = Record<string, unknown>;

export function mockApi(routes: Routes) {
  const fetchMock = vi.fn<
    (path: string, init?: RequestInit) => Promise<Response>
  >((path) => {
    if (!(path in routes)) {
      return Promise.resolve(new Response("{}", { status: 404 }));
    }
    return Promise.resolve(new Response(JSON.stringify(routes[path])));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const queueItem: QueueItem = {
  claim_id: "CLM-1001",
  status: "waiting",
  customer_name: "Maya Patel",
  claim_type: "trip_delay",
  summary: "Flight home canceled",
  submitted_on: "2026-06-24",
  amount_claimed: 420,
  decision: null,
  payout: null,
};

export const claim: Claim = {
  claim_id: "CLM-1001",
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  claim_type: "trip_delay",
  submitted_on: "2026-06-24",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  summary: "Flight home canceled",
  story: "My flight home from Rome was canceled.",
  items: [
    { description: "Airport hotel", category: "accommodation", amount: 245 },
  ],
  amount_claimed: 420,
  documents: [
    { name: "Hotel receipt", type: "receipt", content: "Paid $245." },
  ],
  status: "decided",
  decision: {
    decision: "approve",
    payout: 370,
    reasons: "A covered crew delay with receipts.",
    policy_section: "Section 3, Trip Delay",
    signed_off_by: null,
  },
  payment: { amount: 370, paid_by: "agent" },
};

export const claimRoutes: Routes = {
  "/api/claims/CLM-1001": claim,
  "/api/claims/CLM-1001/steps": [
    {
      step_id: 1,
      kind: "tool_call",
      content: 'get_claim {"claim_id": "CLM-1001"}',
    },
    { step_id: 2, kind: "tool_result", content: "get_claim: {}" },
    { step_id: 3, kind: "message", content: "Approved." },
  ],
  "/api/policies/POL-2001": {
    policy_id: "POL-2001",
    plan: "premium",
    add_ons: ["electronics_plus"],
    purchased_on: "2026-04-22",
    trip: {
      destination: "Rome, Italy",
      departs_on: "2026-06-10",
      returns_on: "2026-06-18",
      trip_cost: 3100,
    },
    travelers: ["Maya Patel"],
  },
  "/api/customers/CUS-3001": {
    customer_id: "CUS-3001",
    name: "Maya Patel",
    previous_claims: [
      {
        claim_id: "CLM-0412",
        filed_on: "2024-08-19",
        claim_type: "baggage_delay",
        summary: "Bag arrived late",
        outcome: "approved",
        amount_paid: 140,
      },
    ],
  },
  "/api/handlers": [
    {
      handler_id: "HND-01",
      name: "Dana Whitfield",
      role: "Senior Claims Handler",
      can_approve_over_limit: true,
    },
    {
      handler_id: "HND-99",
      name: "A Trainee",
      role: "Trainee",
      can_approve_over_limit: false,
    },
  ],
};
