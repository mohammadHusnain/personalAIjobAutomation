import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AppProvider } from "./context";
import "./index.css";
import Applications from "./pages/Applications";
import Companies from "./pages/Companies";
import Dashboard from "./pages/Dashboard";
import JobDetail from "./pages/JobDetail";
import Jobs from "./pages/Jobs";
import NotFound from "./pages/NotFound";
import Scoring from "./pages/Scoring";
import Sources from "./pages/Sources";
import { Spinner } from "./components/ui";

const Reports = lazy(() => import("./pages/Reports"));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AppProvider>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Dashboard />} />
            <Route path="jobs" element={<Jobs />} />
            <Route path="jobs/:jobId" element={<JobDetail />} />
            <Route path="scoring" element={<Scoring />} />
            <Route path="applications" element={<Applications />} />
            <Route path="companies" element={<Companies />} />
            <Route path="sources" element={<Sources />} />
            <Route path="reports" element={<Suspense fallback={<Spinner />}><Reports /></Suspense>} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </AppProvider>
    </BrowserRouter>
  </StrictMode>,
);
