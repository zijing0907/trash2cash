/** Phase 9a: where to take a scanned item, each role's first screen, forgot password, your data. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import { TakeItThere } from "../features/scan/TakeItThere";
import type { DropOffMap, MapBin, Role, User } from "../lib/types";
import { fakeApi, renderWithProviders } from "../test/utils";
import { ForgotPage, LoginPage, ResetPage } from "./AuthPages";
import { YourAccount } from "./YourAccount";

const paper: MapBin = {
  stream_key: "blue bin", stream_name: "Paper and cardboard", capacity_kg: 300, fill_kg: 120, fill_ratio: 0.4,
  rate_kg_per_day: 10, full_on: null, status: "later", last_deposit_at: null, emptied_at: null,
}; // prettier-ignore
const MAP: DropOffMap = {
  generated_at: new Date().toISOString(),
  points: [
    { id: 1, name: "Library", address: "Ground floor", lat: 4.36, lng: 101.14, is_demo: true, status: "due",
      bins: [{ ...paper, status: "due", fill_ratio: 0.97 }] },
    { id: 2, name: "Hostel", address: "Lobby", lat: 4.331, lng: 101.14, is_demo: true, status: "later", bins: [paper] },
    { id: 3, name: "Canteen", address: "Back door", lat: 4.35, lng: 101.15, is_demo: true, status: "later", bins: [] },
  ],
}; // prettier-ignore
const STREAMS = [{ key: "blue bin", name: "Paper and cardboard", points_per_kg: 10, price_sen_per_kg: 30 }];

afterEach(() => {
  Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
});

function standAtTheLibrary() {
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  const getCurrentPosition = vi.fn((ok: PositionCallback) =>
    ok({ coords: { latitude: 4.36, longitude: 101.14 } } as GeolocationPosition),
  );
  Object.defineProperty(navigator, "geolocation", { value: { getCurrentPosition }, configurable: true });
}

// ---- where to take it ----

it("names the places that take the item, then the nearest one with room once asked", async () => {
  fakeApi({ "GET /api/map": () => MAP, "GET /api/streams": () => STREAMS });
  standAtTheLibrary();
  renderWithProviders(<TakeItThere bin="blue bin" />);
  expect(await screen.findByText("2 drop-off points take it: Hostel, Library.")).toBeInTheDocument();
  expect(await screen.findByText(/Earns 10 points a kilogram/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Find nearest drop-off/ }));
  // The library is where the person stands, but its paper bin is nearly full: the hostel has room
  expect(screen.getByText("Hostel")).toBeInTheDocument();
  expect(screen.getByText(/^3\.2\s+km away\. Lobby$/)).toBeInTheDocument();
  expect(screen.getByText(/Library is nearer, but its blue bin is nearly full/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "See it on the map" })).toHaveAttribute("href", "/map?point=2");
  expect(screen.getByRole("link", { name: "Directions" }).getAttribute("href")).toContain("destination=4.331,101.14");
});

it("says where an item goes when no drop-off point takes it", async () => {
  fakeApi({ "GET /api/map": () => MAP, "GET /api/streams": () => STREAMS });
  renderWithProviders(<TakeItThere bin="general waste" />);
  expect(await screen.findByText(/No Trash2Cash drop-off point takes this, so it earns no points/)).toBeInTheDocument();
  expect(screen.getByText(/Your normal household rubbish bin/)).toBeInTheDocument();
});

// ---- each role's first screen ----

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

it.each<[Role, string]>([
  ["admin", "/admin"],
  ["operator", "/operator"],
  ["collector", "/collect"],
  ["reviewer", "/review"],
  ["resident", "/scan"],
])("sends a %s to %s after logging in", async (role, path) => {
  fakeApi({ "POST /api/auth/login": () => ({ id: 1, email: "a@example.com", display_name: "A", role }) });
  renderWithProviders(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    { route: "/login" },
  );
  await userEvent.type(screen.getByLabelText("E-mail"), "a@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "password1");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByTestId("where")).toHaveTextContent(path);
});

it("still follows a next= link after logging in", async () => {
  fakeApi({ "POST /api/auth/login": () => ({ id: 1, email: "a@example.com", display_name: "A", role: "admin" }) });
  renderWithProviders(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    { route: "/login?next=/admin/setup" },
  );
  await userEvent.type(screen.getByLabelText("E-mail"), "a@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "password1");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByTestId("where")).toHaveTextContent("/admin/setup");
});

// ---- forgot password ----

it("asks for a reset link and says the same thing whoever asks", async () => {
  const api = fakeApi({
    "POST /api/auth/forgot": () => ({ message: "If an account uses this e-mail, a link is on its way." }),
  });
  renderWithProviders(<ForgotPage />, { route: "/forgot?email=a%40example.com" });
  expect(screen.getByLabelText("E-mail")).toHaveValue("a@example.com"); // carried over from the login page
  await userEvent.click(screen.getByRole("button", { name: "Send me a link" }));
  expect(await screen.findByText(/a link is on its way/)).toBeInTheDocument();
  const [, init] = api.mock.calls.find(([u]) => String(u).endsWith("/auth/forgot"))!;
  expect(JSON.parse(String(init!.body))).toEqual({ email: "a@example.com" });
});

it("sets a new password from a link, and explains a dead link", async () => {
  const api = fakeApi({
    "GET /api/auth/reset/good-token-1234567890": () => ({ display_name: "Amy", expires_at: "2026-11-29T10:00:00Z" }),
    "GET /api/auth/reset/old-token-12345678901": () => ({
      __status: 410,
      detail: { code: "link_expired", message: "x" },
    }),
    "POST /api/auth/reset": () => ({ id: 1, email: "amy@example.com", display_name: "Amy", role: "resident" }),
  });
  renderWithProviders(
    <Routes>
      <Route path="/reset" element={<ResetPage />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    { route: "/reset?token=good-token-1234567890" },
  );
  expect(await screen.findByText(/For Amy\. Other devices will be signed out/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText(/^New password/), "a new password");
  await userEvent.click(screen.getByRole("button", { name: "Save and log in" }));
  expect(await screen.findByTestId("where")).toHaveTextContent("/scan");
  const [, init] = api.mock.calls.find(([u, i]) => String(u).endsWith("/auth/reset") && i?.method === "POST")!;
  expect(JSON.parse(String(init!.body))).toEqual({ token: "good-token-1234567890", password: "a new password" });
});

it("shows a way forward when a reset link has expired", async () => {
  fakeApi({
    "GET /api/auth/reset/old-token-12345678901": () => ({ __status: 410, detail: { code: "x", message: "x" } }),
  });
  renderWithProviders(<ResetPage />, { route: "/reset?token=old-token-12345678901" });
  expect(await screen.findByRole("heading", { name: "This link no longer works" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Ask for a new link" })).toHaveAttribute("href", "/forgot");
});

// ---- your data ----

const AMY: User = {
  id: 3, email: "amy@example.com", display_name: "Amy", role: "resident", created_at: "2026-11-01T00:00:00Z",
  member_code: "AMYC-0001", drop_point_id: null,
}; // prettier-ignore

function account(routes: Parameters<typeof fakeApi>[0] = {}) {
  const api = fakeApi({ "GET /api/auth/me": () => AMY, ...routes });
  renderWithProviders(
    <ToastProvider>
      <Routes>
        <Route path="/me" element={<YourAccount />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </ToastProvider>,
    { route: "/me" },
  );
  return api;
}

it("offers a download of everything stored, and a password change", async () => {
  const api = account({ "POST /api/auth/password": () => AMY });
  expect(screen.getByRole("link", { name: /Download my data/ })).toHaveAttribute("href", "/api/me/export");
  await userEvent.click(screen.getByRole("button", { name: /Change password/ }));
  await userEvent.type(screen.getByLabelText("Current password"), "old password");
  await userEvent.type(screen.getByLabelText(/^New password/), "new password");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Password changed. Other devices are signed out.");
  const [, init] = api.mock.calls.find(([u]) => String(u).endsWith("/auth/password"))!;
  expect(JSON.parse(String(init!.body))).toEqual({ current: "old password", password: "new password" });
});

it("deletes the account only with the password, after saying what happens", async () => {
  const api = account({
    "POST /api/me/delete": (init) =>
      JSON.parse(String(init?.body)).password === "right one"
        ? null
        : { __status: 400, detail: { code: "wrong_password", message: "That password is not right." } },
  });
  await userEvent.click(screen.getByRole("button", { name: /Delete my account…/ }));
  const form = screen.getByRole("button", { name: /^Delete my account$/ }).closest("form")!;
  expect(within(form).getByText(/the photos you donated or sent are deleted/)).toBeInTheDocument();
  await userEvent.type(within(form).getByLabelText("Your password, to confirm"), "wrong");
  await userEvent.click(within(form).getByRole("button", { name: /^Delete my account$/ }));
  expect(await screen.findByText("That password is not right.")).toBeInTheDocument();
  await userEvent.clear(within(form).getByLabelText("Your password, to confirm"));
  await userEvent.type(within(form).getByLabelText("Your password, to confirm"), "right one");
  await userEvent.click(within(form).getByRole("button", { name: /^Delete my account$/ }));
  expect(await screen.findByTestId("where")).toHaveTextContent("/");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Your account is deleted"));
  expect(api.mock.calls.filter(([u]) => String(u).endsWith("/me/delete"))).toHaveLength(2);
});

it("says distances the way people do", async () => {
  const { away } = await import("../lib/format");
  expect([away(0.01), away(0.42), away(3.24)].map((s) => s.replace(/\u00a0/g, " "))).toEqual([
    "Right here",
    "400 m away",
    "3.2 km away",
  ]);
});
