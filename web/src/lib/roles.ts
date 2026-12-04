import type { Role } from "./types";

/** Where each role starts after logging in: their own screen, not the resident's scanner (Phase 9a) */
export const START: Record<Role, string> = {
  admin: "/admin",
  operator: "/operator",
  collector: "/collect",
  reviewer: "/review",
  resident: "/scan",
};
