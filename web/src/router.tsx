import { createBrowserRouter } from "react-router";

import { Shell } from "./components/Shell";
import { AccountPage } from "./pages/AccountPage";
import { AdminBoardPage } from "./pages/AdminBoardPage";
import { CommunityPage } from "./pages/CommunityPage";
import { GuidePage } from "./pages/GuidePage";
import { HomePage } from "./pages/HomePage";
import { ForgotPage, LoginPage, ResetPage, SignupPage } from "./pages/AuthPages";
import { ModelPage } from "./pages/ModelPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { OperatorPage } from "./pages/OperatorPage";
import { ReviewPage } from "./pages/ReviewPage";
import { RewardsPage } from "./pages/RewardsPage";
import { ScanPage } from "./features/scan/ScanPage";
import { VerifyPage } from "./pages/VerifyPage";

export const routes = [
  {
    element: <Shell />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "scan", element: <ScanPage /> },
      { path: "guide", element: <GuidePage /> },
      { path: "community", element: <CommunityPage /> },
      // The map library is only downloaded by the screens that show a map
      { path: "map", lazy: () => import("./pages/MapPage").then((m) => ({ Component: m.MapPage })) },
      { path: "collect", lazy: () => import("./pages/CollectorPage").then((m) => ({ Component: m.CollectorPage })) },
      { path: "pickup", lazy: () => import("./pages/HomePickupPage").then((m) => ({ Component: m.HomePickupPage })) },
      { path: "model", element: <ModelPage /> },
      { path: "me", element: <AccountPage /> },
      { path: "notifications", element: <NotificationsPage /> },
      { path: "rewards", element: <RewardsPage /> },
      { path: "review", element: <ReviewPage /> },
      { path: "operator", element: <OperatorPage /> },
      { path: "admin", element: <AdminBoardPage /> },
      {
        path: "admin/setup",
        lazy: () => import("./pages/AdminSetupPage").then((m) => ({ Component: m.AdminSetupPage })),
      },
      {
        path: "admin/model",
        lazy: () => import("./pages/AdminModelPage").then((m) => ({ Component: m.AdminModelPage })),
      },
      { path: "verify/:token", element: <VerifyPage /> },
      { path: "login", element: <LoginPage /> },
      { path: "signup", element: <SignupPage /> },
      { path: "forgot", element: <ForgotPage /> },
      { path: "reset", element: <ResetPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
