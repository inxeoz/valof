import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/useAuth";
import { Layout } from "./components/Layout";
import { RouteGuard } from "./components/RouteGuard";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";
import { AuditPage } from "./pages/AuditPage";
import { CandidateOffersPage } from "./pages/CandidateOffersPage";
import { ConsentDetailPage } from "./pages/ConsentDetailPage";
import { ConsentInboxPage } from "./pages/ConsentInboxPage";
import { HRConsentsPage } from "./pages/HRConsentsPage";
import { HRDashboardPage } from "./pages/HRDashboardPage";
import { HRIssueOfferPage } from "./pages/HRIssueOfferPage";
import { LoginPage } from "./pages/LoginPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { OfferDetailPage } from "./pages/OfferDetailPage";
import { OfferFormPage } from "./pages/OfferFormPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ReviewDecisionPage } from "./pages/ReviewDecisionPage";
import { ReviewSubmissionPage } from "./pages/ReviewSubmissionPage";
import { ReviewerCasePage } from "./pages/ReviewerCasePage";
import { ReviewerCasesPage } from "./pages/ReviewerCasesPage";
import { ReviewerOfferPage } from "./pages/ReviewerOfferPage";
import { VerificationRequestDetailPage } from "./pages/VerificationRequestDetailPage";
import { VerificationRequestsPage } from "./pages/VerificationRequestsPage";

function Home() {
  const { user } = useAuth();
  return <Navigate to={user?.role === "CANDIDATE" ? "/candidate/offers" : user?.role === "HR" ? "/hr" : user?.role === "ADMIN" ? "/admin" : user ? "/reviewer/cases" : "/login"} replace />;
}

export default function App() {
  return <BrowserRouter><Routes>
    <Route element={<RouteGuard roles={["CANDIDATE", "HR", "REVIEWER", "ADMIN"]} />}><Route path="/" element={<Home />} /></Route>
    <Route path="/login" element={<LoginPage />} />
    <Route element={<RouteGuard roles={["CANDIDATE"]} />}><Route element={<Layout />}>
      <Route path="/candidate/offers" element={<CandidateOffersPage />} />
      <Route path="/candidate/offers/new" element={<OfferFormPage />} />
      <Route path="/candidate/offers/new/review" element={<ReviewSubmissionPage />} />
      <Route path="/candidate/offers/:id" element={<OfferDetailPage />} />
      <Route path="/candidate/consents" element={<ConsentInboxPage />} />
      <Route path="/candidate/consents/:id" element={<ConsentDetailPage />} />
      <Route path="/candidate/reports" element={<ReportsPage />} />
      <Route path="/candidate/reports/appeals/:id" element={<ReportsPage />} />
      <Route path="/candidate/audit" element={<AuditPage />} />
    </Route></Route>
    <Route element={<RouteGuard roles={["HR"]} />}><Route element={<Layout />}>
      <Route path="/hr" element={<HRDashboardPage />} />
      <Route path="/hr/offers/new" element={<HRIssueOfferPage />} />
      <Route path="/hr/offers/:id" element={<OfferDetailPage />} />
      <Route path="/hr/verification-requests" element={<VerificationRequestsPage />} />
      <Route path="/hr/verification-requests/:id" element={<VerificationRequestDetailPage />} />
      <Route path="/hr/consents" element={<HRConsentsPage />} />
    </Route></Route>
    <Route element={<RouteGuard roles={["REVIEWER", "ADMIN"]} />}><Route element={<Layout />}>
      <Route path="/reviewer/cases" element={<ReviewerCasesPage />} />
      <Route path="/reviewer/cases/review/:id" element={<ReviewDecisionPage />} />
      <Route path="/reviewer/cases/:id" element={<ReviewerCasePage />} />
      <Route path="/reviewer/offers/:id" element={<ReviewerOfferPage />} />
    </Route></Route>
    <Route element={<RouteGuard roles={["ADMIN"]} />}><Route element={<Layout />}>
      <Route path="/admin" element={<AdminDashboardPage />} />
      <Route path="/admin/audit" element={<AuditPage />} />
    </Route></Route>
    <Route element={<RouteGuard roles={["CANDIDATE", "HR", "REVIEWER", "ADMIN"]} />}><Route element={<Layout />}>
      <Route path="/notifications" element={<NotificationsPage />} />
    </Route></Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></BrowserRouter>;
}
