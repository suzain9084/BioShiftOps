import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { Layout } from "./components";
import { ToastProvider } from "./toast";
import { AuthWait } from "./pages/Login";
import Login from "./pages/Login";
import AuthCallback from "./pages/AuthCallback";
import Dashboard from "./pages/Dashboard";
import Datasets from "./pages/Datasets";
import DatasetDetail from "./pages/DatasetDetail";
import Signals from "./pages/Signals";
import Pipelines from "./pages/Pipelines";
import Features from "./pages/Features";
import Experiments from "./pages/Experiments";
import ExperimentDetail from "./pages/ExperimentDetail";
import Models from "./pages/Models";
import Drift from "./pages/Drift";
import Validation from "./pages/Validation";
import Lineage from "./pages/Lineage";
import Simulator from "./pages/Simulator";
import Audit from "./pages/Audit";
import "./styles.css";

function RequireAuth() {
  const { user, ready } = useAuth();
  if (!ready) return <AuthWait label="Checking session…" />;
  if (!user) return <Navigate to="/login" replace />;
  return <Layout />;
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
        <Routes>
          <Route path="login" element={<Login />} />
          <Route path="auth/callback" element={<AuthCallback />} />
          <Route element={<RequireAuth />}>
            <Route index element={<Dashboard />} />
            <Route path="datasets" element={<Datasets />} />
            <Route path="datasets/:id" element={<DatasetDetail />} />
            <Route path="signals" element={<Signals />} />
            <Route path="pipelines" element={<Pipelines />} />
            <Route path="features" element={<Features />} />
            <Route path="experiments" element={<Experiments />} />
            <Route path="experiments/:id" element={<ExperimentDetail />} />
            <Route path="models" element={<Models />} />
            <Route path="drift" element={<Drift />} />
            <Route path="validation" element={<Validation />} />
            <Route path="lineage" element={<Lineage />} />
            <Route path="simulator" element={<Simulator />} />
            <Route path="audit" element={<Audit />} />
          </Route>
        </Routes>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>
);
