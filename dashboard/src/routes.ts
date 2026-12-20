import { generatePath } from "react-router";

// The dashboard's own pages, written once for the routes and the links to them.
export const paths = {
  queue: "/",
  claim: "/claims/:claimId",
  instructions: "/instructions",
};

export function claimLink(claimId: string): string {
  return generatePath(paths.claim, { claimId });
}
