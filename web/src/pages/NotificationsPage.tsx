import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link } from "react-router";

import { Skeleton } from "../components/Skeleton";
import { Button, ButtonLink, ErrorNote, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { time } from "../lib/format";
import { useMe } from "../lib/hooks";
import { useToast } from "../lib/toast";
import type { AppNotification, NotificationKind, Role, User } from "../lib/types";

/** What each one is about, under its message */
const KICKER: Record<NotificationKind, string> = {
  deposit: "Points",
  pickup_done: "Points",
  milestone: "Milestone",
  pickup_taken: "Home pickup",
  pickup_released: "Home pickup",
  pickup_missed: "Home pickup",
  new_home_pickup: "Home pickup",
  new_job: "Job",
  job_withdrawn: "Job",
  certificate_revoked: "Certificate",
  revoke_declined: "Certificate",
  revoke_requested: "Certificate",
};

const EMPTY: Partial<Record<Role, string>> = {
  collector: "Nothing yet. New jobs and home pickups show here as soon as they are offered.",
  admin: "Nothing yet. Requests to revoke a certificate show here.",
};
const EMPTY_RESIDENT =
  "Nothing yet. You’ll hear here when your recycling is weighed, a collector takes your home pickup, or you reach a milestone.";

const DAY = new Intl.DateTimeFormat("en-MY", { weekday: "long", day: "numeric", month: "long" });

/** "Today", "Yesterday" or the day, in the reader's own calendar */
function dayHeading(iso: string, now = new Date()): string {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(now) - start(d)) / 86_400_000);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : DAY.format(d);
}

function byDay(items: AppNotification[]): [string, AppNotification[]][] {
  const groups = new Map<string, AppNotification[]>();
  for (const n of items) {
    const key = dayHeading(n.created_at);
    groups.set(key, [...(groups.get(key) ?? []), n]);
  }
  return [...groups];
}

export function NotificationsPage() {
  const { data: me, isPending } = useMe();
  if (isPending) return <Spinner label="Loading…" />;
  if (!me) {
    return (
      <div className="container gone">
        <h1>Your notifications live here</h1>
        <p className="lead">
          Log in to hear when a collector is on the way, your points arrive, or a new job is waiting.
        </p>
        <div className="actions">
          <ButtonLink to="/login?next=/notifications">Log in</ButtonLink>
          <ButtonLink to="/signup?next=/notifications" variant="secondary">
            Sign up
          </ButtonLink>
        </div>
      </div>
    );
  }
  return (
    <div className="container app">
      <header className="app__head">
        <h1>Notifications</h1>
      </header>
      <NoticeList role={me.role} />
      <EmailChoice me={me} />
    </div>
  );
}

function NoticeList({ role }: { role: Role }) {
  const qc = useQueryClient();
  const q = useInfiniteQuery({
    queryKey: ["notifications", "list"],
    queryFn: ({ pageParam }) => api.notifications(pageParam),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before,
  });
  const { mutate: markRead } = useMutation({
    mutationFn: api.markRead,
    onSuccess: (unread) => qc.setQueryData(["notifications", "unread"], unread),
  });
  // Seeing the list reads it: the bell clears, while the ones that were new keep their mark until the next visit
  const newest = q.data?.pages[0]?.items[0];
  useEffect(() => {
    if (newest && newest.read_at === null) markRead(newest.id);
  }, [newest, markRead]);

  if (q.isPending) return <Skeleton label="Loading your notifications…" />;
  if (q.error) return <ErrorNote onRetry={() => void q.refetch()}>{q.error.message}</ErrorNote>;
  const items = q.data.pages.flatMap((p) => p.items);
  if (items.length === 0) return <p className="empty">{EMPTY[role] ?? EMPTY_RESIDENT}</p>;
  return (
    <>
      {byDay(items).map(([day, group]) => (
        <section key={day} className="inbox" aria-label={day}>
          <h2 className="inbox__day">{day}</h2>
          <ol className="rows">
            {group.map((n) => (
              <li key={n.id} className={n.read_at ? "inbox__item" : "inbox__item inbox__item--new"}>
                <h3 className="inbox__title">
                  <Link to={n.link} className="inbox__link">
                    {n.title}
                  </Link>
                </h3>
                <p className="inbox__body">{n.body}</p>
                <p className="inbox__meta">
                  {!n.read_at && <span className="tag">New</span>}
                  <span>{KICKER[n.kind] ?? "News"}</span>
                  <time dateTime={n.created_at}>{time(n.created_at)}</time>
                </p>
              </li>
            ))}
          </ol>
        </section>
      ))}
      {q.hasNextPage && (
        <Button variant="secondary" small onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>
          {q.isFetchingNextPage ? "Loading…" : "Show older"}
        </Button>
      )}
    </>
  );
}

function EmailChoice({ me }: { me: User }) {
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: api.notificationSettings,
    onSuccess: ({ email }) => {
      qc.setQueryData<User | null>(["me"], (u) => (u ? { ...u, email_notifications: email } : u));
      toast(email ? `We’ll e-mail ${me.email} too.` : "E-mails turned off.");
    },
  });
  const on = save.isPending ? save.variables : (me.email_notifications ?? false);
  return (
    <section className="account__section" aria-labelledby="email-head">
      <h2 id="email-head">By e-mail</h2>
      <label className="check">
        <input type="checkbox" checked={on} disabled={save.isPending} onChange={(e) => save.mutate(e.target.checked)} />
        Also e-mail me at {me.email}
      </label>
      <p className="small-print muted inbox__email-note">
        Only for news that happens while you’re away: a collector taking or missing your home pickup, a new job, an
        answer about a certificate. Points weighed at a counter or at your door stay here, because you’re there when it
        happens.
      </p>
      {save.error && <ErrorNote>{save.error.message}</ErrorNote>}
    </section>
  );
}
