import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { Unread, User } from "./types";

/** How often the bell asks for news while the app is open and in front (Phase 9b, part 3) */
export const UNREAD_EVERY_MS = 30_000;

/** The logged-in user, or null for a guest. */
export function useMe() {
  return useQuery<User | null>({
    queryKey: ["me"],
    queryFn: api.me,
    staleTime: 5 * 60_000,
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSuccess: () => {
      qc.setQueryData(["me"], null);
      qc.removeQueries({ queryKey: ["scans"] });
      qc.removeQueries({ queryKey: ["notifications"] });
    },
  });
}

/** Classes, bins and metrics of the served model. Changes only when ml-service is redeployed. */
export function useModelInfo() {
  return useQuery({ queryKey: ["model"], queryFn: api.model, staleTime: Infinity, retry: 1 });
}

/** The bell: how many notifications are unread, and the newest. Asked again every half minute while the tab is in
 * front, and when the person comes back to it; never for a guest. */
export function useUnread(enabled: boolean) {
  return useQuery<Unread>({
    queryKey: ["notifications", "unread"],
    queryFn: api.unread,
    enabled,
    refetchInterval: UNREAD_EVERY_MS,
    refetchIntervalInBackground: false,
  });
}
