import { LazyMotion, MotionConfig } from "motion/react";
import { StrictMode, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AppProvider } from "./context";
import "./index.css";

// Every page is its own chunk: the first load only fetches the shell and the page you open.
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Jobs = lazy(() => import("./pages/Jobs"));
const JobDetail = lazy(() => import("./pages/JobDetail"));
const Saved = lazy(() => import("./pages/Saved"));
const Visited = lazy(() => import("./pages/Visited"));
const Scoring = lazy(() => import("./pages/Scoring"));
const Applications = lazy(() => import("./pages/Applications"));
const Companies = lazy(() => import("./pages/Companies"));
const Sources = lazy(() => import("./pages/Sources"));
const Settings = lazy(() => import("./pages/Settings"));
const Reports = lazy(() => import("./pages/Reports"));
const NotFound = lazy(() => import("./pages/NotFound"));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <LazyMotion features={() => import("./lib/motion-features").then((mod) => mod.default)} strict>
      <BrowserRouter>
        <AppProvider>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<Dashboard />} />
              <Route path="jobs" element={<Jobs />} />
              <Route path="jobs/:jobId" element={<JobDetail />} />
              <Route path="saved" element={<Saved />} />
              <Route path="visited" element={<Visited />} />
              <Route path="matches" element={<Scoring />} />
              <Route path="scoring" element={<Navigate to="/matches?tab=score" replace />} />
              <Route path="applications" element={<Applications />} />
              <Route path="companies" element={<Companies />} />
              <Route path="sources" element={<Sources />} />
              <Route path="settings" element={<Settings />} />
              <Route path="reports" element={<Reports />} />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Routes>
        </AppProvider>
      </BrowserRouter>
      </LazyMotion>
    </MotionConfig>
  </StrictMode>,
);
