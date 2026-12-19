/** Phase 9b, part 3: the bell, the notifications page and the e-mail choice. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { expect, it } from "vitest";

import { Shell } from "../components/Shell";
import type { AppNotification, User } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { NotificationsPage } from "./NotificationsPage";

const RES: User = {
  id: 7, email: "res@example.com", display_name: "Res", role: "resident", created_at: "2026-11-01T00:00:00Z",
  member_code: "ABCD-EFGH", drop_point_id: null, email_notifications: false,
}; // prettier-ignore

const now = new Date();
const yesterday = new Date(now.getTime() - 86_400_000);

const note = (over: Partial<AppNotification> = {}): AppNotification => ({
  id: 3,
  kind: "pickup_taken",
  title: "A collector is coming",
  body: "Your pickup on Saturday 20 December, morning (8 am to 12 pm) has a collector.",
  link: "/pickup",
  created_at: now.toISOString(),
  read_at: null,
  ...over,
});

const LIST = [
  note(),
  note({ id: 2, kind: "deposit", title: "+100 points", body: "10.0 kg weighed at Point A.", link: "/me" }),
  note({
    id: 1,
    kind: "milestone",
    title: "Milestone: First drop-off",
    link: "/me",
    created_at: yesterday.toISOString(),
    read_at: yesterday.toISOString(),
  }),
];

it("lists notifications by day, marks the new ones, and reads them by being seen", async () => {
  const api = fakeApi({
    "GET /api/auth/me": () => RES,
    "GET /api/me/notifications": () => ({ items: LIST, unread: 2, next_before: null }),
    "POST /api/me/notifications/read": () => ({ unread: 0, latest: null }),
  });
  renderWithProviders(<NotificationsPage />, { route: "/notifications" });

  const today = await screen.findByRole("region", { name: "Today" });
  const rows = within(today).getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(within(rows[0]!).getByText("Home pickup")).toBeInTheDocument();
  expect(within(rows[0]!).getByText("New")).toBeInTheDocument();
  expect(within(rows[0]!).getByRole("link", { name: "A collector is coming" })).toHaveAttribute("href", "/pickup");
  expect(within(rows[1]!).getByText("Points")).toBeInTheDocument();

  const older = screen.getByRole("region", { name: "Yesterday" });
  expect(within(older).getByRole("heading", { name: "Milestone: First drop-off" })).toBeInTheDocument();
  expect(within(older).queryByText("New")).not.toBeInTheDocument();

  await waitFor(() =>
    expect(api.mock.calls.some(([u, i]) => String(u).endsWith("/me/notifications/read") && i?.method === "POST")).toBe(
      true,
    ),
  );
  const [, init] = api.mock.calls.find(([u]) => String(u).endsWith("/me/notifications/read"))!;
  expect(JSON.parse(String(init!.body))).toEqual({ up_to: 3 }); // up to the newest shown, not beyond
  expect(within(rows[0]!).getByText("New")).toBeInTheDocument(); // still marked for this visit
});

it("does not mark anything when everything was already read", async () => {
  const api = fakeApi({
    "GET /api/auth/me": () => RES,
    "GET /api/me/notifications": () => ({ items: [LIST[2]], unread: 0, next_before: null }),
  });
  renderWithProviders(<NotificationsPage />, { route: "/notifications" });
  await screen.findByRole("heading", { name: "Milestone: First drop-off" });
  expect(api.mock.calls.some(([u]) => String(u).endsWith("/read"))).toBe(false);
});

it("tells each role what will show up when there is nothing yet", async () => {
  fakeApi({
    "GET /api/auth/me": () => ({ ...RES, role: "collector" }),
    "GET /api/me/notifications": () => ({ items: [], unread: 0, next_before: null }),
  });
  renderWithProviders(<NotificationsPage />, { route: "/notifications" });
  expect(await screen.findByText(/New jobs and home pickups show here/)).toBeInTheDocument();
});

it("turns the e-mail copy on and says where it goes", async () => {
  const api = fakeApi({
    "GET /api/auth/me": () => RES,
    "GET /api/me/notifications": () => ({ items: [], unread: 0, next_before: null }),
    "PUT /api/me/notifications/settings": () => ({ email: true }),
  });
  renderWithProviders(<NotificationsPage />, { route: "/notifications" });
  const box = await screen.findByRole("checkbox", { name: "Also e-mail me at res@example.com" });
  expect(box).not.toBeChecked();
  await userEvent.click(box);
  await waitFor(() => expect(box).toBeChecked());
  const [, init] = api.mock.calls.find(([u]) => String(u).endsWith("/me/notifications/settings"))!;
  expect(init!.method).toBe("PUT");
  expect(JSON.parse(String(init!.body))).toEqual({ email: true });
});

it("asks a guest to log in", async () => {
  fakeApi();
  renderWithProviders(<NotificationsPage />, { route: "/notifications" });
  expect(await screen.findByRole("heading", { name: "Your notifications live here" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/login?next=/notifications");
});

function shell() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const router = createMemoryRouter(
    [
      {
        element: <Shell />,
        children: [
          { index: true, element: <p>Front page</p> },
          { path: "pickup", element: <p>Your pickups page</p> },
        ],
      },
    ],
    { initialEntries: ["/"] },
  );
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return client;
}

it("shows the unread count on the bell", async () => {
  fakeApi({
    "GET /api/auth/me": () => RES,
    "GET /api/me/notifications/unread": () => ({ unread: 3, latest: note() }),
  });
  shell();
  const bell = await screen.findByRole("link", { name: "Notifications, 3 unread" });
  expect(bell).toHaveAttribute("href", "/notifications");
  expect(within(bell).getByText("3")).toBeInTheDocument();
});

it("pops up a notification that arrives while the app is open, and opens its page", async () => {
  let unread = { unread: 1, latest: note({ id: 3, title: "Waiting since before" }) };
  fakeApi({
    "GET /api/auth/me": () => RES,
    "GET /api/me/notifications/unread": () => unread,
  });
  const client = shell();
  await screen.findByRole("link", { name: "Notifications, 1 unread" });
  expect(screen.queryByText("Waiting since before")).not.toBeInTheDocument(); // only on the bell

  unread = { unread: 2, latest: note({ id: 4, title: "A collector is coming" }) };
  await act(() => client.refetchQueries({ queryKey: ["notifications", "unread"] }));
  expect(await screen.findByText("A collector is coming")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Open" }));
  expect(await screen.findByText("Your pickups page")).toBeInTheDocument();
});
