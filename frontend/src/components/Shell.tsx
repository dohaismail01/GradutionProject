import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Loading } from "./Bits";
import { LogoMark } from "./Logo";

/** Header + page area for every screen. */
export function Shell() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  // Log in and register carry the full logo themselves and use the whole window.
  const isAuth = pathname === "/login" || pathname === "/register";
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      {!isAuth && <header className="topbar">
        <Link to="/" className="brand" aria-label="APEXA home">
          <LogoMark className="brand-mark" />
          <span className="brand-name">APEXA</span>
        </Link>
        {user && (
          <div className="topbar-user">
            <span className="topbar-name">{user.name}</span>
            <button className="btn btn-quiet" onClick={() => void logout()}>Log out</button>
          </div>
        )}
      </header>}
      <main id="main" className={isAuth ? "page-auth" : "page"}>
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
