import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Loading } from "./Bits";

/** Header + page area for every screen. */
export function Shell() {
  const { user, logout } = useAuth();
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="topbar">
        <Link to="/" className="brand">Clinical Exam Trainer</Link>
        {user && (
          <div className="topbar-user">
            <span className="topbar-name">{user.name}</span>
            <button className="btn btn-quiet" onClick={() => void logout()}>Log out</button>
          </div>
        )}
      </header>
      <main id="main" className="page">
        <Outlet />
      </main>
    </>
  );
}

/** Sends logged-out visitors to the login screen. */
export function RequireAuth() {
  const { user } = useAuth();
  const loc = useLocation();
  if (user === undefined) return <Loading label="Checking your login" />;
  if (user === null) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  return <Outlet />;
}
